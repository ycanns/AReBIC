"""Convert the legacy VA INP and first-hour FMA into a portable SUMO graph.

Retain numeric geometry, directed lane connections, the 15201/15202
crossing and OD demand. No external signal programs or binaries are read.
"""

import argparse
import json
import math
from pathlib import Path
import re
from statistics import mean

DATA = Path(__file__).with_name("va.json")


def _crossing_15201(text, joins):
    """Read the original conflict definition that endpoint snapping misses."""
    pair = [(c, a, x, b, y) for c, a, x, _, b, y, _ in joins if c in (15201, 15202)]
    if sorted(pair) != [(15201, 511, [1], 341, [1]), (15202, 340, [1, 2], 342, [1, 2])]:
        raise ValueError("Unexpected VA lanes on connectors 15201/15202")
    rule = re.search(
        r"^CONFLICT_AREA\s+LINK +15201 +15202\s+VISIBILITY +([\d.]+) +([\d.]+) +STATE +(\d+)"
        r" +STOPLINE +([\d.]+)\s+CHECK_ROUTES +([\d.]+) +AVOID_BLOCKING +([\d.]+)"
        r"\s+GAP_FRONT +([\d.]+)\s+GAP_BACK +([\d.]+)\s+S_DISTANCE +([\d.]+)", text, re.M)
    zone = re.search(
        r"^REDUCED_SPEED_AREA +4984\s+NAME [^\n]+\s+POSITION LINK 15201 LANE 1 AT ([\d.]+)"
        r" +LENGTH +([\d.]+)\s+VEHICLE_CLASS 1 +DESIRED_SPEED 1\b", text, re.M)
    speed = re.search(r'^DESIRED_SPEED +1 +NAME "[^"]+" +[\d.]+ +0.000 +([\d.]+) +0.850\b',
                      text, re.M)
    if not (rule and zone and speed):
        raise ValueError("Missing VA conflict 15201/15202 or reduced speed area 4984")
    vis1, vis2, state, stop, check, clear, front, back, distance = map(float, rule.groups())
    return {"15201/15202": dict(
        visibility_m=[vis1, vis2], state=int(state), stopline=stop, check_routes=check,
        avoid_blocking=clear, gap_front_s=front, gap_back_s=back, s_distance=distance,
        speed_area_4984=dict(at_m=float(zone[1]), length_m=float(zone[2]), kmh=float(speed[1])))}


def _read(source):
    text = (source / "va_area.inp").read_text(encoding="latin1")
    links = {}
    for key, length, n, body in re.findall(
            r"^LINK +(\d+).*?^  LENGTH +([\d.]+) LANES +(\d+)(.*?^  TO +[\d.]+ +[\d.]+)",
            text, re.M | re.S):
        points = [tuple(map(float, pair)) for pair in re.findall(
            r"(?:FROM|OVER|TO) +([\d.]+) +([\d.]+)", body)]
        links[int(key)] = (float(length), int(n), points)
    joins = [(int(c), int(a), list(map(int, x.split())), float(p),
              int(b), list(map(int, y.split())), float(q))
             for c, a, x, p, b, y, q in re.findall(
                 r"^CONNECTOR +(\d+).*?^  FROM LINK +(\d+) LANES ([\d ]+)AT ([.\d]+)"
                 r".*?^  TO LINK +(\d+) LANES ([\d ]+)AT ([.\d]+)", text, re.M | re.S)]
    zones = {int(z): (int(link), float(position)) for z, link, position in re.findall(
        r"^  ZONES +(\d+) +FRACTION .*?^  POSITION LINK +(\d+) AT ([\d.]+)", text, re.M | re.S)}
    lines = [line for line in (source / "1.fma").read_text().splitlines()
             if line.strip() and not line.startswith("*")]
    rows = [line.split() for line in lines[:4]]
    # The 4-column fields can touch (a zero immediately before 1115).
    # The v3 file has one extra row of all zeros after the 57 origins.
    if any(len(line) != 230 for line in lines[4:]):
        raise ValueError("Unexpected field width in 1.fma")
    matrix = [[int(line[j:j + 4]) for j in range(2, 230, 4)] for line in lines[4:]]
    if len(matrix) == 58 and not any(matrix[-1]):
        matrix.pop()
    if (len(links) != 612 or len(joins) != 974 or set(zones) != set(range(1, 58))
            or rows[:3] != [["0.00", "1.00"], ["1"], ["57"]]
            or list(map(int, rows[3])) != sorted(zones)
            or len(matrix) != 57 or any(len(row) != 57 or min(row) < 0 for row in matrix)):
        raise ValueError("Expected VA v3 with 612 links, 974 connectors and 57 first-hour zones")
    return links, joins, zones, matrix, _crossing_15201(text, joins)


def _positions(length, points):
    cumulative = [0.]
    for a, b in zip(points, points[1:]):
        cumulative.append(cumulative[-1] + math.dist(a, b))
    return [(s * length / cumulative[-1], xy) for s, xy in zip(cumulative, points)]


