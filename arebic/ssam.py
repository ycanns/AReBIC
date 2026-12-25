"""Write SSAM 3.0 binary trajectories from Cartesian SUMO FCD XML.

See USDOT's Open Source SSAM File Format v3.0 and SSAMDLL/src/SSAM.cpp
in https://github.com/usdot-jpo-codehub/SSAM. The 3.0 reader consumes both
Z fields even for a flat network. Records have no inter-field padding.
"""

import gzip
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET


_FORMAT = struct.Struct("<BcfB")
_DIMENSIONS = struct.Struct("<BBf4i")
_TIMESTEP = struct.Struct("<Bf")
_VEHICLE = struct.Struct("<BiiB10f")

# Both vehicle types in scenario.py use these dimensions in metres.
_LENGTH = 4.76
_WIDTH = 1.5
TTC_LIMIT_S = 1.5
_CONVERTER = Path(__file__).resolve().parents[1] / "build" / "arebic-fcd"
_SOURCE = Path(__file__).with_name("fcd_to_trj.cpp")


def _network(path):
    net = ET.parse(path)
    location = net.find("location")
    if location is None or "convBoundary" not in location.attrib:
        raise ValueError(f"Missing SUMO convBoundary in {path}")
    x0, y0, x1, y1 = map(float, location.attrib["convBoundary"].split(","))
    if not (x0 < x1 and y0 < y1):
        raise ValueError("Invalid SUMO network boundary")
    links, lanes = {}, {}
    for edge in net.findall("edge"):
        link = len(links) + 1
        links[link] = edge.attrib["id"]
        for lane in edge.findall("lane"):
            lanes[lane.attrib["id"]] = link, int(lane.attrib["index"])
            # Perimeter lanes can extend beyond convBoundary. SUMO shapes
            # and FCD positions already include netOffset in the same frame.
            half = float(lane.get("width", "3.2")) / 2
            for point in lane.get("shape", "").split():
                x, y = map(float, point.split(",")[:2])
                x0, y0 = min(x0, x - half), min(y0, y - half)
                x1, y1 = max(x1, x + half), max(y1, y + half)
    # Bound the farthest rear corner relative to the front bumper centre.
    margin = math.hypot(_LENGTH, _WIDTH / 2)
    bounds = (math.floor(x0 - margin), math.floor(y0 - margin),
              math.ceil(x1 + margin), math.ceil(y1 + margin))
    return bounds, links, lanes


def _dimensions(bounds, fastest):
    # SSAM also checks projected centres against these dimensions. A vehicle
    # leaving the network can be extrapolated for up to the TTC horizon.
    x0, y0, x1, y1 = bounds
    margin = math.ceil(TTC_LIMIT_S * fastest)
    x0, y0, x1, y1 = x0 - margin, y0 - margin, x1 + margin, y1 + margin
    # ZoneGrid::ResetGrid allocates every 15 m cell in metric mode.
    nx = math.ceil(x1 / 15) - math.floor(x0 / 15)
    ny = math.ceil(y1 / 15) - math.floor(y0 / 15)
    if nx * ny > 5_575_680:
        raise ValueError("Network exceeds the SSAM 3 limit of 5,575,680 zones")
    return _DIMENSIONS.pack(1, 1, 1.0, x0, y0, x1, y1)


def _steps(source):
    events = ET.iterparse(source, events=("start", "end"))
    _, root = next(events)
    if root.tag != "fcd-export":
        raise ValueError("Expected SUMO fcd-export XML")
    for event, node in events:
        if event == "end" and node.tag == "timestep":
            yield node
            root.clear()


