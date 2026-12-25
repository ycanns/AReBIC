"""Run the USDOT SSAM 3 console on a completed SUMO simulation."""

from collections import Counter
import csv
import json
import math
import os
from pathlib import Path
import subprocess

from .build_ssam import DEFAULT_BINARY
from .ssam import TTC_LIMIT_S, export_trj


def check_ssam() -> Path:
    """Resolve the executable before starting an expensive simulation."""
    default = Path(__file__).resolve().parents[1] / DEFAULT_BINARY
    binary = Path(os.environ.get("SSAM_BIN", default)).expanduser().resolve()
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise RuntimeError(
            f"SSAM console missing or not executable at {binary}. "
            "Run python -m arebic.build_ssam or set SSAM_BIN to the SSAM console path."
        )
    return binary


def ssam_options(directory: Path, *, compressed: bool = False) -> list[str]:
    """Request Cartesian front-bumper samples for every simulation step."""
    name = "fcd.xml.gz" if compressed else "fcd.xml"
    alternate = "fcd.xml" if compressed else "fcd.xml.gz"
    if (directory / alternate).exists():
        raise ValueError(f"Existing {alternate} would become stale. Choose a new --output.")
    options = ["--fcd-output", str(directory.resolve() / name),
               "--fcd-output.acceleration", "true"]
    if compressed:
        options.extend(["--fcd-output.attributes", "id,x,y,angle,speed,acceleration,lane"])
    return options


def _read_conflicts(path: Path) -> dict:
    # The leading Summary Statistics table also contains TTC and PET columns.
    # Parse only the per-event records and check the count declared by SSAM.
    counts = Counter()
    min_ttc = min_pet = None
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, skipinitialspace=True)
        listing = next((row for row in rows if row and row[0] == "Conflict Listing"), None)
        if not listing or len(listing) < 2:
            raise ValueError("SSAM CSV is missing the Conflict Listing")
        expected = int(listing[1])
        header = next(rows, [])
        kind, ttc, pet = (header.index(field) for field in ("ConflictType", "TTC", "PET"))
        for row in rows:
            if not row:
                continue
            if len(row) != len(header) or not row[kind]:
                raise ValueError(f"Incomplete SSAM event at line {rows.line_num}")
            t, p = float(row[ttc]), float(row[pet])
            if not (math.isfinite(t) and math.isfinite(p) and t >= 0 and p >= 0):
                raise ValueError(f"Invalid TTC or PET at line {rows.line_num}")
            counts[row[kind]] += 1
            min_ttc = t if min_ttc is None else min(t, min_ttc)
            min_pet = p if min_pet is None else min(p, min_pet)
        if expected != sum(counts.values()):
            raise ValueError(f"SSAM declared {expected} events but wrote {sum(counts.values())}")
    return {"ssam_conflicts": expected, "ssam_min_ttc_s": min_ttc,
            "ssam_min_pet_s": min_pet, "ssam_by_type": dict(counts)}


def summarize_ssam(directory: Path, *, retain_trajectory: bool = True) -> dict:
    """Analyze closed SUMO FCD. Only the derived TRJ may be discarded after success."""
    directory = directory.resolve()
    binary = check_ssam()
    report = directory / "ssam.csv"
    log = directory / "ssam.log"
    fcd = directory / "fcd.xml"
    compressed = directory / "fcd.xml.gz"
    if compressed.exists():
        if fcd.exists():
            raise ValueError("Ambiguous SSAM input. Both fcd.xml and fcd.xml.gz are present.")
        fcd = compressed
    trajectory = export_trj(fcd, directory / "network.net.xml", directory / "vehicles.trj")
    # This console never creates a CSV for an empty conflict list.
    report.unlink(missing_ok=True)
    log.unlink(missing_ok=True)
    command = [str(binary), "trjfiles=vehicles.trj", "csvfile=ssam.csv",
               f"ttc={TTC_LIMIT_S}", "pet=5.0"]
    result = subprocess.run(command, cwd=directory, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace")
    log.write_text(result.stdout, encoding="utf-8")
    # Source.cpp catches analysis exceptions and returns zero even on errors.
    lines = result.stdout.splitlines()
    if result.returncode or "Analysis complete." not in lines:
        raise RuntimeError(f"SSAM analysis failed. See {log}")
    if "No conflicts to export to a .csv file." in lines and not report.exists():
        metrics = {"ssam_conflicts": 0, "ssam_min_ttc_s": None,
                   "ssam_min_pet_s": None, "ssam_by_type": {}}
    elif report.is_file() and "Completed exporting to CSV file: ssam.csv" in lines:
        metrics = _read_conflicts(report)
    else:
        raise RuntimeError(f"SSAM did not confirm its conflict output. See {log}")
    if not retain_trajectory:
        (directory / "vehicles.trj").unlink()
    return {**metrics, "ssam_trajectory": trajectory}


def replay_conflicts(directory: Path, step: float) -> list[dict]:
    """Join SSAM numeric vehicle IDs to the SUMO replay and its clock."""
    report = directory / "ssam.csv"
    if not report.exists():
        return []
    lookup = json.loads((directory / "vehicles.ids.json").read_text(encoding="utf8"))["vehicles"]
    events = []
    with report.open(encoding="utf-8-sig", newline="") as stream:
        listing = next(line for line in stream if line.startswith("Conflict Listing,"))
        for row in csv.DictReader(stream, skipinitialspace=True):
            # FCD labels a step at its start, while TraCI timestamps the
            # same positions at the end. Leave raw timestamps in ssam.csv.
            time = round(float(row["Time (min TTC)"]) + step, 6)
            x, y = float(row["X (min PET)"]), float(row["Y (min PET)"])
            if not all(map(math.isfinite, (time, x, y))):
                raise ValueError("Invalid SSAM event location or time")
            events.append(dict(time=time, x=round(x, 2), y=round(y, 2),
                               type=row["ConflictType"], ttc=float(row["TTC"]),
                               pet=float(row["PET"]), first=lookup[row["FristVID"]],
                               second=lookup[row["SecondVID"]]))
    if len(events) != int(listing.split(",")[1]):
        raise ValueError("Incomplete SSAM event list")
    return sorted(events, key=lambda event: event["time"])
