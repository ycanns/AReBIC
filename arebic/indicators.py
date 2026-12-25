"""Estimate turn / lane-change intervals for historical VA FCD replays.

The original FCD has lane IDs, not signal bits. Join the exact archived run
to the SUMO connection directions. Keep every old trajectory chunk intact.
"""
import argparse
import base64
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET
from xml.parsers import expat


# Match SUMO VEH_SIGNAL_BLINKER_RIGHT and VEH_SIGNAL_BLINKER_LEFT. The VA
# networks have right-hand traffic. SUMO "t" denotes a turnaround.
DIRECTIONS = {"r": 1, "R": 1, "l": 2, "L": 2, "t": 2}


def _connections(path):
    internal, direct = {}, {}
    for c in ET.parse(path).iter("connection"):
        mask = DIRECTIONS.get(c.get("dir"), 0)
        if "via" in c.attrib:
            internal[c.attrib["via"]] = mask
        if not c.attrib["from"].startswith(":"):
            a = c.attrib["from"] + "_" + c.attrib["fromLane"]
            b = c.attrib["to"] + "_" + c.attrib["toLane"]
            direct[a, b] = mask
    return {lane: m for lane, m in internal.items() if m}, direct


def turn_masks(path):
    """Map internal lane IDs (including split connections) to indicator bits."""
    return _connections(path)[0]


def _spans(path, frames):
    """Stream the XML, retaining only consecutive spans on the same lane."""
    spans = {}
    tick = -1
    count = 0

    def check_count():
        if tick >= 0 and count != frames[tick][4]:
            raise ValueError(f"Vehicle count differs at sample {tick}")

    def accept(tag, row):
        nonlocal tick, count
        if tag == "timestep":
            check_count()
            tick += 1
            count = 0
            # FCD reports the start of the interval. Replay uses its end.
            if tick >= len(frames) or float(row["time"]) + .5 != frames[tick][0]:
                raise ValueError(f"Timestamp differs at sample {tick}")
        elif tag == "vehicle":
            count += 1
            vid, lane = row["id"], row["lane"]
            seq = spans.get(vid)
            if seq is None:
                spans[vid] = [[lane, tick, tick]]
            elif seq[-1][0] == lane and seq[-1][2] == tick - 1:
                seq[-1][2] = tick
            else:
                seq.append([lane, tick, tick])

    parser = expat.ParserCreate()
    parser.StartElementHandler = accept
    with gzip.open(path) as stream:
        parser.ParseFile(stream)
    check_count()
    if tick + 1 != len(frames):
        raise ValueError("Truncated FCD")
    return spans


def _events(spans, internal, direct):
    """Yield non-overlapping (start, end, side, pre-turn steps) at 0.5 s.

    A lane change takes priority in the overlapping sample. The next
    maneuver never reaches back past the current approach or a gap.
    """
    prev, start, stop = "", 0, -2
    last = -1
    for lane, first, end in spans:
        adjacent = first == stop + 1
        edge, index = lane.rsplit("_", 1)
        before, _, old = prev.rpartition("_")
        if adjacent and before == edge and old != index:
            # Lane index increases to the driver's left on VA roads.
            yield max(last + 1, start, first - 3), first, 2 if int(index) > int(old) else 1, None
            last = first
        mask = internal.get(lane, 0)
        if mask:
            # A split internal link extends the current turn, it does not
            # begin another approach. A 7 s lead is an estimate, not a log.
            a = max(start, first - 14) if adjacent and not prev.startswith(":") else first
            a = max(last + 1, a)
            if a <= end:
                yield a, end, mask, max(0, first - a)
                last = end
        elif adjacent and direct.get((prev, lane)):
            # The 0.5 s samples skipped over a short internal connection.
            a = max(start, last + 1, first - 14)
            yield a, first, direct[prev, lane], first - a
            last = first
        prev, start, stop = lane, first, end


def _encode(tracks):
    """Encode consecutive vehicle intervals for docs/indicators.js."""
    records = bytearray()
    count = 0
    for name, events in tracks:
        vid = int(name.removeprefix("v"))
        if not 0 <= vid < 32768 or name != f"v{vid}":
            raise ValueError("Expected compact VA vehicle IDs")
        header = True
        for first, end, mask, lead in events:
            if not 0 <= first <= end < 8192:
                raise ValueError("Expected at most 8192 samples")
            if header:
                records.extend(struct.pack("<H", vid | 0x8000))
                header = False
            count += 1
            # A 13-bit frame, left bit and an optional duration flag.
            # The most common case is a 1.5 s lane change (four samples).
            extra = lead is not None or end - first != 3
            records.extend(struct.pack("<H", first | ((mask - 1) << 13) | (extra << 14)))
            if extra:
                # Upper nibble is lead (15 = lane change). Lower nibble
                # is elapsed samples after entry, 15 escapes to a full word.
                after = end - first - (lead or 0)
                records.append(((15 if lead is None else lead) << 4) | min(15, after))
                if after >= 15:
                    records.extend(struct.pack("<H", after))
    return base64.b64encode(records).decode("ascii"), count


def _pack(directory, frames):
    internal, direct = _connections(directory / "network.net.xml")
    rows = _spans(directory / "fcd.xml.gz", frames)
    return _encode((name, _events(path, internal, direct)) for name, path in rows.items())


def publish(docs, archive=None, baseline=None, improved=None, workers=1):
    """Update one or both releases, matching the whole list of chunk hashes."""
    from .hourly import manifest
    target = docs / "turns.js"
    previous = manifest(docs, "turns.js", "AREBIC_TURNS") if target.exists() else {}
    current = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {}
        for stem in ("hour", "improved"):
            if not (docs / (stem + ".js")).exists():
                continue
            data = manifest(docs, stem + ".js", "AREBIC_" + stem.upper())
            for record in data["records"].values():
                q = record["summary"]
                key = ".".join(record["chunks"])
                root = archive if stem == "hour" else (baseline if q["policy"] == "arebic" else improved)
                if root is None:
                    if key not in previous:
                        raise ValueError(f"Missing FCD source for {stem} {q['policy']}")
                    current[key] = previous[key]
                    continue
                folder = root / q["network"] / ("seed-" + str(q["seed"])) / q["policy"]
                if q != json.loads((folder / "summary.json").read_text(encoding="utf8")) or q["step"] != .5:
                    raise ValueError(f"{folder} does not match the published replay")
                pending[key] = (folder, pool.submit(_pack, folder, record["frames"]))
        for key, (folder, job) in pending.items():
            current[key], count = job.result()
            print(folder, count, "intervals", flush=True)
    text = json.dumps(current, separators=(",", ":"), sort_keys=True)
    target.write_text("window.AREBIC_TURNS=" + text + ";\n", encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="root of the three-way hour study")
    parser.add_argument("--baseline", type=Path, help="root of the paired baseline")
    parser.add_argument("--improved", type=Path, help="root of the paired improved policy")
    parser.add_argument("--docs", type=Path, default=Path("docs"))
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if not any((args.archive, args.baseline, args.improved)):
        parser.error("Specify at least one FCD source")
    publish(**vars(args))


if __name__ == "__main__":
    main()
