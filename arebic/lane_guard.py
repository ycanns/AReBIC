"""Local lane continuity on the approaches and receiving lanes of VA 67."""

from collections import defaultdict

import traci
import traci.constants as tc

# Lane-position buffers, not the radial SSAM analysis area. Cover the
# observed last-second switches 0-36 m before a stop line plus one tick.
APPROACH_M = 45.
EXIT_M = 25.
ALERT_M = 60.96
HEADWAY_S = 1.8
RAMP_PER_S = .2


class LaneGuard:
    """Allow route-required changes. A held lane never grants entry."""

    def __init__(self, node, net, step, mode):
        self.incoming = node.incoming
        self.outgoing = node.outgoing
        self.destinations = defaultdict(set)
        for link in net.iter("connection"):
            lane = link.get("from") + "_" + link.get("fromLane")
            if lane in self.incoming or lane in self.outgoing:
                self.destinations[lane].add(link.get("to"))
        self.lanes = self.incoming.keys() | self.outgoing
        self.mode = mode
        self.step = step
        self.alerts = 0
        self.responding = {}
        self.starts = 0
        self.holds = set()

    def eligible(self, data):
        lane = data[tc.VAR_LANE_ID]
        at, route = data[tc.VAR_ROUTE_INDEX], data[tc.VAR_EDGES]
        if not 0 <= at < len(route) or lane.rsplit("_", 1)[0] != route[at]:
            return False
        if at + 1 == len(route):
            return lane in self.outgoing
        return route[at + 1] in self.destinations.get(lane, ())

    def restore_labels(self, vehicles):
        # SUMO appends @vehicle to private types created by setTau. Keep
        # the original CV assignment for reservations and the replay.
        for vid, (original, _) in self.responding.items():
            if vid in vehicles:
                vehicles[vid][tc.VAR_TYPE] = original

    def _spacing(self, local, vehicles):
        # Model compliance with a roadside following-distance warning by
        # both classes. No prescribed speed or emergency braking command.
        # Activate only behind another vehicle on the same incoming lane.
        nearest = {}
        approaches = {}
        for vid, data in local.items():
            lane = data[tc.VAR_LANE_ID]
            if lane not in self.incoming:
                continue
            distance = self.incoming[lane] - data[tc.VAR_LANEPOSITION]
            if distance <= ALERT_M:
                nearest[lane] = min(nearest.get(lane, distance), distance)
                approaches[vid] = (lane, distance)
        for vid, (lane, distance) in approaches.items():
            if vid not in self.responding:
                if distance <= nearest[lane] or not self.eligible(local[vid]):
                    continue
                tau = traci.vehicle.getTau(vid)
                if tau >= HEADWAY_S:
                    continue
                self.responding[vid] = (local[vid][tc.VAR_TYPE], tau)
                self.alerts += 1
            original, tau = self.responding[vid]
            if tau < HEADWAY_S:
                tau = min(HEADWAY_S, tau + RAMP_PER_S * self.step)
                traci.vehicle.setTau(vid, tau)
                self.responding[vid] = (original, tau)
        for vid in self.responding.keys() - approaches.keys():
            original, _ = self.responding.pop(vid)
            if vid in vehicles:
                traci.vehicle.setType(vid, original)

    def update(self, local, vehicles):
        if self.mode == "off":
            return set()
        if self.mode in ("warning", "queue"):
            self._spacing(local, vehicles)
        holds = set()
        for vid, data in local.items():
            lane, pos = data[tc.VAR_LANE_ID], data[tc.VAR_LANEPOSITION]
            if lane in self.incoming:
                inside = self.incoming[lane] - pos <= APPROACH_M
            else:
                inside = lane in self.outgoing and pos <= EXIT_M
            if inside and self.eligible(data):
                holds.add(vid)
        self.starts += len(holds - self.holds)
        self.holds = holds
        return holds
