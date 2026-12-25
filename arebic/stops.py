"""Count stopped and rolling VA entries directly from the recorded SUMO FCD.

Run on closed per-policy directories, e.g.
python -m arebic.stops runs/hour/va/seed-1/arebic
"""
import argparse
import csv
import gzip
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from xml.parsers import expat

if __package__:
    from .public_tables import table_path
else:
    from public_tables import table_path

RADIUS_M = 30.48
HALT_M_S = 0.1
FIELDS = ("entries", "stopped", "rolling", "pending", "pending_stopped",
          "interrupted", "last_entry_s")


def lane_map(net):
    """Map incoming lanes to the lane end, and outgoing lanes to their upstream signal."""
    signals = {p.get("id") for p in net.findall("tlLogic")}
    approaches, exits = {}, {}
    for edge in net.findall("edge"):
        src, dst = edge.get("from"), edge.get("to")
        for lane in edge.findall("lane"):
            name = lane.get("id")
            if dst in signals:
                x, y = map(float, lane.get("shape").split()[-1].split(",")[:2])
                approaches[name] = (dst, x, y)
            if src in signals:
                exits[name] = src  # Short internal lanes can be traversed within one step.
            if edge.get("function") == "internal":
                node = name[1:].split("_")[0]
                if node in signals:
                    exits[name] = node
    return signals, approaches, exits


def scan(net, demand, source, step):
    signals, approaches, exits = lane_map(net)
    last = {r.get("id"): r.get("edges").split()[-1] for r in demand.findall("route")}
    terminal = {v.get("id"): last[v.get("route")] for v in demand.findall("vehicle")}
    stats = {j: dict.fromkeys(FIELDS, 0) for j in sorted(signals, key=int)}
    pending = {}
    tick = samples = 0
    radius_sq = RADIUS_M ** 2

    def observe(tag, attrs):
        nonlocal tick, samples
        if tag == "timestep":
            if abs(float(attrs["time"]) - tick * step) > .001:
                raise ValueError("Non-contiguous SUMO timestamps")
            tick += 1
            return
        if tag != "vehicle":
            return
        samples += 1
        vid, lane = attrs["id"], attrs["lane"]
        geometry = approaches.get(lane)
        active = pending.get(vid)
        if active:
            previous, node, halted = active
            if previous + 1 != tick:
                stats[node]["interrupted"] += 1
            elif exits.get(lane) == node:
                counts = stats[node]
                counts["entries"] += 1
                counts["stopped" if halted else "rolling"] += 1
                counts["last_entry_s"] = round(tick * step, 3)
            elif geometry and geometry[0] == node:
                # Retain a stop through lane changes on the same approach.
                pending[vid] = (tick, node, halted or float(attrs["speed"]) <= HALT_M_S)
                return
            else:
                stats[node]["interrupted"] += 1
            del pending[vid]
        if geometry:
            node, end_x, end_y = geometry
            dx = float(attrs["x"]) - end_x
            if abs(dx) > RADIUS_M:
                return
            dy = float(attrs["y"]) - end_y
            if dx * dx + dy * dy <= radius_sq and lane.rsplit("_", 1)[0] != terminal[vid]:
                pending[vid] = (tick, node, float(attrs["speed"]) <= HALT_M_S)

    parser = expat.ParserCreate()
    parser.StartElementHandler = observe
    parser.ParseFile(source)
    for previous, node, halted in pending.values():
        if previous == tick:
            stats[node]["pending"] += 1
            stats[node]["pending_stopped"] += int(halted)
        else:
            stats[node]["interrupted"] += 1
    return stats, tick, samples


def report(directory):
    directory = Path(directory)
    summary = json.loads((directory / "summary.json").read_text())
    with gzip.open(directory / "fcd.xml.gz", "rb") as source:
        stats, ticks, samples = scan(ET.parse(directory / "network.net.xml"),
                                     ET.parse(directory / "demand.rou.xml"), source, summary["step"])
    expected = summary["ssam_trajectory"]
    if ticks != expected["timesteps"] or samples != expected["records"]:
        raise ValueError("Stop audit did not read the entire SSAM input")
    return [dict(network=summary["network"], seed=summary["seed"], policy=summary["policy"],
                 junction=node, **row, demand_sha256=summary["demand_sha256"])
            for node, row in stats.items()]


def save(rows, path):
    with table_path(path).open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="+")
    args = parser.parse_args()
    for directory in args.directory:
        rows = report(directory)
        save(rows, directory / "stops.csv")
        print(directory, {k: sum(row[k] for row in rows) for k in FIELDS[:-1]})