def _convert(fcd, trajectory, bounds, lanes):
    """Stream the Python implementation with at most two steps in memory."""
    vehicles = {}
    previous = {}
    last_time = None
    fastest = 0.0
    records = timesteps = 0
    open_fcd = gzip.open if Path(fcd).suffix == ".gz" else open
    with trajectory.open("wb") as out, open_fcd(fcd, "rb") as source:
        out.write(_FORMAT.pack(0, b"L", 3.0, 1))
        out.seek(_FORMAT.size + _DIMENSIONS.size)
        for step in _steps(source):
            time = float(step.attrib["time"])
            if not math.isfinite(time) or (last_time is not None and time <= last_time):
                raise ValueError("FCD times must be finite and strictly increasing")
            out.write(_TIMESTEP.pack(2, time))
            timesteps += 1
            current = {}
            for vehicle in step.findall("vehicle"):
                v = vehicle.attrib
                name = v["id"]
                if name in current:
                    raise ValueError(f"Duplicate FCD vehicle {name} at {time}")
                if v["lane"] not in lanes:
                    raise ValueError(f"Unknown FCD lane {v['lane']} for {name}")
                link, lane = lanes[v["lane"]]
                number = vehicles.setdefault(name, len(vehicles) + 1)
                speed = float(v["speed"])
                if "acceleration" in v:
                    acceleration = float(v["acceleration"])
                elif name in previous:
                    acceleration = (speed - previous[name]) / (time - last_time)
                else:
                    acceleration = 0.0
                current[name] = speed
                x, y = float(v["x"]), float(v["y"])
                heading = math.radians(float(v["angle"]))
                if speed < 0 or not all(map(math.isfinite, (x, y, heading, speed, acceleration))):
                    raise ValueError(f"Invalid FCD sample for {name} at {time}")
                fastest = max(fastest, speed)
                # SUMO reports the front bumper and clockwise degrees from north.
                rear_x = x - _LENGTH * math.sin(heading)
                rear_y = y - _LENGTH * math.cos(heading)
                # The SSAM reader silently drops centres outside its dimensions.
                if not (bounds[0] <= (x + rear_x) / 2 <= bounds[2] and
                        bounds[1] <= (y + rear_y) / 2 <= bounds[3]):
                    raise ValueError(f"Vehicle {name} outside network at {time}")
                out.write(_VEHICLE.pack(3, number, link, lane, x, y, rear_x, rear_y,
                                        _LENGTH, _WIDTH, speed, acceleration, 0.0, 0.0))
                records += 1
            previous, last_time = current, time
        if not timesteps:
            raise ValueError("No timesteps in FCD")
        out.seek(_FORMAT.size)
        out.write(_dimensions(bounds, fastest))
    return vehicles, timesteps, records


def _convert_native(fcd, trajectory, bounds, lanes):
    """Use Expat and zlib when the optional conversion tool has been built."""
    data = [" ".join(map(str, (*bounds, _LENGTH, _WIDTH)))]
    data.extend(f"{link} {index} {json.dumps(lane, ensure_ascii=False)}"
                for lane, (link, index) in lanes.items())
    converted = subprocess.run([str(_CONVERTER), str(fcd), str(trajectory)],
                               input="\n".join(data) + "\n", capture_output=True, encoding="utf8")
    if converted.returncode:
        raise ValueError(f"SSAM trajectory conversion failed: {converted.stderr.strip()}")
    header, *names = converted.stdout.splitlines()
    steps, records, count, fastest = header.split()
    steps, records = int(steps), int(records)
    vehicles = {name: i for i, name in enumerate(names, 1)}
    size = (_FORMAT.size + _DIMENSIONS.size + steps * _TIMESTEP.size + records * _VEHICLE.size)
    if len(vehicles) != int(count) or len(vehicles) != len(names) or trajectory.stat().st_size != size:
        raise ValueError("Incomplete native SSAM conversion")
    with trajectory.open("r+b") as out:
        out.write(_FORMAT.pack(0, b"L", 3.0, 1))
        out.write(_dimensions(bounds, float(fastest)))
    return vehicles, steps, records


def export_trj(fcd: Path, network: Path, destination: Path) -> dict:
    """Export an AReBIC run and write numeric-to-SUMO IDs to *.ids.json.

    Link numbers follow the network's edge order, including internal edges.
    Vehicle numbers follow first observation. Lane indices remain zero-based.
    Use --fcd-output.acceleration true for SUMO's measured accelerations.
    Otherwise estimate from consecutive speed samples, initially using zero.
    """
    destination = Path(destination)
    ids = destination.with_suffix(".ids.json")
    if {destination.resolve(), ids.resolve()} & {Path(fcd).resolve(), Path(network).resolve()}:
        raise ValueError("Output would overwrite an input")
    bounds, links, lanes = _network(network)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        trajectory = Path(temp) / "output.trj"
        native = (Path(fcd).suffix == ".gz" and sys.byteorder == "little"
                  and _CONVERTER.is_file() and _CONVERTER.stat().st_mtime >= _SOURCE.stat().st_mtime)
        convert = _convert_native if native else _convert
        vehicles, timesteps, records = convert(fcd, trajectory, bounds, lanes)
        mapping = Path(temp) / "ids.json"
        lookup = {"vehicles": {i: name for name, i in vehicles.items()}, "links": links}
        mapping.write_text(json.dumps(lookup, indent=2) + "\n", encoding="utf-8")
        mapping.replace(ids)
        trajectory.replace(destination)
    return {"timesteps": timesteps, "vehicles": len(vehicles),
            "records": records, "links": len(links)}


if __name__ == "__main__":
    # This optional accelerator leaves the official SSAM engine unchanged.
    _CONVERTER.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=_CONVERTER.parent) as temp:
        target = Path(temp) / "convert"
        subprocess.run(["c++", "-std=c++14", "-O3", "-ffp-contract=off", str(_SOURCE),
                        "-o", str(target), "-lexpat", "-lz"], check=True)
        target.replace(_CONVERTER)
    print(f"Built optional FCD converter at {_CONVERTER}")
