"""Resolve VISSIM detector numbers and the physical junction built by netconvert."""

from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET

from .paths import path_for
from .turns import separated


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
        shapes = {name: [tuple(map(float, p.split(","))) for p in lane["shape"].split()]
                  for name, lane in lanes.items()}
        lengths = {key: float(lane["length"]) for key, lane in lanes.items()}
        via = {c.attrib["from"] + "_" + c.attrib["fromLane"]: c.get("via")
               for c in root.iter("connection") if c.attrib["from"].startswith(":")}
        # A link may be split at a waiting point. Its LAST internal lane gives
        # the request index, which need not equal its TLS link index.
        ends = junction.attrib["intLanes"].split()
        masks = {int(req.attrib["index"]): req.attrib["foes"][::-1]
                 for req in junction.iter("request")}
        links, traces = {}, {}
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
            traces[index] = [point for part in parts for point in shapes[part]]
            links[index] = (inbound, outgoing, ends.index(parts[-1]), detector, turn,
                            path_for(detector, turn, length), speed)
        if set(links) != set(range(36)) or len(ends) != 36:
            raise ValueError("Expected 36 individually controlled movements")
        movements = {}
        foes = {i: set() for i in links}
        for i, (src, dst, request, detector, turn, cells, speed) in sorted(links.items()):
            target = dst.rsplit("_", 1)[0]
            for j in range(i + 1, len(links)):
                source, dest, other, _, direction, path, _ = links[j]
                # SUMO can flag all opposing turns into one exit road.
                # Exempt only physically separate pairs with disjoint cells.
                if (src != source and dst != dest and target == dest.rsplit("_", 1)[0]
                        and {turn, direction} == {"L", "R"}
                        and {k for k, _ in cells}.isdisjoint(k for k, _ in path)
                        and separated(traces[i], traces[j])):
                    continue
                if (src == source or dst == dest or masks[request][other] == "1"
                        or masks[other][request] == "1"):
                    foes[i].add(j)
                    foes[j].add(i)
            movements[src, target] = Movement(i, detector, turn, cells, speed, frozenset(foes[i]))
        if len(movements) != 36:
            raise ValueError("Missing or ambiguous lane-to-destination mapping")
        return cls(lengths, movements, center, list(shapes.values()))
