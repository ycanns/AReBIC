"""Join junction 67 SSAM rear-end events to measured SUMO lane changes.

python -m arebic.lane_audit --output runs/audit --workers 3 TRIAL_DIR ...

The conflict point is the unrounded SSAM minimum-PET location. Lane changes
use the first front-bumper position in the new lane. Both clocks use FCD time,
without the one-step offset used by the replay. Proximity in time is not a
causal classification, and multiple contacts by one pair remain separate.
"""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET
from xml.parsers import expat

if __package__:
    from .public_tables import table_directory
else:
    from public_tables import table_directory


RADIUS_M = 30
OUTER_M = 100
WINDOW_S = 3
SITE = "67"
DIRECTIONS = ("incoming", "internal", "outgoing")
# Observe actual passages in the two competing streams as well as SSAM
# conflicts. A low conflict count can also reflect a starved approach.
CROSSING = {"v340_0": "major", "v340_1": "major", "v511_0": "minor"}
DESTINATION = {"major": "v342", "minor": "v341"}
META = ("network", "seed", "policy", "demand_sha256", "network_sha256")
PAIR = ("first", "second")
EVENT_FIELDS = (*META, "time_s", "ttc_s", "pet_s", "radius_m", "first", "second",
                *(f"{side}_{name}" for side in PAIR
                  for name in ("type", "lane", "speed_m_s", "accel_m_s2")),
                "same_incoming_lane", "change_30m", "change_100m",
                "nearest_vehicle", "nearest_dt_s", "nearest_from", "nearest_to", "nearest_radius_m")


def _geometry(net):
    node = net.find(f"junction[@id='{SITE}']")
    if node is None:
        raise ValueError("Missing junction 67")
    center = float(node.attrib["x"]), float(node.attrib["y"])
    lanes = {}
    for edge in net.findall("edge"):
        if edge.get("to") == SITE:
            direction = "incoming"
        elif edge.get("from") == SITE:
            direction = "outgoing"
        elif edge.get("function") == "internal" and edge.get("id").startswith(f":{SITE}_"):
            direction = "internal"
        else:
            continue
        for lane in edge.findall("lane"):
            lanes[lane.attrib["id"]] = edge.attrib["id"], direction
    if not lanes:
        raise ValueError("Missing lanes at junction 67")
    return center, lanes


def _events(directory, center, expected):
    events = []
    report = directory / "ssam.csv"
    if not expected and not report.exists():
        return events
    ids = json.loads((directory / "vehicles.ids.json").read_text())["vehicles"]
    with report.open(encoding="utf-8-sig", newline="") as source:
        listing = next((line for line in source if line.startswith("Conflict Listing,")), None)
        if not listing or int(listing.split(",")[1]) != expected:
            raise ValueError("SSAM listing does not match summary")
        count = 0
        for r in csv.DictReader(source, skipinitialspace=True):
            count += 1
            if r["ConflictType"] != "rear end":
                continue
            radius = math.dist(center, (float(r["X (min PET)"]), float(r["Y (min PET)"])))
            if not math.isfinite(radius):
                raise ValueError("Invalid SSAM position")
            if radius <= RADIUS_M:
                events.append(dict(time_s=float(r["Time (min TTC)"]), radius_m=radius,
                                   ttc_s=float(r["TTC"]), pet_s=float(r["PET"]),
                                   first=ids[r["FristVID"]], second=ids[r["SecondVID"]]))
        if count != expected:
            raise ValueError("Incomplete SSAM listing")
    return events


def _scan(source, step, center, lanes, events, expected, via):
    """One streaming pass. Retain the previous local frame and requested samples."""
    wanted = defaultdict(set)
    for event in events:
        t = event["time_s"]
        tick = round(t / step)
        if abs(t - tick * step) > .001:
            raise ValueError("SSAM time off FCD grid")
        wanted[tick].update(event[side] for side in PAIR)
    last, frame, samples = {}, {}, {}
    counts, changes = Counter(), defaultdict(list)
    tick, records = -1, 0
    needed = set()

    def observe(tag, attrs):
        nonlocal tick, records, last, frame, needed
        if tag == "timestep":
            tick += 1
            if not math.isclose(float(attrs["time"]), tick * step, abs_tol=.001):
                raise ValueError("Non-contiguous SUMO timestamps")
            last, frame, needed = frame, {}, wanted.get(tick)
        if tag != "vehicle":
            return
        records += 1
        lane = attrs["lane"]
        if needed and attrs["id"] in needed:
            samples[tick, attrs["id"]] = attrs
        if lane in through:
            vid = attrs["id"]
            old = last.get(vid)
            frame[vid] = lane
            if lane in CROSSING and float(attrs["speed"]) <= .1:
                counts["j299_" + CROSSING[lane] + "_stopped_s"] += step
            if old in via:
                stream = via[old]
                if lane.rsplit("_", 1)[0] == DESTINATION[stream]:
                    counts["j299_" + stream + "_passed"] += 1
            return
        if lane not in lanes:
            return
        vid = attrs["id"]
        if vid in frame:
            raise ValueError("Duplicate local vehicle in FCD frame")
        frame[vid] = lane
        old = last.get(vid)
        if old is None or old == lane:
            return
        edge, direction = lanes[lane]
        if lanes[old][0] != edge:
            return  # A turn, merge or split between links is not a lane change.
        distance = math.dist(center, (float(attrs["x"]), float(attrs["y"])))
        if not math.isfinite(distance):
            raise ValueError("Invalid FCD position")
        if distance <= OUTER_M:
            band = "30m" if distance <= RADIUS_M else "30_to_100m"
            counts[f"{direction}_{band}"] += 1
            changes[vid].append((tick * step, old, lane, distance))

    through = set(via) | CROSSING.keys() | {"v341_0", "v342_0", "v342_1"} if via else set()
    parser = expat.ParserCreate()
    parser.StartElementHandler = observe
    parser.ParseFile(source)
    if tick + 1 != expected["timesteps"] or records != expected["records"]:
        raise ValueError("Incomplete FCD trajectory")
    return samples, counts, changes


