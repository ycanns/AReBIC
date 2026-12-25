"""Replay the approach portion observed by each signal's AReBIC controller."""

import xml.etree.ElementTree as ET

from .controller import CHECKPOINTS
from .va_geometry import _trace


def _approach(trace, start):
    """Clip at a SUMO lane position and keep all downstream bends."""
    for i, ((x, y, a), (u, v, b)) in enumerate(zip(trace, trace[1:])):
        if b > start:
            f = (start - a) / (b - a)
            first = [round(x + f * (u - x), 4), round(y + f * (v - y), 4)]
            return [first] + [[x, y] for x, y, _ in trace[i + 1:]]
    raise ValueError("No lane geometry after the outer AReBIC checkpoint")


def coverage(net, *, extensions=None):
    """Return possible OBU–RSE contact lanes for a SUMO XML tree or path.

    By default observation starts on the final incoming lane only. For a run
    using upstream links, pass its exact lane mapping, including connectors.
    A map can be shared by different signal plans, so its consumer must also
    check the replay mode. Coordinates run from upstream to downstream.
    """
    if not isinstance(net, (ET.ElementTree, ET.Element)):
        net = ET.parse(net)
    sources = {}
    for turn in net.findall("connection[@tl]"):
        lane = turn.attrib["from"] + "_" + turn.attrib["fromLane"]
        junction = turn.attrib["tl"]
        if sources.setdefault(lane, junction) != junction:
            raise ValueError(f"Multiple controllers for approach {lane}")

    lanes = {lane.attrib["id"]: lane.attrib for lane in net.findall("edge/lane")}
    limit = CHECKPOINTS[0][0]

    def section(name, target, offset):
        lane = lanes[name]
        length = float(lane["length"])
        # SUMO lane lengths may differ from their drawn polyline lengths.
        # Use the same stationing in metres as the internal movement traces.
        distance = min(length, limit - offset)
        points = _approach(_trace(lanes, [name]), length - distance)
        return dict(junction=sources[target], lane=name, width=float(lane["width"]),
                    length=distance, points=points, target=target, offset=offset, start=False)

    entries = {name: section(name, name, 0.) for name in sources}
    sections = list(entries.values())
    for name, link in (extensions or {}).items():
        if (name in sources or link.target not in sources or link.offset <= 0
                or link.length != float(lanes[name]["length"])):
            raise ValueError(f"Inconsistent upstream link {name}")
        if link.offset >= limit:
            continue
        item = section(name, link.target, link.offset)
        sections.append(item)
        # Each approved upstream chain is one-to-one. Draw one marker at
        # its farthest visible point, even if the chain ends before 91.44 m.
        if link.offset > entries[link.target]["offset"]:
            entries[link.target] = item
    for item in entries.values():
        item["start"] = True
    return dict(range_m=limit, lanes=sections)
