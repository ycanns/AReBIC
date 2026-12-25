"""Build independent AReBIC movement maps for the VA signalized junctions."""

from collections import defaultdict
from dataclasses import dataclass, field
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from .network import Movement


# VA passenger cars are 1.5 m wide. Allow a further 0.5 m for bends.
MIN_SEPARATION_M = 2.0


@dataclass(frozen=True)
class Junction:
    id: str
    size: int
    movements: dict[tuple[str, str], tuple[Movement, ...]]  # (approach lane, next edge)
    internal: dict[str, int]  # every internal lane part -> signal link index
    incoming: dict[str, float]  # controlled approach lane -> length (m)
    outgoing: frozenset[str]
    receivers: dict[int, tuple[str, float]] = field(default_factory=dict)  # index -> lane, length


def _trace(lanes, parts):
    """Measure the polyline in SUMO lane-position units, including split links."""
    trace = []
    offset = 0.
    for part in parts:
        lane = lanes[part]
        points = [tuple(map(float, p.split(",")[:2])) for p in lane["shape"].split()]
        distances = [0.]
        for a, b in zip(points, points[1:]):
            distances.append(distances[-1] + math.dist(a, b))
        length = float(lane["length"])
        if distances[-1] <= 0 or length <= 0:
            raise ValueError(f"Missing geometry on {part}")
        for (x, y), distance in zip(points, distances):
            trace.append((x, y, offset + length * distance / distances[-1]))
        offset += length
    return trace


def _grid(traces):
    """Square enclosing the internal lane shapes, divided into 14 x 14 cells."""
    x, y, _ = zip(*(p for trace in traces for p in trace))
    side = max(max(x) - min(x), max(y) - min(y))
    return (min(x) + max(x) - side) / 2, (min(y) + max(y) - side) / 2, side / 14


def _cells(trace, grid):
    """Record exact grid entries and the final exit instead of fixed-distance samples."""
    x0, y0, step = grid
    path = []
    for (x, y, d), (u, v, end) in zip(trace, trace[1:]):
        if end <= d:
            continue
        # A segment can cross several cell boundaries between shape vertices.
        cuts = {0., 1.}
        for start, delta, origin in ((x, u - x, x0), (y, v - y, y0)):
            if delta:
                for k in range(1, 14):
                    t = (origin + k * step - start) / delta
                    if 0 < t < 1:
                        cuts.add(t)
        times = sorted(cuts)
        for lo, hi in zip(times, times[1:]):
            mid = (lo + hi) / 2
            col = min(13, max(0, int((x + mid * (u - x) - x0) / step)))
            row = min(13, max(0, int((y + mid * (v - y) - y0) / step)))
            cell = 1 + 14 * row + col
            if not path or path[-1][0] != cell:
                path.append((cell, d + lo * (end - d)))
    path.append((path[-1][0], trace[-1][2]))
    return tuple(path)


