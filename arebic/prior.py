"""Extract short, separate collision replays from the archived VA AReBIC runs."""

import argparse
import gzip
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET


# Original junction, seed and SUMO collision time at revision cda536a.
EVENTS = (("32", 1, 2398.), ("82", 1, 1354.5), ("335", 2, 1662.))


def _window(path, time):
    """Read just the 17 requested time steps, skipping unrelated XML."""
    start = f'<timestep time="{time - 8:.2f}"'.encode()
    end = f'<timestep time="{time + .5:.2f}"'.encode()
    data = bytearray()
    with gzip.open(path, "rb") as stream:
        for marker in (start, end):
            while True:
                index = data.find(marker)
                if index != -1:
                    break
                if marker == start:
                    del data[:-len(start)]
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    raise ValueError(f"Missing {marker!r} in {path}")
                data.extend(chunk)
            if marker == start:
                del data[:index]
    return ET.fromstring(b"<clip>" + data[:index] + b"</clip>")


def _point(value):
    return tuple(map(float, value.split(",")))


def extract(root, junction, seed, time):
    directory = root / f"seed-{seed}" / "arebic"
    event, = (c.attrib for c in ET.parse(directory / "collisions.xml").findall("collision")
              if c.get("lane").startswith(f":{junction}_") and float(c.get("time")) == time)
    x, y = _point(event["colliderFront"])
    lanes = []
    for lane in ET.parse(directory / "network.net.xml").iterfind("edge/lane"):
        line = [_point(p) for p in lane.get("shape").split()]
        xs, ys = zip(*line)
        if min(xs) <= x + 130 and max(xs) >= x - 130 and min(ys) <= y + 130 and max(ys) >= y - 130:
            lanes.append(line)
    frames = []
    for step in _window(directory / "fcd.xml.gz", time):
        t = float(step.get("time"))
        cars = {}
        for car in step:
            fx, fy = float(car.get("x")), float(car.get("y"))
            if math.hypot(fx - x, fy - y) <= 120:
                name = car.get("id")
                cars[name] = [name, fx, fy, float(car.get("angle")), float(car.get("speed"))]
        if t == time:
            # A teleport can already have removed a participant from the FCD.
            for key in ("collider", "victim"):
                fx, fy = _point(event[key + "Front"])
                rx, ry = _point(event[key + "Back"])
                angle = round(math.degrees(math.atan2(fx - rx, fy - ry)) % 360, 2)
                cars[event[key]] = [event[key], fx, fy, angle, float(event[key + "Speed"])]
        frames.append([t, list(cars.values())])
    if [t for t, cars in frames] != [time - 8 + i / 2 for i in range(17)]:
        raise ValueError("Incomplete 0.5 s collision replay")
    return dict(id=junction, seed=seed, time=time, first=event["collider"],
                second=event["victim"], x=x, y=y, lanes=lanes, frames=frames)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="pre-correction VA results")
    parser.add_argument("--output", type=Path, default=Path("docs/prior.js"))
    args = parser.parse_args()
    clips = {j: extract(args.root, j, s, t) for j, s, t in EVENTS}
    args.output.write_text("window.AREBIC_PRIOR=" + json.dumps(
        clips, separators=(",", ":"), allow_nan=False) + ";\n", encoding="utf8")


if __name__ == "__main__":
    main()
