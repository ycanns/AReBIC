"""Read four-stage timings from TRANSYT-7F 9.x input cards or output reports.

The caller maps TRANSYT phases to SUMO stages. The original link numbers,
offsets and clearance intervals do not determine movements at our junction.
"""

from dataclasses import dataclass
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile


Four = tuple[int, int, int, int]
PHASES = (1, 2, 3, 4)
CLEARANCE = 3 + 2  # SUMO yellow plus all-red per stage, in seconds


@dataclass(frozen=True)
class TransytTiming:
    """All phase tuples are in SUMO stage order. Zero means no minimum supplied."""

    source: str
    node: int
    order: Four
    splits: Four
    minimum_splits: Four
    cycles: tuple[int, ...]

    @property
    def cycle(self) -> int:
        return sum(self.splits)

    @property
    def greens(self) -> Four:
        return tuple(value - CLEARANCE for value in self.splits)


def _read(path: Path) -> tuple[str, str]:
    # Labels and cards are ASCII. Keep byte positions in legacy Windows files.
    if path.suffix.lower() == ".zip":
        try:
            with ZipFile(path) as archive:
                for source in ("TOF", "TIN"):
                    matches = [item for item in archive.infolist()
                               if item.filename.lower().endswith("." + source.lower())]
                    if not matches:
                        continue
                    if len(matches) != 1:
                        raise ValueError(f"Multiple .{source} files in ZIP, select one directly")
                    if matches[0].file_size > 32 * 1024 * 1024:
                        raise ValueError("Large ZIP member, select the timing file directly")
                    return source, archive.read(matches[0]).decode("latin-1")
        except BadZipFile as error:
            raise ValueError("Invalid TRANSYT ZIP archive") from error
        raise ValueError("ZIP has no .TOF or .TIN timing file")
    source = path.suffix[1:].upper()
    if source not in ("TIN", "TOF"):
        raise ValueError("Expected a TRANSYT-7F .TIN, .TOF or .zip file")
    return source, path.read_bytes().decode("latin-1")


def _report(text: str, node: int) -> tuple[tuple[int, ...], tuple[int, ...], Four]:
    cycles = re.findall(r"^\s*System Cycle Length\s*=\s*(\d+)\s+Seconds\s*$", text, re.I | re.M)
    if len(cycles) != 1:
        raise ValueError("Expected a single System Cycle Length in the TOF report")
    header = re.compile(r"^\s*Intersection\s+(\d+)\s+(\w+)\s*-\s*Splits\b", re.I)
    sections = 0
    selected = False
    phases, splits = [], []
    for line in text.splitlines():
        match = header.match(line)
        if match:
            selected = int(match[1]) == node
            if selected:
                sections += 1
                if match[2].lower() != "pretimed":
                    raise ValueError(f"TOF node {node} is not pretimed")
        elif selected:
            label, _, values = line.partition(":")
            key = "".join(label.lower().split())
            if key == "phasestart(no.)":
                phases.extend(map(int, values.split()))
            elif key == "splits(sec)":
                splits.extend(map(int, values.split()))
    if sections != 1 or tuple(phases) != PHASES or len(splits) != 4:
        raise ValueError(f"Expected one TOF timing table with phases 1–4 for node {node}")
    return (int(cycles[0]),), tuple(splits), (0, 0, 0, 0)


def _cards(text: str, node: int) -> dict[int, list[int]]:
    cards = {}
    for line in text.splitlines():
        # Fields are five columns wide. Adjacent negative link IDs may have
        # no intervening whitespace, and an empty interval field means zero.
        if not re.fullmatch(r" *-?\d+", line[:5]):
            continue
        code = int(line[:5])
        if code not in (-1, 1, 14, 18, 21, 22, 23, 24):
            continue
        padded = line.ljust(80)
        fields = [int(padded[i:i + 5].strip() or 0) for i in range(0, 80, 5)]
        if abs(code) != 1 and fields[1] != node:
            continue
        if abs(code) in cards:
            raise ValueError(f"Duplicate TIN record {code} for node {node}")
        cards[abs(code)] = fields
    if not {1, 14, 21, 22, 23, 24}.issubset(cards):
        raise ValueError(f"Expected TIN run control and four phases for node {node}")
    return cards


def _input(text: str, node: int) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
    cards = _cards(text, node)
    first, last, step = cards[1][1:4]
    if first < 1 or last < first or step < 0 or (last > first and step == 0):
        raise ValueError("Invalid TIN cycle range or increment")
    cycles = tuple(range(first, last + 1, step or 1))
    intervals = cards[14][4:15]
    if 18 in cards:
        intervals.extend(cards[18][2:])
    splits, minimums = [], []
    previous = 0
    for phase in PHASES:
        # Each phase covers consecutive 1-based intervals, including any
        # fixed green, yellow and optional all-red intervals.
        start, variable, yellow, red, minimum = cards[20 + phase][2:7]
        end = red or yellow
        if not (start == previous + 1 and start <= variable < yellow
                and red in (0, yellow + 1) and end <= len(intervals)):
            raise ValueError(f"Unsupported TIN intervals for node {node}, phase {phase}")
        durations = intervals[start - 1:end]
        if min(durations) <= 0 or minimum < 0:
            raise ValueError(f"Incomplete TIN timing for phase {phase}, use the TOF report")
        splits.append(sum(durations))
        minimums.append(minimum)
        previous = end
    if any(intervals[previous:]) or cards[14][15]:
        raise ValueError("Unsupported additional TIN timing fields")
    return cycles, tuple(splits), tuple(minimums)


def load_transyt(path: Path, node: int = 1, order: Four = PHASES) -> TransytTiming:
    """Import a single junction. ZIP input prefers an output report over input cards.

    order[i] is the one-based source phase assigned to SUMO stage i.
    The total split of each phase is preserved, including SUMO clearance.
    """
    if type(node) is not int or node <= 0:
        raise ValueError("TRANSYT node must be a positive integer")
    if any(type(i) is not int for i in order) or sorted(order) != list(PHASES):
        raise ValueError("TRANSYT order must be a permutation of 1,2,3,4")
    source, text = _read(Path(path))
    cycles, splits, minimums = (_report if source == "TOF" else _input)(text, node)
    if sum(splits) not in cycles:
        raise ValueError("TRANSYT splits do not sum to a specified cycle length")
    if min(splits) <= CLEARANCE:
        raise ValueError("Each split must exceed the 5 s SUMO clearance")
    if any(split < minimum for split, minimum in zip(splits, minimums)):
        raise ValueError("TIN split is shorter than its minimum phase length")
    return TransytTiming(source, node, tuple(order), tuple(splits[i - 1] for i in order),
                         tuple(minimums[i - 1] for i in order), cycles)
