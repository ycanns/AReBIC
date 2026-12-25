"""Publish an hour of regional SUMO trajectories in independently seekable chunks.

The source is the same 0.5 s SSAM trajectory used in the analysis, plus
the actual controller grants. Only viewer coordinates are quantized. Each
minute stores tracks with a full position at entry and 0.1 m displacements
afterwards. The player loads a minute at a time, even when opened via file://.
"""
import argparse
import base64
from collections import Counter
import csv
import gzip
import hashlib
import json
import math
import mmap
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from .assessment import replay_conflicts
from .comparison import COLUMNS, POLICIES, pool_trials, verify_region
from .examples import version_assets
from .ssam import export_trj, _FORMAT, _DIMENSIONS, _TIMESTEP, _VEHICLE
from . import stops
from .coverage import coverage

BLOCK = 120  # half-second ticks
# SUMO vehicle ID (high bit CV), first tick, length, x, y, heading/grant, speed.
_START = struct.Struct("<HBBiiHB")
_DELTA = struct.Struct("<bbHB")
# Extract only these fields from the 50-byte SSAM vehicle record.
_POSE = struct.Struct("<xI5x4f8xf12x")
assert _POSE.size == _VEHICLE.size


def _json(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


def _write_block(output, tracks):
    blob = gzip.compress(b"".join(tracks), compresslevel=5, mtime=0)
    key = hashlib.sha256(blob).hexdigest()[:20]
    wrapper = b'window.AREBIC_STREAM.accept("' + key.encode() + b'","' + base64.b64encode(blob) + b'");\n'
    (output / (key + ".js")).write_bytes(wrapper)
    return key


def _index(directory):
    ids = json.loads((directory / "vehicles.ids.json").read_text())["vehicles"]
    cars = ET.parse(directory / "demand.rou.xml").findall("vehicle")
    equipment = {v.get("id"): v.get("type") == "cv" for v in cars}
    flags = {}
    for index, name in ids.items():
        vid = int(name.removeprefix("v"))
        if name != f"v{vid}" or not 0 <= vid < 32768:
            raise ValueError(f"Unexpected vehicle ID {name}")
        flags[int(index)] = (vid | (32768 if equipment[name] else 0), name)
    # SUMO writes trip arrivals at step start. The viewer uses step end.
    arrivals = Counter(float(v.get("arrival")) for v in
                       ET.parse(directory / "tripinfo.xml").findall("tripinfo"))
    return flags, arrivals


def _pack(source, directory, output, summary):
    flags, arrivals = _index(directory)
    grants = (directory / "grants.csv").read_text().splitlines() if summary["mode"] == "arebic" else None
    expected = summary["ssam_trajectory"]
    if summary["step"] != .5 or (grants is not None and len(grants) != expected["timesteps"]):
        raise ValueError("Expected one row of grants per 0.5 s step")
    pos = _FORMAT.size + _DIMENSIONS.size
    if _FORMAT.unpack_from(source) != (0, b"L", 3., 1):
        raise ValueError("Expected SSAM 3.0")
    blocks, frames = [], []
    arrived = samples = 0
    while pos < len(source):
        current, tracks = {}, []
        for tick in range(BLOCK):
            if pos == len(source):
                break
            tag, time = _TIMESTEP.unpack_from(source, pos)
            if tag != 2 or time != len(frames) * .5:
                raise ValueError("Unexpected time in SSAM file")
            pos += _TIMESTEP.size
            granted = set(grants[len(frames)].split(",")) if grants is not None else ()
            count = 0
            speed_sum = 0.
            while pos < len(source) and source[pos] == 3:
                key, fx, fy, rx, ry, speed = _POSE.unpack_from(source, pos)
                pos += _VEHICLE.size
                vid, name = flags[key]
                x, y = round(fx * 10), round(fy * 10)
                angle = round(math.degrees(math.atan2(fx - rx, fy - ry)) * 10) % 3600
                if name in granted:
                    angle |= 32768
                v = round(speed * 10)
                count += 1
                speed_sum += speed
                old = current.get(key)
                # Start a new track for discontinuities (including teleports).
                if (old and old[0] == tick - 1 and abs(x - old[1]) <= 127
                        and abs(y - old[2]) <= 127):
                    track = old[3]
                    track[3] += 1
                    track.extend(_DELTA.pack(x - old[1], y - old[2], angle, v))
                else:
                    track = bytearray(_START.pack(vid, tick, 1, x, y, angle, v))
                    tracks.append(track)
                current[key] = tick, x, y, track
            arrived += arrivals[time]
            samples += count
            frames.append([time + .5, arrived, None, round(speed_sum * 3.6 / count, 2) if count else None, count])
        blocks.append(_write_block(output, tracks))
    if (len(frames) != expected["timesteps"] or samples != expected["records"]
            or arrived != summary["arrived"] or frames[-1][0] != summary["duration"]):
        raise ValueError("Mismatched SSAM trajectory, trip totals or observation horizon")
    return dict(frames=frames, chunks=blocks, block=BLOCK, stream=True)


def pack(directory, output):
    """Rebuild temporary TRJ if it was removed after SSAM analysis."""
    output.mkdir(parents=True, exist_ok=True)
    summary = json.loads((directory / "summary.json").read_text())
    path = directory / "vehicles.trj"
    with TemporaryDirectory(dir=directory) as temp:
        if not path.exists():
            path = Path(temp) / "vehicles.trj"
            result = export_trj(directory / "fcd.xml.gz", directory / "network.net.xml", path)
            if (result != summary["ssam_trajectory"] or
                    path.with_suffix(".ids.json").read_bytes() != (directory / "vehicles.ids.json").read_bytes()):
                raise ValueError("Rebuilt TRJ does not match analyzed vehicle data")
        with path.open("rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as source:
            payload = _pack(source, directory, output, summary)
    return payload


def _points(lane):
    return [list(map(float, p.split(",")[:2])) for p in lane.get("shape").split()]


def _midline(a, b):
    # Neighbouring SUMO lanes can have different vertex counts on curves.
    # Match distances along each lane instead of matching vertex indices.
    def stations(points):
        lengths = [0.]
        for p, q in zip(points, points[1:]):
            lengths.append(lengths[-1] + math.dist(p, q))
        return [d / lengths[-1] for d in lengths]

    def sample(points, pos, t):
        for j in range(1, len(pos)):
            if pos[j] >= t and pos[j] > pos[j - 1]:
                f = (t - pos[j - 1]) / (pos[j] - pos[j - 1])
                return [x + (y - x) * f for x, y in zip(points[j - 1], points[j])]
        return points[-1]

    p, q = stations(a), stations(b)
    return [[round((x + y) / 2, 2) for x, y in zip(sample(a, p, t), sample(b, q, t))]
            for t in sorted(set(p + q))]


def geometry(directory):
    net = ET.parse(directory / "network.net.xml")
    x0, y0, x1, y1 = map(float, net.find("location").get("convBoundary").split(","))
    ids = {program.get("id") for program in net.findall("tlLogic")}
    nodes = [dict(id=node.get("id"), x=float(node.get("x")), y=float(node.get("y")))
             for node in net.findall("junction") if node.get("id") in ids]
    priority_ids = {"32", "82", "335"}
    # The archived three-way comparison used two independent priority nodes.
    # Only mark 299 as restored when both original movements share one node.
    merged = net.find("junction[@id='299']")
    if (merged is not None and net.find("junction[@id='300']") is None and
            {"v511_0", "v340_0", "v340_1"} <= set(merged.get("incLanes", "").split())):
        priority_ids.update({"299", "302"})
    priority = [dict(id=node.get("id"), x=float(node.get("x")), y=float(node.get("y")))
                for node in net.findall("junction[@type='priority']")
                if node.get("id") in priority_ids]
    approaches = {(c.get("from"), c.get("fromLane")) for c in net.findall("connection[@tl]")}
    dividers, stops, lanes, exit76 = [], [], [], []
    for edge in net.findall("edge"):
        last = None
        for lane in edge.findall("lane"):
            points = _points(lane)
            lanes.append(points)
            if edge.get("id") == "v76" and edge.get("from") == "67":
                exit76.append(points)
            if edge.get("function") == "internal":
                continue
            if last is not None:
                dividers.append(_midline(last, points))
            last = points
            if (edge.get("id"), lane.get("index")) in approaches:
                (a, b), (x, y) = points[-2:]
                d = math.hypot(y - b, x - a)
                half = float(lane.get("width", "3.5")) / 2
                stops.append([[round(x + (y - b) * w / d, 2), round(y - (x - a) * w / d, 2)]
                              for w in (-half, half)])
    return dict(junctions=nodes, priority=priority, exit76=exit76, center=[(x0 + x1) / 2, (y0 + y1) / 2],
                lanes=lanes, markings=dict(dividers=dividers, stops=stops), coverage=coverage(net))


def incidents(directory):
    """Keep SUMO collision events separate from surrogate conflicts."""
    events = []
    for c in ET.parse(directory / "collisions.xml").findall("collision"):
        x, y = map(float, c.attrib["colliderFront"].split(",")[:2])
        events.append(dict(time=float(c.attrib["time"]), x=x, y=y, lane=c.attrib["lane"],
                           type=c.attrib["type"], first=c.attrib["collider"], second=c.attrib["victim"],
                           first_m_s=float(c.attrib["colliderSpeed"]),
                           second_m_s=float(c.attrib["victimSpeed"])))
    return events


def record(directory, packed):
    summary = json.loads((directory / "summary.json").read_text())
    conflicts = replay_conflicts(directory, summary["step"])
    if len(conflicts) != summary["ssam_conflicts"]:
        raise ValueError("SSAM event count does not match replay")
    return dict(packed, summary=summary, conflicts=conflicts, incidents=incidents(directory),
                replay_step=summary["step"])


def manifest(docs, name, global_name):
    script = (docs / name).read_text(encoding="utf8")
    prefix = f"window.{global_name}="
    if not script.startswith(prefix) or not script.endswith(";\n"):
        raise ValueError(f"Invalid replay manifest {name}")
    return json.loads(script[len(prefix):-2])


def track_names(data):
    return {f"{key}.js" for record in data["records"].values() for key in record["chunks"]}


def publish(root: Path, docs: Path):
    """Build the two-map release from the paired runs documented in README."""
    data = dict(maps={}, records={})
    collisions = []
    with TemporaryDirectory(dir=root) as temp:
        stage = Path(temp)
        for network, count in (("va", 17071), ("district", 6494)):
            results, plans, observations = [], [], []
            for seed in (1, 2, 3):
                directory = root / network / f"seed-{seed}"
                search = directory / "search"
                selection = json.loads((search / "optimization.json").read_text())
                rows = [json.loads((directory / policy / "summary.json").read_text())
                        for policy in POLICIES]
                verify_region(directory, search, selection, POLICIES, rows)
                for row in rows:
                    if (row["network"] != network or row["requested"] != count or
                            row["seed"] != seed or row["duration"] != 3600 or row["scale"] != 1 or
                            row["step"] != .5 or row["penetration"] != .5 or not row["ssam_only"]):
                        raise ValueError(f"Incorrect hourly settings in {directory}")
                    events = incidents(directory / row["policy"])
                    if len(events) != row["collisions"]:
                        raise ValueError("Incomplete SUMO collision log")
                    collisions.extend(dict(e, network=network, seed=seed, policy=row["policy"])
                                      for e in events)
                    entries = stops.report(directory / row["policy"])
                    if (len(entries) != row["regional"]["signals"] or
                            any(e["demand_sha256"] != row["demand_sha256"] or
                                e["seed"] != seed or e["policy"] != row["policy"] or
                                e["network"] != network or e["entries"] != e["stopped"] + e["rolling"]
                                for e in entries)):
                        raise ValueError("Inconsistent junction observations")
                    observations.extend(entries)
                for candidate in selection["results"]:
                    plans.append(dict(candidate, selected=candidate["plan"] == selection["best_plan"]))
                results.extend(rows)

            pooled = pool_trials(network, 3, results)["pooled"]
            first = root / network / "seed-1"
            data["maps"][network] = geometry(first / "fixed")
            for policy, total in zip(POLICIES, pooled):
                directory = first / policy
                key = network if policy == "fixed" else f"{network}_{policy}"
                packed = pack(directory, stage / "tracks")
                visits = {r["junction"]: {k: r[k] for k in stops.FIELDS}
                          for r in observations if r["seed"] == 1 and r["policy"] == policy}
                data["records"][key] = dict(record(directory, packed), pooled=total, stops=visits)

            _table(stage / f"{network}-trials.csv", COLUMNS, results)
            stops.save(observations, stage / f"{network}-stops.csv")
            _table(stage / f"{network}-signals.csv",
                   ("network", "seed", "plan", "feasible", "selected", "requested",
                    "arrived", "total_delay_s", "delay_per_request_s", "vehicle_km",
                    "collisions", "teleports", "demand_sha256"), plans)

        _table(stage / "collisions.csv", ("network", "seed", "policy", "time", "type", "lane",
               "first", "second", "first_m_s", "second_m_s", "x", "y"), collisions)
        (stage / "hour.js").write_text("window.AREBIC_HOUR=" + _json(data) + ";\n", encoding="utf8")
        # Content-addressed chunks from older builds can be removed only after
        # the complete replacement has been generated and checked.
        tracks = docs / "tracks"
        tracks.mkdir(exist_ok=True, parents=True)
        old = {p for p in tracks.glob("*.js") if len(p.stem) == 20 and
               all(c in "0123456789abcdef" for c in p.stem)}
        if (docs / "improved.js").exists():
            other = manifest(docs, "improved.js", "AREBIC_IMPROVED")
            keep = track_names(other)
            old = {p for p in old if p.name not in keep}
        for p in (stage / "tracks").iterdir():
            target = tracks / p.name
            shutil.move(str(p), str(target))
            old.discard(target)
        for p in stage.glob("*.csv"):
            p.replace(docs / p.name)
        (stage / "hour.js").replace(docs / "hour.js")
        version_assets()
        for p in old:
            p.unlink()


def _table(path, columns, rows):
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs/hour"))
    publish(parser.parse_args().root, Path("docs"))
