"""Index cumulative origin requests, departures and destination arrivals for replay."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import fmean
import xml.etree.ElementTree as ET


def _point(edge, index):
    """Mean of the lane starts (origin) or ends (destination) in SUMO metres."""
    points = [lane.attrib["shape"].split()[index].split(",") for lane in edge.findall("lane")]
    x, y = (fmean(float(point[i]) for point in points) for i in (0, 1))
    return dict(id=edge.attrib["id"], x=round(x, 6), y=round(y, 6), due=[], actual=[])


def _observed(path, field, step_ms):
    # SUMO tripinfo stamps the start of a step. The replay frame with index
    # i shows the state at (i + 1) * step, including events at i * step.
    events = {}
    for trip in ET.parse(path).iter("tripinfo"):
        ms = round(float(trip.attrib[field]) * 1000)
        if ms < 0:  # unfinished or not yet inserted
            continue
        vehicle = trip.attrib["id"]
        if vehicle in events or ms % step_ms:
            raise ValueError(f"Duplicate or off-grid {field} for {vehicle}")
        events[vehicle] = ms // step_ms
    return events


def endpoints(directory, step, count, departures=None):
    """Return sorted zero-based event frames per first/last route edge.

    Both due series use each requested departure time. Destination demand
    is not an estimated time of arrival. Retain requests still waiting for
    insertion, even though SUMO may omit these from tripinfo.
    """
    directory = Path(directory)
    step_ms = round(step * 1000)
    if step_ms <= 0 or count <= 0:
        raise ValueError("Expected a positive replay step and frame count")
    if departures is None:
        departures = _observed(directory / "all_tripinfo.xml", "depart", step_ms)
    arrivals = _observed(directory / "tripinfo.xml", "arrival", step_ms)
    edges = {e.attrib["id"]: e for e in ET.parse(directory / "network.net.xml").iter("edge")}
    demand = ET.parse(directory / "demand.rou.xml")
    routes = {r.attrib["id"]: r.attrib["edges"].split() for r in demand.findall("route")}
    origins, destinations = {}, {}
    seen = set()
    for car in demand.findall("vehicle"):
        vehicle = car.attrib["id"]
        route = routes[car.attrib["route"]]
        # First displayed time at or after the request. Integer milliseconds
        # keep requests exactly on the boundary in the correct frame.
        ms = round(float(car.attrib["depart"]) * 1000)
        due = max(0, (ms - 1) // step_ms)
        if vehicle in seen or ms < 0 or due >= count:
            raise ValueError(f"Duplicate or out-of-range request for {vehicle}")
        seen.add(vehicle)
        for groups, index in ((origins, 0), (destinations, -1)):
            edge = route[index]
            if edge not in groups:
                groups[edge] = _point(edges[edge], index)
            groups[edge]["due"].append(due)
        if vehicle in departures:
            departure = departures[vehicle]
            if not due <= departure < count:
                raise ValueError(f"Invalid departure for {vehicle}")
            origins[route[0]]["actual"].append(departure)
        if vehicle in arrivals:
            arrival = arrivals[vehicle]
            if vehicle not in departures or not departures[vehicle] <= arrival < count:
                raise ValueError(f"Invalid arrival for {vehicle}")
            destinations[route[-1]]["actual"].append(arrival)
    if not departures.keys() <= seen or not arrivals.keys() <= seen:
        raise ValueError("Observed a trip outside the requested demand")

    def ordered(groups):
        for point in groups.values():
            point["due"].sort()
            point["actual"].sort()
        return [groups[key] for key in sorted(groups)]

    return dict(origins=ordered(origins), destinations=ordered(destinations))


def _check(data, record, traffic):
    summary = record["summary"]

    def frames(side, field):
        return sorted(i for group in data[side] for i in group[field])

    due = frames("origins", "due")
    if len(due) != summary["requested"] or due != frames("destinations", "due"):
        raise ValueError("Origin and destination requests disagree with published demand")
    departures = frames("origins", "actual")
    if departures != traffic["entries"] or len(departures) != summary["departed"]:
        raise ValueError("Departures differ from the published FCD")
    arrivals = Counter(frames("destinations", "actual"))
    total = 0
    for index, frame in enumerate(record["frames"]):
        total += arrivals[index]
        if total != frame[1]:
            raise ValueError(f"Arrivals differ from replay at frame {index}")
    if total != summary["arrived"] or total != sum(arrivals.values()):
        raise ValueError("Arrival count differs from published summary")


def publish(docs, archive=None, baseline=None, improved=None):
    """Publish the ten seed-1 series, keyed by their exact trajectory chunks."""
    from .hourly import manifest
    traffic = manifest(docs, "traffic-data.js", "AREBIC_TRAFFIC_DATA")
    target = docs / "od-data.js"
    name = "AREBIC_OD"
    previous = manifest(docs, target.name, name) if target.exists() else {}
    current = {}
    for stem in ("hour", "improved"):
        data = manifest(docs, stem + ".js", "AREBIC_" + stem.upper())
        for record in data["records"].values():
            key = ".".join(record["chunks"])
            q = record["summary"]
            root = archive if stem == "hour" else (baseline if q["policy"] == "arebic" else improved)
            if root is None:
                if key not in previous:
                    raise ValueError(f"Missing endpoint source for {stem} {q['policy']}")
                current[key] = previous[key]
            else:
                folder = root / q["network"] / f"seed-{q['seed']}" / q["policy"]
                packed = folder / "packed.json"
                if (q != json.loads((folder / "summary.json").read_text()) or
                        sha256((folder / "demand.rou.xml").read_bytes()).hexdigest() != q["demand_sha256"] or
                        packed.exists() and json.loads(packed.read_text())["chunks"] != record["chunks"]):
                    raise ValueError(f"{folder} does not match the published replay")
                current[key] = endpoints(folder, q["step"], len(record["frames"]))
            _check(current[key], record, traffic[key])
    text = json.dumps(current, separators=(",", ":"), sort_keys=True, allow_nan=False)
    target.write_text(f"window.{name}={text};\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="root of the three-way hour study")
    parser.add_argument("--baseline", type=Path, help="root of the paired baseline")
    parser.add_argument("--improved", type=Path, help="root of the paired improved policy")
    parser.add_argument("--docs", type=Path, default=Path("docs"))
    args = parser.parse_args()
    if not any((args.archive, args.baseline, args.improved)):
        parser.error("Specify at least one endpoint source")
    publish(**vars(args))
