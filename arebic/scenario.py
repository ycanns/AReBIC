"""Reconstruct the single-junction AReBIC experiment as portable SUMO inputs."""

from math import isfinite
from pathlib import Path
import random
import shutil
import subprocess
import xml.etree.ElementTree as ET

# Zone order from AReBIC.inp (parking lots and NODE polygons). Coordinates
# are relative to the junction centre; the link lengths exclude the junction.
ARMS = {
    "S": (0, -1, 304.144),
    "E": (1, 0, 303.907),
    "N": (0, 1, 306.516),
    "W": (-1, 0, 286.510),
}
# Trips by origin (row) and destination (column), 1.fma then 2.fma.
HOURLY_OD = (
    ((0, 700, 20, 500), (100, 0, 80, 590), (100, 570, 0, 800), (90, 780, 80, 0)),
    ((0, 1000, 1500, 2000), (1500, 0, 1000, 1900),
     (1200, 2200, 0, 1800), (1000, 2000, 1300, 0)),
)
LANES = 3
LANE_WIDTH = 3.66
CORNER_RADIUS = 6.5
CLOCKWISE = "NESW"
DEFAULT_GREENS = (18, 6, 18, 16)


def _write(element: ET.Element, filename: Path) -> None:
    ET.indent(element)
    ET.ElementTree(element).write(filename, encoding="utf-8", xml_declaration=True)


def _fixed_signals(connections: ET.Element, greens=DEFAULT_GREENS) -> ET.Element:
    """Fixed-time SUMO comparison cycle, separate from the AReBIC controller."""
    tls = ET.Element("tlLogics")
    program = ET.SubElement(tls, "tlLogic", id="J", type="static", programID="0", offset="0")
    # A 9-character block serves one approach. For each of lanes 0, 1, 2,
    # the three signals control right, straight and left respectively.
    left, right = "rrG" * 3, "Grr" * 3
    # Only the two curb-lane left turns from opposite directions conflict.
    # The S/W driver yields to the N/E driver on this particular movement.
    yield_left = "rrg" + "rrG" * 2
    straight, stop = "GGr" + "rGr" * 2, "rrr" * 3
    states = (left + right + yield_left + right, (straight + stop) * 2,
              right + left + right + yield_left, (stop + straight) * 2)
    if len(greens) != 4 or any(type(g) is not int or g < 5 for g in greens):
        raise ValueError("Supply four green times of at least 5 whole seconds")
    for green, state in zip(greens, states):
        ET.SubElement(program, "phase", duration=str(green), state=state)
        ET.SubElement(program, "phase", duration="3", state=state.lower().replace("g", "y"))
        ET.SubElement(program, "phase", duration="2", state="r" * len(state))
    for i, link in enumerate(connections):
        ET.SubElement(tls, "connection", link.attrib, tl="J", linkIndex=str(i))
    return tls


def _network(directory: Path, netconvert: str, greens) -> None:
    nodes = ET.Element("nodes")
    ET.SubElement(nodes, "node", id="J", type="traffic_light", x="0", y="0",
                  radius=str(CORNER_RADIUS))
    edges = ET.Element("edges")
    connections = ET.Element("connections")
    for arm, (dx, dy, length) in ARMS.items():
        radius = length + LANES * LANE_WIDTH + CORNER_RADIUS
        ET.SubElement(nodes, "node", id=arm, x=str(dx * radius), y=str(dy * radius))
        for direction, start, end in (("in", arm, "J"), ("out", "J", arm)):
            ET.SubElement(edges, "edge", {"from": start, "to": end},
                          id=f"{arm}_{direction}", numLanes=str(LANES),
                          width=str(LANE_WIDTH), length=str(length), speed="13.888889")
    # The twelve VISSIM connectors 10000–10011 each join all three
    # lane pairs. A given inbound lane can turn either way or go straight.
    for index, arm in enumerate(CLOCKWISE):
        for lane in range(LANES):
            for turn in (-1, 2, 1):
                dest = CLOCKWISE[(index + turn) % 4]
                ET.SubElement(connections, "connection",
                              {"from": f"{arm}_in", "to": f"{dest}_out"},
                              fromLane=str(lane), toLane=str(lane))

    _write(nodes, directory / "network.nod.xml")
    _write(edges, directory / "network.edg.xml")
    _write(connections, directory / "network.con.xml")
    _write(_fixed_signals(connections, greens), directory / "network.tll.xml")
    executable = shutil.which(netconvert)
    if not executable:
        raise FileNotFoundError(f"Cannot find a SUMO netconvert executable at {netconvert!r}")
    subprocess.run(
        [str(Path(executable).absolute()), "--node-files", "network.nod.xml",
         "--edge-files", "network.edg.xml", "--connection-files", "network.con.xml",
         "--no-turnarounds", "--junctions.internal-link-detail", "12",
         "--tllogic-files", "network.tll.xml",
         "--output-file", "network.net.xml"],
        cwd=directory, check=True, stdout=subprocess.DEVNULL,
    )
    # Discard netconvert's timestamped provenance comment for reproducible inputs.
    net = directory / "network.net.xml"
    ET.parse(net).write(net, encoding="utf-8", xml_declaration=True)