def _side(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _near(a, b, p):
    """Is a point within the lateral buffer of a finite segment?"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    px, py = p[0] - a[0], p[1] - a[1]
    norm = dx * dx + dy * dy
    t = min(1., max(0., (px * dx + py * dy) / norm)) if norm else 0.
    return math.hypot(px - t * dx, py - t * dy) < MIN_SEPARATION_M


def _overlap(first, second):
    # At oblique junctions SUMO request masks can omit actual crossings.
    # Nonintersecting segments are closest at an endpoint of at least one.
    for a, b in zip(first, first[1:]):
        for c, d in zip(second, second[1:]):
            if (_side(a, b, c) * _side(a, b, d) < 0
                    and _side(c, d, a) * _side(c, d, b) < 0):
                return True
            if _near(a, b, c) or _near(a, b, d) or _near(c, d, a) or _near(c, d, b):
                return True
    return False


def _junction(node, size, connections, lanes, via, parallel_turns=False):
    jid = node.attrib["id"]
    # SUMO's request index comes from the LAST internal part's position in
    # intLanes. Traffic-light link indices are an independent enumeration.
    requests = {lane: i for i, lane in enumerate(node.attrib["intLanes"].split())}
    masks = {int(r.attrib["index"]): r.attrib["foes"][::-1] for r in node.findall("request")}
    indices = set(range(size))
    if (len(requests) != size or set(masks) != indices
            or any(len(mask) != size for mask in masks.values())):
        raise ValueError(f"Invalid request table at {jid}")
    internal, traces, links = {}, {}, {}
    for c in connections:
        i = int(c["linkIndex"])
        if i in links:
            raise ValueError(f"Shared signal index {i} at {jid}")
        src = c["from"] + "_" + c["fromLane"]
        dst = c["to"] + "_" + c["toLane"]
        parts = []
        part = c["via"]
        while part:
            if part in internal or part not in via:
                raise ValueError(f"Ambiguous or incomplete internal lane {part} at {jid}")
            internal[part] = i
            parts.append(part)
            part = via[part]
        traces[i] = _trace(lanes, parts)
        speed = min(float(lanes[lane]["speed"]) for lane in parts)
        turn = {"l": "L", "s": "T", "r": "R", "t": "U"}[c["dir"].lower()]
        links[i] = src, dst, requests[parts[-1]], speed, turn
    if set(links) != indices or {link[2] for link in links.values()} != indices:
        raise ValueError(f"Incomplete link mapping at {jid}")
    grid = _grid(traces.values())
    cells = {i: _cells(trace, grid) for i, trace in traces.items()}
    detectors, movements, foes = {}, defaultdict(list), defaultdict(set)
    for i in range(size):
        src, dst, request, speed, turn = links[i]
        # Allow parallel lanes to the same exit if SUMO permits. Reserve
        # divergent exits from a common approach separately (e.g. VA 46).
        edge = src.rsplit("_", 1)[0]
        target = dst.rsplit("_", 1)[0]
        for j in range(i + 1, size):
            source, dest, other, _, other_turn = links[j]
            divergent = edge == source.rsplit("_", 1)[0] and target != dest.rsplit("_", 1)[0]
            physical = src == source or dst == dest or divergent or _overlap(traces[i], traces[j])
            conflict = masks[request][other] == "1" or masks[other][request] == "1"
            if (parallel_turns and conflict and not physical and {turn, other_turn} == {"L", "R"}
                    and edge != source.rsplit("_", 1)[0] and target == dest.rsplit("_", 1)[0]
                    and set(dict(cells[i])).isdisjoint(dict(cells[j]))):
                # Only lift the SUMO mask when even the buffered swept bodies
                # stay on opposite sides of a separating line through the turn.
                from .turns import separated
                conflict = not separated(traces[i], traces[j])
            if physical or conflict:
                foes[i].add(j)
                foes[j].add(i)
        detector = detectors.setdefault(src, len(detectors) + 1)
        movements[src, target].append(Movement(i, detector, turn, cells[i],
                                               speed, frozenset(foes[i])))
    receivers = {i: (dst, float(lanes[dst]["length"])) for i, (src, dst, request, speed, turn)
                 in links.items()}
    return Junction(jid, size, {key: tuple(group) for key, group in movements.items()}, internal,
                    {src: float(lanes[src]["length"]) for src in detectors},
                    frozenset(link[1] for link in links.values()), receivers)


def load_junctions(path: Path, *, parallel_turns=False) -> dict[str, Junction]:
    """Read every independently signalized VA node. Leave priority nodes untouched."""
    root = ET.parse(path)
    lanes = {lane.attrib["id"]: lane.attrib for lane in root.iter("lane")}
    nodes = {node.attrib["id"]: node for node in root.iter("junction")}
    by_signal, via = defaultdict(list), {}
    for c in root.iter("connection"):
        if "tl" in c.attrib:
            by_signal[c.attrib["tl"]].append(c.attrib)
        if c.attrib["from"].startswith(":"):
            via[c.attrib["from"] + "_" + c.attrib["fromLane"]] = c.get("via")
    result = {}
    for program in root.iter("tlLogic"):
        jid = program.attrib["id"]
        size = len(program.find("phase").attrib["state"])
        result[jid] = _junction(nodes[jid], size, by_signal[jid], lanes, via, parallel_turns)
    if not result or set(result) != set(by_signal):
        raise ValueError("Expected a complete set of independent VA traffic lights")
    return result
