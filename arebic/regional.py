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


def _clearance_299(net):
    """Keep the rear of a through vehicle in its lane until clear of 15201.

    Move only the boundary between the two SUMO lane segments. Their
    combined centreline and travel distance as well as the junction's
    physical conflict polygon stay unchanged.
    """
    clearance = 4.76 + 2.50  # VA passenger car length plus SUMO minGap
    for index in ("0", "1"):
        via = net.find(f"edge[@id=':299_0']/lane[@index='{index}']")
        exit_lane = net.find(f"edge[@id='v342']/lane[@index='{index}']")
        if via is None or exit_lane is None:
            raise ValueError("Missing VA 15202 through lane")
        shape = exit_lane.get("shape").split()
        if len(shape) != 2 or via.get("shape").split()[-1] != shape[0]:
            raise ValueError("Unexpected VA 15202 exit geometry")
        start, end = [tuple(map(float, point.split(","))) for point in shape]
        fraction = clearance / math.dist(start, end)
        cut = ",".join(f"{x + fraction * (y - x):.6f}" for x, y in zip(start, end))
        via.set("shape", via.get("shape") + " " + cut)
        exit_lane.set("shape", cut + " " + shape[1])
        via.set("length", f"{float(via.get('length')) + clearance:.2f}")
        exit_lane.set("length", f"{float(exit_lane.get('length')) - clearance:.2f}")


def _crossing_302(net):
    """Model 15212 and both 15215 lanes as a single crossing.

    The original INP has no explicit rule for this pair. Retain SUMO's
    existing through priority. In a queue, its separate point conflicts
    let vehicles creep into the neighbouring swept path. Reserve the
    common interior of the two movements, leaving only one car and its
    gap at either end. SUMO 1.29 consumes these overrides in the net
    file but netconvert drops them from plain connection files.
    """
    minor = net.find("connection[@from='v344'][@to='v347']")
    through = net.findall("connection[@from='v349'][@to='v348']")
    if (minor is None or minor.get("state") != "m" or len(through) != 2
            or any(c.get("state") != "M" for c in through)):
        raise ValueError("Unexpected VA 302 priority or lane mapping")
    offset = 4.76 + 2.50
    for other in through:
        for link, foe in ((minor, other), (other, minor)):
            lane = net.find(f"edge/lane[@id='{link.get('via')}']")
            end = float(lane.get("length")) - offset
            attrs = {k: foe.get(k) for k in ("from", "to", "fromLane", "toLane")}
            ET.SubElement(link, "conflict", attrs, startPos=f"{offset:.2f}", endPos=f"{end:.2f}")


def _network(directory, graph, selected, netconvert):
    nodes, edges, connections = map(ET.Element, ("nodes", "edges", "connections"))
    incoming, outgoing = Counter(), Counter()
    crossing = graph["conflict_areas"]["15201/15202"]
    # STATE 1 is interpreted here as 15201 yielding to 15202. Do not
    # silently apply that interpretation if the source rule changes.
    if crossing["state"] != 1 or crossing["stopline"] != 0:
        raise ValueError("Unexpected priority or stop line for VA 15201/15202")
    for name, (a, b, n, interior) in graph["edges"].items():
        if name not in selected:
            continue
        # INP conflict area 15201 × 15202 was split between nodes only
        # 0.51 m apart. Unify the SUMO endpoints without altering route
        # costs, OD selection, junction IDs elsewhere, or adding turns.
        if name == "v511" and b == 300:
            b = 299
        if name == "v341" and a == 300:
            a = 299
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
            # VA 302. Retain the five original lane pairs. Do not allow a
            # stopped vehicle on 15215 to move sideways across 15212.
            if a in {"v344", "v349"}:
                turn.set("visibility", "100")
                turn.set("keepClear", "true")
                if a == "v349" and b == "v348":
                    turn.set("changeLeft" if x == 0 else "changeRight", "emergency")
                if a == "v344":
                    # 15214 has only 2.48 m of waiting space. Both
                    # movements on this single approach yield before entry.
                    turn.set("contPos", "0")
            if (a, b) in {("v340", "v342"), ("v511", "v341")}:
                visibility = crossing["visibility_m"][0 if a == "v511" else 1]
                turn.set("visibility", f"{visibility:g}")
                turn.set("keepClear", "true" if crossing["avoid_blocking"] else "false")
                if a == "v340":
                    turn.set("changeLeft" if x == 0 else "changeRight", "emergency")
                if a == "v511":
                    # Reduced-speed area 4984 on 15201, nominal 25 km/h.
                    # Yield before the whole crossing. The default internal
                    # waiting pocket is only 1.69 m long.
                    turn.set("speed", str(crossing["speed_area_4984"]["kmh"] / 3.6))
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
    _clearance_299(root)
    _crossing_302(root)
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
