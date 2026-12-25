"""Measure queues on exit v76 from VA signal 67 and crossing flows at 302.

python -m arebic.exit_audit --output runs/v76.csv --workers 3 TRIAL_DIR ...

Times use raw FCD samples. A passage starts at the first front bumper on v76
and ends at the first consecutive sample on :101 or v77. Holding time on v76
counts all visits, including those still on the link when the run ends.
For 302, major = v349 to v348, minor = v344 to v347. Stopped vehicle-seconds
are on these internal paths only. Passage requires a consecutive exit sample.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

if __package__:
    from .public_tables import table_path
else:
    from public_tables import table_path


CAR_M = 4.76
SPACE_M = CAR_M + 2.5
HALT_M_S = .1
QUEUE_M_S = 1.4
CHUNK = 1 << 20
# The compressed SUMO export from ssam_options uses double-quoted attributes.
# Search for the local lanes before decoding individual vehicle records.
LOCAL = re.compile(rb' lane="(?:v76_|v77_|:101_|:67_|:302_|v347_|v348_)')
TIME = re.compile(rb'time="([0-9.]+)"')
STREAMS = {("v349", "v348"): "major", ("v344", "v347"): "minor"}


def _frames(source):
    """Yield complete bodies even when a read splits a timestep or a vehicle."""
    tail = b""
    seen = False
    while block := source.read(CHUNK):
        bodies = (tail + block).split(b"<timestep ")
        tail = bodies.pop()
        if bodies and not seen:
            if b"<fcd-export" not in bodies.pop(0):
                raise ValueError("Expected SUMO fcd-export")
            seen = True
        yield from bodies
    if not seen or b"</fcd-export>" not in tail:
        raise ValueError("Incomplete FCD export")
    yield tail


def _geometry(net):
    node = net.find("junction[@id='67']")
    link = net.find("edge[@id='v76']")
    if node is None or link is None or (link.get("from"), link.get("to")) != ("67", "101"):
        raise ValueError("Expected v76 from 67 to 101")
    center = float(node.attrib["x"]), float(node.attrib["y"])
    geometry = {}
    for lane in link.findall("lane"):
        # Both lanes are straight. Their drawn lengths differ slightly from
        # SUMO's shared link length, so project and scale to lane position.
        a, b = lane.attrib["shape"].split()
        x, y = map(float, a.split(",")[:2])
        u, v = map(float, b.split(",")[:2])
        dx, dy = u - x, v - y
        length = float(lane.attrib["length"])
        scale = length / (dx * dx + dy * dy)
        geometry[lane.attrib["id"]] = (int(lane.attrib["index"]), x, y, dx * scale, dy * scale, length)
    feeders = {c.get("via"): int(c.attrib["toLane"]) for c in net.findall("connection")
               if c.get("tl") == "67" and c.get("to") == "v76"}
    if (set(geometry) != {"v76_0", "v76_1"} or set(feeders.values()) != {0, 1}
            or not all(lane and lane.startswith(":67_") for lane in feeders)):
        raise ValueError("Inconsistent lanes feeding v76")
    return center, geometry, feeders


def _events(directory, center, step, summary):
    """Join both SSAM vehicle IDs at minimum TTC. Radius uses minimum PET."""
    target = summary["ssam_conflicts"]
    grouped = defaultdict(list)
    total = local = 0
    report = directory / "ssam.csv"
    if target == 0 and not report.exists():
        log = (directory / "ssam.log").read_text().splitlines()
        if not {"Analysis complete.", "No conflicts to export to a .csv file."} <= set(log):
            raise ValueError("Unconfirmed empty SSAM analysis")
        return grouped, local
    ids = json.loads((directory / "vehicles.ids.json").read_text())["vehicles"]
    with report.open(encoding="utf-8-sig", newline="") as stream:
        listing = next((line for line in stream if line.startswith("Conflict Listing,")), None)
        if not listing or int(listing.split(",")[1]) != target:
            raise ValueError("SSAM listing does not match summary")
        for row in csv.DictReader(stream, skipinitialspace=True):
            total += 1
            if row["ConflictType"] != "rear end":
                continue
            t = float(row["Time (min TTC)"])
            tick = round(t / step)
            if not (0 <= t < summary["duration"]) or abs(t - tick * step) > .001:
                raise ValueError("SSAM time off FCD grid")
            point = float(row["X (min PET)"]), float(row["Y (min PET)"])
            if not all(map(math.isfinite, point)):
                raise ValueError("Invalid SSAM position")
            near = math.dist(point, center) <= 30.
            local += near
            grouped[tick].append((ids[row["FristVID"]], ids[row["SecondVID"]], near))
    if total != target:
        raise ValueError("Incomplete SSAM listing")
    return grouped, local


def _local(frame, geometry, feeders, via, last, crossing):
    current, exits, upstream = {}, set(), set()
    inside = {}
    lanes = [[], []]
    for match in LOCAL.finditer(frame):
        start = frame.rfind(b"<vehicle ", 0, match.start())
        end = frame.find(b"/>", match.end())
        if min(start, end) < 0:
            raise ValueError("Incomplete FCD vehicle")
        car = ET.fromstring(frame[start:end+2]).attrib
        lane, vid = car["lane"], car["id"]
        if lane in via:
            stream, target = via[lane]
            inside[vid] = (stream, target)
            if float(car["speed"]) <= HALT_M_S:
                crossing[f"j302_{stream}_stopped_s"] += 1
            continue
        if lane.startswith(("v347_", "v348_")):
            if vid in last and last[vid][1] == lane.rsplit("_", 1)[0]:
                crossing[f"j302_{last[vid][0]}_passed"] += 1
            continue
        if lane.startswith(("v77_", ":101_")):
            exits.add(vid)
            continue
        speed = float(car["speed"])
        if speed < 0 or not math.isfinite(speed):
            raise ValueError("Invalid FCD speed")
        if lane in feeders and speed <= HALT_M_S:
            upstream.add(feeders[lane])
        if lane not in geometry:
            continue
        if vid in current:
            raise ValueError("Duplicate vehicle on v76")
        index, x, y, dx, dy, length = geometry[lane]
        position = (float(car["x"]) - x) * dx + (float(car["y"]) - y) * dy
        if not -.02 <= position <= length + .02:
            raise ValueError("Invalid projected position on v76")
        lanes[index].append((min(length, max(0., position)), speed))
        current[vid] = speed <= HALT_M_S
    return current, exits, upstream, lanes, inside


def _queue(cars):
    """Largest slow platoon per lane, with one vehicle space allowed per gap."""
    stopped = size = peak = 0
    blocked = False
    previous = rear = longest = 0.
    for pos, speed in sorted(cars):
        if speed <= HALT_M_S:
            stopped += 1
            # Would a new vehicle and its following gap fit behind this car?
            blocked |= pos - CAR_M < SPACE_M - 1e-8
        if speed > QUEUE_M_S:
            size = 0
            continue
        if not size or pos - previous - CAR_M > SPACE_M + 1e-8:
            size, rear = 0, max(0., pos - CAR_M)
        size += 1
        previous = pos
        peak = max(peak, size)
        longest = max(longest, pos - rear)
    return stopped, blocked, peak, longest


def _scan(source, settings, geometry, feeders, events, history, slow_history, via, teleports):
    step = settings["step"]
    inside = {}
    crossing = {f"j302_{s}_{k}": 0 for s in STREAMS.values() for k in ("passed", "stopped_s")}
    previous = {}
    records = ticks = 0
    entries = passed = interrupted = elapsed = 0
    stopped_visits = stopped = blocked = both_blocked = spillback = 0
    queued = slow = 0
    peak_count = peak_stopped = 0
    longest = 0.
    any_rear = any_local = both_rear = both_local = 0
    for tick, frame in enumerate(_frames(source)):
        stamp = TIME.match(frame)
        if not stamp or abs(float(stamp[1]) - tick * step) > .001:
            raise ValueError("Non-contiguous FCD timestamps")
        ticks += 1
        count = frame.count(b"<vehicle ")
        if frame.count(b' lane="') != count:
            raise ValueError("Expected standard SUMO FCD attributes")
        records += count
        # SUMO may place the collider on its exit in the very same step.
        # That apparent continuous link transition is not a passage.
        for vid in teleports.get(tick, ()):
            inside.pop(vid, None)
            if vid in previous:
                previous.pop(vid)
                interrupted += 1
        current, exits, upstream, lanes, inside = _local(frame, geometry, feeders, via, inside, crossing)
        for vid in previous.keys() - current.keys():
            start, _ = previous.pop(vid)
            if vid in exits:
                passed += 1
                elapsed += tick - start
            else:
                interrupted += 1
        for vid, halted in current.items():
            if vid not in previous:
                entries += 1
            start, seen = previous.get(vid, (tick, False))
            stopped_visits += halted and not seen
            previous[vid] = (start, seen or halted)
        queue = [_queue(lane) for lane in lanes]
        queued += any(values[2] >= 2 for values in queue)
        slow += sum(speed <= QUEUE_M_S for lane in lanes for _, speed in lane)
        held = {i for i, values in enumerate(queue) if values[1]}
        blocked += bool(held)
        both_blocked += len(held) == 2
        spillback += bool(upstream & held)
        halts = [values[0] for values in queue]
        if history is not None:
            history.append(halts)
        if slow_history is not None:
            slow_history.append([values[2] for values in queue])
        stopped += sum(halts)
        peak_stopped = max(peak_stopped, sum(halts))
        for _, _, size, length in queue:
            peak_count = max(peak_count, size)
            longest = max(longest, length)
        for first, second, near in events.get(tick, ()):
            a, b = first in current, second in current
            any_rear += a or b
            any_local += (a or b) and near
            both_rear += a and b
            both_local += a and b and near
    expected = settings["ssam_trajectory"]
    if (ticks != expected["timesteps"] or records != expected["records"] or
            not math.isclose(ticks * step, settings["duration"])):
        raise ValueError("Incomplete FCD trajectory")
    for stream in STREAMS.values():
        crossing[f"j302_{stream}_stopped_s"] *= step
    return dict(v76_entries=entries, v76_passed=passed, v76_pending=len(previous),
                v76_interrupted=interrupted, v76_passage_s=elapsed * step,
                v76_mean_passage_s=elapsed * step / passed if passed else None,
                v76_stopped_visits=stopped_visits, v76_stopped_s=stopped * step,
                v76_queue_s=queued * step, v76_slow_vehicle_s=slow * step,
                v76_blocked_s=blocked * step, v76_both_blocked_s=both_blocked * step,
                v76_spillback_s=spillback * step, v76_max_queue_vehicles=peak_count,
                v76_max_queue_m=round(longest, 3), v76_max_stopped_vehicles=peak_stopped,
                v76_rear_end=any_rear, v76_rear_end_30m=any_local,
                v76_both_rear_end=both_rear, v76_both_rear_end_30m=both_local, **crossing)


def report(directory, *, history=None, slow_history=None):
    """Append [lane 0, lane 1] stop counts and/or longest slow strings to supplied lists."""
    if history or slow_history or (history is not None and history is slow_history):
        raise ValueError("Supply separate empty histories")
    directory = Path(directory)
    summary = json.loads((directory / "summary.json").read_text())
    raw = (directory / "network.net.xml").read_bytes()
    net = ET.fromstring(raw)
    center, geometry, feeders = _geometry(net)
    via = {c.get("via"): (STREAMS[c.get("from"), c.get("to")], c.get("to"))
           for c in net.findall("connection") if (c.get("from"), c.get("to")) in STREAMS}
    if net.find("junction[@id='302']") is not None and (
            sorted(s for s, _ in via.values()) != ["major", "major", "minor"]
            or not all(lane and lane.startswith(":302_") for lane in via)):
        raise ValueError("Inconsistent crossing connectors at 302")
    demand = (directory / "demand.rou.xml").read_bytes()
    if sha256(demand).hexdigest() != summary["demand_sha256"]:
        raise ValueError("Mismatched demand")
    for vehicle in ET.fromstring(demand).findall("vType"):
        if float(vehicle.attrib["length"]) != CAR_M or float(vehicle.get("minGap", "2.5")) != 2.5:
            raise ValueError("Unexpected vehicle size or gap")
    events, local = _events(directory, center, summary["step"], summary)
    teleports = defaultdict(set)
    if summary.get("teleports"):
        for event in ET.parse(directory / "collisions.xml").findall("collision"):
            tick = round(float(event.attrib["time"]) / summary["step"])
            teleports[tick].add(event.attrib["collider"])
    row = {k: summary[k] for k in ("network", "seed", "policy")}
    row.update(guard67=summary.get("guard67") or None, demand_sha256=summary["demand_sha256"],
               network_sha256=sha256(raw).hexdigest(), step=summary["step"], duration=summary["duration"])
    with gzip.open(directory / "fcd.xml.gz", "rb") as source:
        counts = _scan(source, summary, geometry, feeders, events, history, slow_history, via, teleports)
    row.update(counts, j67_rear_end_30m=local)
    return row


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--workers", type=int, default=1)
    cli.add_argument("directories", type=Path, nargs="+")
    args = cli.parse_args()
    if args.workers < 1:
        cli.error("Use a positive worker count")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(report, args.directories))
    output = table_path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