def _point(line, distance):
    for (lo, a), (hi, b) in zip(line, line[1:]):
        if lo < hi and distance <= hi:
            return tuple(x + (y - x) * (distance - lo) / (hi - lo) for x, y in zip(a, b))
    return line[-1][1]


def convert(source: Path) -> dict:
    links, joins, parking, matrix, conflicts = _read(source)
    lines = {i: _positions(length, points) for i, (length, _, points) in links.items()}
    cuts = {i: [0., length] for i, (length, _, _) in links.items()}

    def snap(i, pos, end):
        # Close turn pockets are part of the same SUMO junction. A side
        # entrance midway along a road needs two separately routable edges.
        length = links[i][0]
        if abs(pos - length * end) <= min(50, length * .45) or length < 20:
            return (i, length * end)
        pos = min(length - 10, max(pos, 10))
        near = min(cuts[i], key=lambda d: abs(d - pos))
        if abs(near - pos) < 10:
            return (i, near)
        cuts[i].append(pos)
        return i, pos

    turns = []
    for c, a, x, p, b, y, q in joins:
        if len(x) != len(y):
            raise ValueError(f"Unpaired lanes at connector {c}")
        turns.append((c, snap(a, p, 1), snap(b, q, 0), x, y))
    groups = {(i, d): {(i, d)} for i in cuts for d in cuts[i]}
    points = {key: _point(lines[key[0]], key[1]) for key in groups}
    # Merge the closest endpoints first. Never collapse a section of road
    # onto itself. Long crossings are represented by explicit connector edges.
    for _, u, v, _, _ in sorted(turns, key=lambda t: math.dist(points[t[1]], points[t[2]])):
        if groups[u] is groups[v] or math.dist(points[u], points[v]) > 120:
            continue
        if {i for i, _ in groups[u]} & {i for i, _ in groups[v]}:
            continue
        combined = groups[u] | groups[v]
        for key in combined:
            groups[key] = combined
    keys = sorted({min(g) for g in groups.values()})
    ids = {k: i for i, node in enumerate(keys) for k in groups[node]}
    origin = tuple(min(axis) for axis in zip(*points.values()))

    def local(point):
        return [round(x - offset, 2) for x, offset in zip(point, origin)]

    nodes = [local(tuple(map(mean, zip(*(points[k] for k in sorted(groups[node]))))))
             for node in keys]
    edges, movements = {}, set()
    incoming, outgoing = {}, {}

    def connect(a, b, src, dst):
        for x, y in zip(src, dst):
            if not (1 <= x <= edges[a][2] and 1 <= y <= edges[b][2]):
                raise ValueError(f"Invalid lane mapping at {a} to {b}")
            movements.add((a, b, x - 1, y - 1))

    for i, marks in cuts.items():
        marks.sort()
        n = links[i][1]
        for j, (lo, hi) in enumerate(zip(marks, marks[1:])):
            name = f"v{i}" + (f".{j}" if len(marks) > 2 else "")
            inside = [local(xy) for d, xy in lines[i] if lo + 5 < d < hi - 5]
            edges[name] = [ids[i, lo], ids[i, hi], n, inside]
            outgoing[i, lo] = incoming[i, hi] = name
            if j:
                connect(incoming[i, lo], name, range(1, n + 1), range(1, n + 1))
    for c, u, v, x, y in turns:
        a, b = incoming[u], outgoing[v]
        if ids[u] == ids[v]:
            connect(a, b, x, y)
        else:
            name = f"c{c}"
            edges[name] = [ids[u], ids[v], len(x), []]
            lanes = range(1, len(x) + 1)
            connect(a, name, x, lanes)
            connect(name, b, lanes, y)
    zones = []
    for z in sorted(parking):
        i, pos = parking[z]
        zones.append(outgoing[i, max(d for d in cuts[i][:-1] if d <= pos)])
    demand = [[zones[i], zones[j], count] for i, row in enumerate(matrix)
              for j, count in enumerate(row) if count]
    return dict(nodes=nodes, edges=edges, movements=sorted(movements), demand=demand,
                conflict_areas=conflicts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="VA v3 directory with va_area.inp and 1.fma")
    parser.add_argument("--output", type=Path, default=DATA)
    args = parser.parse_args()
    graph = convert(args.source)
    # One record per line to keep changes to maps and OD tables reviewable.
    with args.output.open("w", encoding="utf8") as stream:
        stream.write("{\n")
        for i, (name, rows) in enumerate(graph.items()):
            if i:
                stream.write(",\n")
            stream.write(f'  "{name}": ')
            if isinstance(rows, dict):
                stream.write("{\n" + ",\n".join(
                    f'    "{k}": {json.dumps(v)}' for k, v in rows.items()) + "\n  }")
            else:
                stream.write("[\n" + ",\n".join(
                    "    " + json.dumps(v) for v in rows) + "\n  ]")
        stream.write("\n}\n")
    print({key: len(rows) for key, rows in graph.items()})


if __name__ == "__main__":
    main()
