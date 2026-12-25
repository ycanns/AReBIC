"""Build the VA regional network or its northwestern district in SUMO."""

from collections import Counter, defaultdict
from heapq import heappop, heappush
from itertools import groupby
import json
import math
from pathlib import Path
import random
import subprocess
import xml.etree.ElementTree as ET

from .import_va import DATA
from .network import Network
from .scenario import _write, write_config
from .va_plans import apply_plan

LANE_WIDTH = 3.5


def _outer_branch(start, end):
    """VA 32: keep connector 14603 beside both lanes of 14604.

    SUMO spreads lanes to the right of the edge reference line. The two
    outbound edges otherwise share the same starting reference point and
    the rightmost lane cuts through both neighbours. Shift only the SUMO
    drawing of the branch, never the source graph or the routing weights.
    """
    length = math.dist(start, end)
    dx = (end[1] - start[1]) * 2 * LANE_WIDTH / length
    dy = (start[0] - end[0]) * 2 * LANE_WIDTH / length
    return [(round(x + dx, 3), round(y + dy, 3)) for x, y in (start, end)]


def _selected(graph, network):
    if network == "va":
        return set(graph["edges"])
    # The densest 1.8 km neighbourhood in the source graph. Include complete
    # inbound and outbound links at the perimeter, including boundary stubs.
    centre = (3126.67, 13231.23)
    interior = {i for i, p in enumerate(graph["nodes"]) if math.dist(centre, p) < 1800}
    return {edge for edge, (a, b, _, _) in graph["edges"].items()
            if a in interior or b in interior}


def _paths(graph, selected):
    # Route over the *directed edge graph*, respecting the original turns.
    # A single shortest-path tree suffices for all targets at a given origin.
    turn = defaultdict(set)
    for a, b, _, _ in graph["movements"]:
        turn[a].add(b)
    nodes = graph["nodes"]
    cost = {}
    for name, (a, b, _, points) in graph["edges"].items():
        line = [nodes[a], *points, nodes[b]]
        cost[name] = sum(map(math.dist, line, line[1:]))
    demand = Counter()
    missing = Counter()
    for origin, pairs in groupby(sorted(graph["demand"]), key=lambda x: x[0]):
        queue, paths = [(0, origin, ())], {}
        while queue:
            d, edge, path = heappop(queue)
            if edge in paths:
                continue
            paths[edge] = (*path, edge)
            for dest in turn[edge] - paths.keys():
                heappush(queue, (d + cost[dest], dest, paths[edge]))
        for _, target, count in pairs:
            if target not in paths:
                missing["unreachable"] += count
                continue
            if target == origin:
                missing["intrazonal"] += count
                continue
            # Keep only the longest continuous part in a district, so a
            # path that leaves and re-enters does not create a second trip.
            parts = [tuple(group) for inside, group in groupby(paths[target], selected.__contains__)
                     if inside]
            route = max(parts, key=lambda part: sum(cost[e] for e in part), default=())
            if len(route) < 2:
                missing["outside"] += count
                continue
            demand[route] += count
    return demand, missing


def _separate_lanes(net):
    """Serve one incoming lane per stage, including all its allowed exits.

    VA has adjacent lanes with both left and through connectors. Permitting
    simultaneous entries on those lanes can create a crossing *within* one
    approach that SUMO's default opposing-approach plan does not separate.
    """
    lights = defaultdict(lambda: defaultdict(list))
    for c in net.findall("connection[@tl]"):
        lane = (c.attrib["from"], int(c.attrib["fromLane"]))
        lights[c.attrib["tl"]][lane].append(int(c.attrib["linkIndex"]))
    for program in net.findall("tlLogic"):
        groups = lights[program.attrib["id"]]
        size = len(program.find("phase").attrib["state"])
        for phase in program.findall("phase"):
            program.remove(phase)
        for lane in sorted(groups, key=lambda k: min(groups[k])):
            for colour, duration in (("G", "12"), ("y", "3"), ("r", "3")):
                state = "".join(colour if i in groups[lane] else "r" for i in range(size))
                ET.SubElement(program, "phase", duration=duration, state=state)


