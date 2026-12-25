"""Index vehicle and junction entries by zero-based replay frame."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET


class Traffic:
    """Collect identical entry events from a live replay or archived lane spans."""

    def __init__(self, path, nodes=None):
        net = ET.parse(path)
        if nodes is None:
            nodes = {p.attrib["id"] for p in net.findall("tlLogic")}
            nodes.update(n.attrib["id"] for n in net.findall("junction[@type='priority']"))
        self.junctions = {node: [] for node in sorted(nodes)}
        self.entries = []
        self.previous = {}
        self.approaches = {}
        self.exits = {}
        lengths = []
        for edge in net.findall("edge"):
            internal = edge.get("function") == "internal"
            # SUMO names internal edges :<junction-id>_<index>. Split
            # internal edges at the same node must never be new approaches.
            source = edge.attrib["id"][1:].rsplit("_", 1)[0] if internal else edge.get("from")
            target = edge.get("to")
            for lane in edge.findall("lane"):
                name = lane.attrib["id"]
                if not internal:
                    # Use SUMO stationing, not lengths of display polylines.
                    lengths.append(float(lane.attrib["length"]))
                    if target in self.junctions:
                        self.approaches[name] = target
                if source in self.junctions:
                    self.exits[name] = source
        self.lane_km = round(math.fsum(lengths) / 1000, 8)

    def observe(self, vehicle, lane, first, last=None):
        """Return the junction entered on this sample, if any."""
        old = self.previous.get(vehicle)
        entered = None
        if old is None:
            self.entries.append(first)
        elif old[0] + 1 == first:
            # A short internal connection may be skipped between samples.
            # Require a matching approach and consecutive observations, so
            # gaps/teleports, split lanes and lane changes add no entries.
            node = old[1]
            if node is not None and self.exits.get(lane) == node:
                self.junctions[node].append(first)
                entered = node
        self.previous[vehicle] = (first if last is None else last, self.approaches.get(lane))
        return entered

    def result(self):
        return dict(lane_km=self.lane_km, entries=sorted(self.entries),
                    junctions={node: sorted(times) for node, times in self.junctions.items()})


def _pack(directory, frames, nodes):
    from .indicators import _spans
    traffic = Traffic(directory / "network.net.xml", nodes)
    # _spans verifies every FCD timestamp and active count against the replay.
    for vehicle, spans in _spans(directory / "fcd.xml.gz", frames).items():
        for lane, first, last in spans:
            traffic.observe(vehicle, lane, first, last)
    return traffic.result()


def _check(result, record, nodes):
    if (result["lane_km"] <= 0 or set(result["junctions"]) != nodes or
            len(result["entries"]) != record["summary"]["departed"]):
        raise ValueError("Traffic coverage or vehicle count differs from replay")
    for node, audit in record["stops"].items():
        times = result["junctions"][node]
        last = record["frames"][times[-1]][0] if times else 0
        if len(times) != audit["entries"] or last != audit["last_entry_s"]:
            raise ValueError(f"Entry events differ from stop audit at {node}")


def publish(docs, archive=None, baseline=None, improved=None, workers=1):
    """Bind entries to all chunk hashes, never to the policy name alone."""
    from .hourly import manifest
    target = docs / "traffic-data.js"
    name = "AREBIC_TRAFFIC_DATA"
    previous = manifest(docs, target.name, name) if target.exists() else {}
    current = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {}
        for stem in ("hour", "improved"):
            data = manifest(docs, stem + ".js", "AREBIC_" + stem.upper())
            for record in data["records"].values():
                q = record["summary"]
                key = ".".join(record["chunks"])
                area = data["maps"][q["network"]]
                nodes = {point["id"] for point in area["junctions"] + area["priority"]}
                root = archive if stem == "hour" else (baseline if q["policy"] == "arebic" else improved)
                if root is None:
                    if key not in previous:
                        raise ValueError(f"Missing traffic source for {stem} {q['policy']}")
                    _check(previous[key], record, nodes)
                    current[key] = previous[key]
                    continue
                folder = root / q["network"] / f"seed-{q['seed']}" / q["policy"]
                packed = folder / "packed.json"
                if (q["step"] != .5 or q != json.loads((folder / "summary.json").read_text()) or
                        packed.exists() and json.loads(packed.read_text())["chunks"] != record["chunks"]):
                    raise ValueError(f"{folder} does not match the published replay")
                pending[key] = (record, nodes, pool.submit(_pack, folder, record["frames"], nodes))
        for key, (record, nodes, job) in pending.items():
            current[key] = job.result()
            _check(current[key], record, nodes)
    text = json.dumps(current, separators=(",", ":"), sort_keys=True, allow_nan=False)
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
        parser.error("Specify at least one FCD source")
    publish(**vars(args))
