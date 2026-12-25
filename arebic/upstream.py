"""Trace one-to-one approach continuations for the upstream RSE study."""

from collections import defaultdict
from typing import NamedTuple
import xml.etree.ElementTree as ET

import traci.constants as tc

from .controller import CHECKPOINTS


class Extension(NamedTuple):
    target: str             # last incoming lane at the controlled junction
    offset: float           # metres from this lane's end to the stop line
    length: float           # SUMO lane-position units (metres)
    route: tuple[str, ...]  # next external edges through the target, inclusive


def _predecessors(net):
    """Return complete legs, from the last via part back to the source lane.

    Check both ends of *every* hop before accepting any part of a leg.
    A short via alone can otherwise hide a fork or a signal at its entry.
    """
    before, after = defaultdict(list), defaultdict(list)
    for link in net.iter("connection"):
        src = link.get("from") + "_" + link.get("fromLane")
        dst = link.get("to") + "_" + link.get("toLane")
        first = link.get("via") or dst
        before[first].append(src)
        after[src].append(link)

    def leg(lane):
        parts = []
        current = lane
        while len(before[current]) == 1:
            src = before[current][0]
            if len(after[src]) != 1 or src in parts:
                break
            link = after[src][0]
            if link.get("tl") or link.get("state", "M") != "M":
                break
            parts.append(src)
            if not src.startswith(":"):
                if link.get("to") + "_" + link.get("toLane") == lane:
                    return parts
                break
            current = src
        return []

    return leg


class Upstream:
    """Extend observation only. A vehicle must reach its direct lane for admission."""

    def __init__(self, path, nodes):
        net = ET.parse(path)
        lengths = {lane.get("id"): float(lane.get("length")) for lane in net.iter("lane")}
        leg = _predecessors(net)
        direct = {lane: length for node in nodes.values() for lane, length in node.incoming.items()}
        self.links: dict[str, Extension] = {}
        self._origin = {}
        for target, offset in direct.items():
            lane, route = target, ()
            while offset < CHECKPOINTS[0][0]:
                parts = leg(lane)
                if not parts or parts[-1] in direct or any(p in self.links for p in parts):
                    break
                route = (lane.rsplit("_", 1)[0],) + route
                lane = parts[-1]
                for part in parts:
                    if offset >= CHECKPOINTS[0][0]:
                        break
                    self.links[part] = Extension(target, offset, lengths[part], route)
                    self._origin[part] = lane.rsplit("_", 1)[0]
                    offset += lengths[part]

    def resolve(self, data):
        """Return (approach lane, distance, desired exit) for an upstream sample.

        On a SUMO internal lane routeIndex still names the preceding external
        edge. The caller checks the desired exit against the lane's movements.
        """
        lane = data[tc.VAR_LANE_ID]
        link = self.links.get(lane)
        if link is None:
            return None
        distance = link.offset + (link.length - data[tc.VAR_LANEPOSITION])
        if distance > CHECKPOINTS[0][0]:
            return None
        route, at = data[tc.VAR_EDGES], data[tc.VAR_ROUTE_INDEX]
        exit_at = at + 1 + len(link.route)
        if (at < 0 or exit_at >= len(route) or route[at] != self._origin[lane]
                or tuple(route[at + 1:exit_at]) != link.route):
            return None
        return link.target, distance, route[exit_at]