def _network(directory, graph, selected, netconvert):
    nodes, edges, connections = map(ET.Element, ("nodes", "edges", "connections"))
    incoming, outgoing = Counter(), Counter()
    for name, (a, b, n, interior) in graph["edges"].items():
        if name not in selected:
            continue
        incoming[b] += 1
        outgoing[a] += 1
        attrs = {"from": str(a), "to": str(b)}
        if interior or name == "c14603":
            start, end = graph["nodes"][a], graph["nodes"][b]
            points = _outer_branch(start, end) if name == "c14603" else [start, *interior, end]
            attrs["shape"] = " ".join(f"{x},{y}" for x, y in points)
        ET.SubElement(edges, "edge", attrs, id=name, numLanes=str(n),
                      speed="13.888889", width=str(LANE_WIDTH))
    for i in sorted(incoming.keys() | outgoing.keys()):
        x, y = graph["nodes"][i]
        controlled = incoming[i] >= 3 and outgoing[i] >= 2
        ET.SubElement(nodes, "node", id=str(i), x=str(x), y=str(y),
                      type="traffic_light" if controlled else "priority")
    for a, b, x, y in graph["movements"]:
        if a in selected and b in selected:
            turn = ET.SubElement(connections, "connection", {"from": a, "to": b},
                                 fromLane=str(x), toLane=str(y))
            # At 82 the diverging paths share their first few metres.
            # A passenger car changing into the outer lane on the internal
            # edge can overlap a car taking the fork. Leave approach and
            # exit lane choices intact, as well as emergency access.
            if (a, b, x, y) == ("v57", "v516", 1, 1):
                turn.set("changeRight", "emergency")
            # At 335 the two v546 turns cross. Neither 5.99 m nor 5.72 m
            # holds a car plus its minGap (7.26 m). Yield before entry.
            if (a, b, x, y) in {("v546", "v411", 0, 0), ("v546", "v412", 1, 0)}:
                turn.set("contPos", "0")
    for tag, element in (("nod", nodes), ("edg", edges), ("con", connections)):
        _write(element, directory / f"network.{tag}.xml")
    log = directory / "netconvert.log"
    with log.open("w") as stream:
        job = subprocess.run(
            [netconvert, "--node-files", "network.nod.xml", "--edge-files", "network.edg.xml",
             "--connection-files", "network.con.xml", "--junctions.corner-detail", "2",
             "--junctions.internal-link-detail", "5", "--no-turnarounds",
             "--output-file", "network.net.xml"], cwd=directory, stdout=stream, stderr=stream)
    if job.returncode:
        raise RuntimeError(f"VA network conversion failed. Inspect {log}")
    net = directory / "network.net.xml"
    root = ET.parse(net)
    _separate_lanes(root)
    ET.indent(root)
    root.write(net, encoding="utf-8", xml_declaration=True)
    return root


def _demand(directory, exp, routes, net):
    turns = {(c.attrib["from"], c.attrib["to"]) for c in net.iter("connection")}
    xml = ET.Element("routes")
    for typ, color in (("human", "226,139,40"), ("cv", "0,154,179")):
        ET.SubElement(xml, "vType", id=typ, color=color, length="4.76", width="1.5",
                      maxSpeed="15.278", vClass="passenger")
    rng = random.Random(exp.seed)
    trips = []
    for i, (route, count) in enumerate(sorted(routes.items())):
        if not all(pair in turns for pair in zip(route, route[1:])):
            raise ValueError(f"SUMO dropped a required VA turn on route {route}")
        name = f"r{i}"
        ET.SubElement(xml, "route", id=name, edges=" ".join(route))
        # Sample the scaled *aggregate* demand without zeroing out small OD
        # pairs. Always use the full first hour to keep short runs prefixes.
        n = count * exp.scale
        for _ in range(int(n) + (rng.random() < n % 1)):
            ms = rng.randrange(3600000)
            if ms < exp.duration * 1000:
                trips.append((ms, name))
    equipment = random.Random(f"equipment-{exp.seed}")
    for i, (ms, name) in enumerate(sorted(trips)):
        ET.SubElement(xml, "vehicle", id=f"v{i}", route=name,
                      type="cv" if equipment.random() < exp.penetration else "human",
                      depart=f"{ms / 1000:.3f}", departLane="best", departSpeed="max")
    _write(xml, directory / "demand.rou.xml")


def build_region(directory: Path, experiment, netconvert: str):
    directory.mkdir(parents=True, exist_ok=True)
    graph = json.loads(DATA.read_text(encoding="utf8"))
    selected = _selected(graph, experiment.network)
    routes, excluded = _paths(graph, selected)
    net = _network(directory, graph, selected, netconvert)
    _demand(directory, experiment, routes, net)
    if experiment.regional_plan != "fixed":
        apply_plan(net, directory / "demand.rou.xml", experiment.regional_plan)
        net.write(directory / "network.net.xml", encoding="utf-8", xml_declaration=True)
    info = dict(edges=len(selected), signals=len(net.findall("tlLogic")),
                routes=len(routes), hourly_volume=sum(routes.values()), excluded=dict(excluded))
    (directory / "network.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf8")
    x0, y0, x1, y1 = map(float, net.find("location").attrib["convBoundary"].split(","))
    lanes = [[tuple(map(float, point.split(","))) for point in lane.attrib["shape"].split()]
             for lane in net.iter("lane")]
    network = Network({}, {}, ((x0 + x1) / 2, (y0 + y1) / 2), lanes)
    return write_config(directory, experiment.duration, experiment.seed, experiment.step), network
