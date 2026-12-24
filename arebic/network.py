"""Resolve VISSIM detector numbers and the physical junction built by netconvert."""

from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET

from .paths import path_for


@dataclass(frozen=True)
class Movement:
    index: int                         # SUMO traffic light link index
    detector: int                      # AReBIC approach 1..12
    turn: str
    cells: tuple[tuple[int, float], ...]
    speed_limit: float                 # minimum internal lane limit (m/s)
    foes: frozenset[int]               # other signal indices


@dataclass
class Network:
    lengths: dict[str, float]
    movements: dict[tuple[str, str], Movement]  # (incoming lane ID, destination edge)
    center: tuple[float, float]
    lanes: list[list[tuple[float, float]]]

    @classmethod
    def load(cls, path: Path) -> "Network":
        root = ET.parse(path)
        junction = root.find("junction[@id='J']")
        if junction is None:
            raise ValueError("Expected the AReBIC junction J")
        center = (float(junction.attrib["x"]), float(junction.attrib["y"]))
        lanes = {lane.attrib["id"]: lane.attrib for lane in root.iter("lane")}
        shapes = [[tuple(map(float, point.split(","))) for point in lane["shape"].split()]
                  for lane in lanes.values()]
        lengths = {key: float(lane["length"]) for key, lane in lanes.items()}
        via = {c.attrib["from"] + "_" + c.attrib["fromLane"]: c.get("via")
               for c in root.iter("connection") if c.attrib["from"].startswith(":")}
        # A link may be split at a waiting point. Its LAST internal lane gives
        # the request index, which need not equal its TLS link index.
        ends = junction.attrib["intLanes"].split()
        masks = {int(req.attrib["index"]): req.attrib["foes"][::-1]
                 for req in junction.iter("request")}
        links = {}
        for c in root.findall("connection[@tl='J']"):
            parts = [c.attrib["via"]]
            while via.get(parts[-1]):
                parts.append(via[parts[-1]])
            inbound = c.attrib["from"] + "_" + c.attrib["fromLane"]
            outgoing = c.attrib["to"] + "_" + c.attrib["toLane"]
            detector = "SENW".index(inbound[0]) * 3 + 3 - int(c.attrib["fromLane"])
            turn = {"s": "T", "l": "L", "r": "R"}[c.attrib["dir"]]
            length = sum(lengths[p] for p in parts)
            speed = min(float(lanes[p]["speed"]) for p in parts)
            index = int(c.attrib["linkIndex"])
            links[index] = (inbound, outgoing, ends.index(parts[-1]), detector, turn,
                            path_for(detector, turn, length), speed)
        if set(links) != set(range(36)) or len(ends) != 36:
            raise ValueError("Expected 36 individually controlled movements")
        movements = {}
        for i, (src, dst, request, detector, turn, cells, speed) in links.items():
            # Explicitly guard merges as well as conflicts in either direction.
            foes = frozenset(j for j, (other_src, other_dst, other, *_) in links.items()
                             if i != j and (src == other_src or dst == other_dst
                                            or masks[request][other] == "1"
                                            or masks[other][request] == "1"))
            movements[src, dst.rsplit("_", 1)[0]] = Movement(i, detector, turn, cells, speed, foes)
        if len(movements) != 36:
            raise ValueError("Missing or ambiguous lane-to-destination mapping")
        return cls(lengths, movements, center, shapes)