def _speed_factor(u: float) -> float:
    """Invert desired speed distribution 8, divided by the 50 km/h limit."""
    if u < 0.85:
        return 0.9 + 0.1 * u / 0.85
    return 1.0 + 0.1 * (u - 0.85) / 0.15


def _departure_lane(route: str, rng: random.Random) -> str:
    """Model assumption: prefer the turning side, allow every lane."""
    origin, dest = route.split("_")
    turn = (CLOCKWISE.index(dest) - CLOCKWISE.index(origin)) % 4
    # SUMO lane order: curb, middle, median.
    weights = {1: (1, 19, 80), 2: (1, 1, 1), 3: (80, 19, 1)}
    return rng.choices("012", weights=weights[turn])[0]


def _demand(directory: Path, duration: float, seed: int, scale: float,
            penetration: float) -> None:
    routes = ET.Element("routes")
    for type_id, color in (("cv", "0,154,179"), ("human", "226,139,40")):
        ET.SubElement(routes, "vType", id=type_id, color=color, vClass="passenger",
                      length="4.76", width="1.5", maxSpeed="15.278", speedDev="0",
                      lcSpeedGain="0", lcKeepRight="0", lcStrategic="-1", lcCooperative="-1")
    for origin in ARMS:
        for dest in ARMS:
            if origin != dest:
                ET.SubElement(routes, "route", id=f"{origin}_{dest}",
                              edges=f"{origin}_in {dest}_out")

    # Sample a full hour for each OD pair, then truncate to the requested
    # horizon. A short run is a prefix of a longer run with the same seed.
    trips = []
    rng = random.Random(seed)
    for hour, matrix in enumerate(HOURLY_OD):
        if hour * 3600 >= duration:
            break
        for origin, row in zip(ARMS, matrix):
            for dest, count in zip(ARMS, row):
                for _ in range(round(count * scale)):
                    depart_ms = hour * 3600000 + rng.randrange(3600000)
                    if depart_ms < duration * 1000:
                        trips.append((depart_ms, f"{origin}_{dest}"))

    speed = random.Random(f"speed-{seed}")
    equipment = random.Random(f"equipment-{seed}")
    lane = random.Random(f"lane-{seed}")
    for index, (depart_ms, route) in enumerate(sorted(trips)):
        ET.SubElement(routes, "vehicle", id=f"v{index}", route=route,
                      type="cv" if equipment.random() < penetration else "human",
                      depart=f"{depart_ms / 1000:.3f}", departLane=_departure_lane(route, lane),
                      departSpeed="max",
                      speedFactor=f"{_speed_factor(speed.random()):.6f}")
    _write(routes, directory / "demand.rou.xml")


def build_scenario(directory: Path, duration: float, seed: int, scale: float = 1.0,
                   netconvert: str = "netconvert", penetration: float = 1.0,
                   step_length: float = 0.5, greens=DEFAULT_GREENS) -> Path:
    """Generate a SUMO network, matched demand and a self-contained config.

    Demand ends after the second source matrix, even for longer simulations.
    Durations, departure times and step lengths are measured in seconds.
    """
    if not isfinite(duration) or duration <= 0:
        raise ValueError("duration must be positive and finite")
    if not isfinite(scale) or scale < 0:
        raise ValueError("scale must be non-negative and finite")
    if not 0 <= penetration <= 1:
        raise ValueError("penetration must be between 0 and 1")
    if not 0.001 <= step_length <= 1:
        raise ValueError("step_length must be between 0.001 and 1 second")

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    _network(directory, netconvert, greens)
    _demand(directory, duration, seed, scale, penetration)
    return write_config(directory, duration, seed, step_length)


def write_config(directory, duration, seed, step_length):
    config = ET.Element("configuration")
    inputs = ET.SubElement(config, "input")
    ET.SubElement(inputs, "net-file", value="network.net.xml")
    ET.SubElement(inputs, "route-files", value="demand.rou.xml")
    time = ET.SubElement(config, "time")
    ET.SubElement(time, "step-length", value=str(step_length))
    ET.SubElement(time, "end", value=str(duration))
    processing = ET.SubElement(config, "processing")
    ET.SubElement(processing, "time-to-teleport", value="-1")
    ET.SubElement(processing, "collision.check-junctions", value="true")
    ET.SubElement(ET.SubElement(config, "random_number"), "seed", value=str(seed))
    path = directory / "scenario.sumocfg"
    _write(config, path)
    return path