def report(directory):
    """Return the trial counts and one diagnostic row per 30 m rear-end event."""
    directory = Path(directory)
    settings = json.loads((directory / "summary.json").read_text())
    step = settings["step"]
    meta = {key: settings[key] for key in META[:-1]}
    path = directory / "network.net.xml"
    meta["network_sha256"] = sha256(path.read_bytes()).hexdigest()
    net = ET.parse(path)
    center, lanes = _geometry(net)
    # Discover connector IDs from the restored network. Each movement is
    # unsplit and longer than one simulation step at maximum vehicle speed.
    via = {c.get("from") + "_" + c.get("fromLane"): c.get("via")
           for c in net.findall("connection") if c.get("from") in ("v340", "v511")}
    restored = via.keys() == CROSSING.keys() and all(
        lane and lane.startswith(":299_") for lane in via.values())
    streams = {lane: CROSSING[src] for src, lane in via.items()} if restored else {}
    demand = (directory / "demand.rou.xml").read_bytes()
    if sha256(demand).hexdigest() != meta["demand_sha256"]:
        raise ValueError("Mismatched demand")
    types = {v.attrib["id"]: v.attrib["type"] for v in ET.fromstring(demand).findall("vehicle")}
    events = _events(directory, center, settings["ssam_conflicts"])
    with gzip.open(directory / "fcd.xml.gz", "rb") as source:
        samples, counts, changes = _scan(
            source, step, center, lanes, events, settings["ssam_trajectory"], streams)
    for event in events:
        event.update(meta)
        nearby = []
        for side in PAIR:
            vid, t = event[side], event["time_s"]
            sample = samples.get((round(t / step), vid))
            if sample is None:
                raise ValueError(f"Missing FCD sample for {vid} at {t}")
            event[f"{side}_type"] = types[vid]
            event[f"{side}_lane"] = sample["lane"]
            event[f"{side}_speed_m_s"] = float(sample["speed"])
            event[f"{side}_accel_m_s2"] = float(sample["acceleration"])
            for when, old, lane, radius in changes[vid]:
                dt = round(when - t, 6)
                if abs(dt) <= WINDOW_S:
                    nearby.append((abs(dt), dt, vid, old, lane, radius))
        first = event["first_lane"]
        event["same_incoming_lane"] = int(first == event["second_lane"] and first in lanes
                                          and lanes[first][1] == "incoming")
        event["change_30m"] = int(any(row[-1] <= RADIUS_M for row in nearby))
        event["change_100m"] = int(bool(nearby))
        if nearby:
            _, dt, vid, old, lane, radius = min(nearby)
            event.update(nearest_vehicle=vid, nearest_dt_s=dt,
                         nearest_from=old, nearest_to=lane, nearest_radius_m=radius)

    totals = dict(meta, rear_30m=len(events))
    for direction in DIRECTIONS:
        for band in ("30m", "30_to_100m"):
            key = f"{direction}_{band}"
            totals[key] = counts[key]
    for key in ("same_incoming_lane", "change_30m", "change_100m"):
        totals[f"rear_with_{key}"] = sum(e[key] for e in events)
    for stream in DESTINATION:
        for metric in ("passed", "stopped_s"):
            key = f"j299_{stream}_{metric}"
            totals[key] = counts[key] if restored else None
    return totals, events


def save(results, output):
    output = table_directory(output)
    output.mkdir(parents=True, exist_ok=True)
    totals, events = zip(*results)
    identity = {(r["network"], r["seed"], r["policy"]) for r in totals}
    if len(identity) != len(totals):
        raise ValueError("Duplicate network/seed/policy in lane audit")
    for name, fields, rows in (("67-lanes.csv", totals[0].keys(), totals),
                               ("67-rear.csv", EVENT_FIELDS, (e for group in events for e in group))):
        with (output / name).open("w", encoding="utf8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("directories", type=Path, nargs="+")
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        save(pool.map(report, args.directories), args.output)
