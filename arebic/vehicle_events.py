"""Index signal detections, grants and crossings in public VA hour replays."""

import argparse
import base64
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
import struct

from .controller import CHECKPOINTS
from .hourly import manifest
from .indicators import _spans
from .traffic import Traffic


DETECTION, GRANT, ENTRY = range(3)
EVENT = struct.Struct("<HHHH")  # numeric vehicle ID, zero-based frame, signal, type


def _vehicle(name):
    number = int(name.removeprefix("v"))
    if not 0 <= number < 32768 or name != f"v{number}":
        raise ValueError(f"Not a compact VA vehicle ID: {name}")
    return number


def _controller_events(path, frames):
    # Historical events.csv records the outer checkpoint when a controller
    # first logged that approach. Never infer earlier contact from distance.
    ticks = {frame[0]: i for i, frame in enumerate(frames)}
    outer, inner = CHECKPOINTS[0][1], CHECKPOINTS[-1][1]
    with path.open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["event"] == "grant":
                kind = GRANT  # include every re-grant of the same vehicle
            elif row["event"] == "checkpoint":
                detector = int(row["detector"])
                if outer < detector < CHECKPOINTS[1][1]:
                    kind = DETECTION
                elif detector > inner:
                    kind = ENTRY
                else:
                    continue
            else:
                continue
            tick = ticks.get(float(row["time_s"]))
            if tick is None:
                raise ValueError("Controller event outside the replay time grid")
            yield _vehicle(row["vehicle"]), tick, int(row["junction"]), kind


def _signal_entries(directory, frames, signals):
    # Fixed/optimized plans have no controller events. Apply exactly the
    # traffic-volume transition rule, including short and split connections.
    traffic = Traffic(directory / "network.net.xml", signals)
    for name, spans in _spans(directory / "fcd.xml.gz", frames).items():
        vehicle = _vehicle(name)
        for lane, first, last in spans:
            signal = traffic.observe(name, lane, first, last)
            if signal is not None:
                yield vehicle, first, int(signal), ENTRY


def _check(rows, record, traffic):
    summary = record["summary"]
    controlled = summary["mode"] == "arebic"
    entries = {s: [] for s in record["stops"]}
    grants = Counter()
    active = {}
    for vehicle, tick, signal, kind in rows:
        node = str(signal)
        if node not in entries or tick >= len(record["frames"]) or vehicle >= summary["requested"]:
            raise ValueError("Vehicle event outside published replay")
        if controlled:
            key = vehicle, signal
            if kind == DETECTION and key not in active:
                active[key] = DETECTION
            elif kind == GRANT and key in active:
                active[key] = GRANT
                grants[node] += 1
            elif kind == ENTRY and active.get(key) == GRANT:
                del active[key]
            else:
                raise ValueError(f"Invalid event sequence for v{vehicle} at {node}")
        elif kind != ENTRY:
            raise ValueError("Unexpected reservation on signal-only replay")
        if kind == ENTRY:
            entries[node].append(tick)
    if sum(grants.values()) != summary["grants"] or any(
            grants[node] != count for node, count in summary.get("grants_by_signal", {}).items()):
        raise ValueError("Grant count differs from published controller summary")
    for node, times in entries.items():
        # Check every half-second against the independent FCD tally, not
        # just the final count. Include simultaneous entries as duplicates.
        if sorted(times) != traffic["junctions"][node] or len(times) != record["stops"][node]["entries"]:
            raise ValueError(f"Entry events differ from FCD at {node}")


def _pack(directory, record, traffic):
    summary = record["summary"]
    packed = directory / "packed.json"
    if (summary != json.loads((directory / "summary.json").read_text()) or
            packed.exists() and json.loads(packed.read_text())["chunks"] != record["chunks"]):
        raise ValueError(f"{directory} does not match the published replay")
    if summary["mode"] == "arebic":
        events = _controller_events(directory / "events.csv", record["frames"])
    else:
        events = _signal_entries(directory, record["frames"], record["stops"])
    rows = sorted(events)
    _check(rows, record, traffic)
    return base64.b64encode(b"".join(EVENT.pack(*row) for row in rows)).decode("ascii")


def publish(docs, archive=None, baseline=None, improved=None, workers=1):
    """Associate each event stream with the complete sequence of chunk hashes."""
    traffic = manifest(docs, "traffic-data.js", "AREBIC_TRAFFIC_DATA")
    target = docs / "vehicle-events.js"
    name = "AREBIC_VEHICLE_EVENTS"
    previous = manifest(docs, target.name, name) if target.exists() else {}
    current = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {}
        for stem in ("hour", "improved"):
            data = manifest(docs, stem + ".js", "AREBIC_" + stem.upper())
            for record in data["records"].values():
                key = ".".join(record["chunks"])
                q = record["summary"]
                root = archive if stem == "hour" else (baseline if q["policy"] == "arebic" else improved)
                if root is None:
                    if key not in previous:
                        raise ValueError(f"Missing events for {stem} {q['policy']}")
                    raw = base64.b64decode(previous[key], validate=True)
                    _check(EVENT.iter_unpack(raw), record, traffic[key])
                    current[key] = previous[key]
                else:
                    folder = root / q["network"] / f"seed-{q['seed']}" / q["policy"]
                    pending[key] = pool.submit(_pack, folder, record, traffic[key])
        for key, job in pending.items():
            current[key] = job.result()
    text = json.dumps(current, separators=(",", ":"), sort_keys=True)
    target.write_text(f"window.{name}={text};\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="root of the three-way hour study")
    parser.add_argument("--baseline", type=Path, help="root of the paired baseline")
    parser.add_argument("--improved", type=Path, help="root of the paired improved policy")
    parser.add_argument("--docs", type=Path, default=Path("docs"))
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if not any((args.archive, args.baseline, args.improved)):
        parser.error("Specify at least one event source")
    publish(**vars(args))
