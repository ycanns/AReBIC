"""Distributed AReBIC using the internal geometry of each VA signal.

Queues, reservations, detector numbers and clearance locks are local to a
junction. Vehicle commands are reconciled once per step for the whole map.
"""

from collections import Counter, defaultdict
from pathlib import Path

import traci
import traci.constants as tc

from .controller import Admission, Approach, CHECKPOINTS, Scheduler, schedule
from .va_geometry import load_junctions


class RegionalController:
    def __init__(self, path: Path, events, scheduler: Scheduler = schedule):
        self.nodes = load_junctions(path)
        self.events = events
        self.gates = {j: Admission(scheduler) for j in self.nodes}
        self.incoming = {lane: j for j, node in self.nodes.items() for lane in node.incoming}
        self.internal = {lane: (j, i) for j, node in self.nodes.items()
                         for lane, i in node.internal.items()}
        self.signals = {j: "r" * node.size for j, node in self.nodes.items()}
        self.counts = Counter()
        self.grants = Counter()
        self.first = {}
        self.stages = {}
        self.caps = {}
        self.lane_modes = {}
        if set(traci.trafficlight.getIDList()) != self.nodes.keys():
            raise RuntimeError("SUMO and the reservation map disagree on VA signal IDs")
        for j, state in self.signals.items():
            traci.trafficlight.setRedYellowGreenState(j, state)

    def summary(self):
        return dict(controlled_signals=len(self.nodes),
                    grants_by_signal={j: self.grants[j] for j in self.nodes})

    def _record(self, j, now, car, event, plan=None, detector=""):
        self.counts[event] += 1
        self.events.writerow([now, car.vehicle, event, detector, car.movement.turn,
                              int(car.connected), round(car.distance, 3), round(car.speed, 3),
                              round(plan.arrival, 3) if plan else "",
                              round(plan.delay, 3) if plan else "",
                              round(plan.speed_cap, 3) if event == "advice" else "", j])

    @staticmethod
    def _car(vid, data, move, first, distance):
        return Approach(vid, move, first, distance, data[tc.VAR_SPEED],
                        data[tc.VAR_ALLOWED_SPEED], data[tc.VAR_LENGTH], data[tc.VAR_TYPE] == "cv")

    def _observe(self, now, vehicles):
        approaches, crossing = defaultdict(list), defaultdict(set)
        blocked = {}
        seen = set()
        for vid, data in vehicles.items():
            lane = data[tc.VAR_LANE_ID]
            if lane in self.internal:
                j, index = self.internal[lane]
                move = self.gates[j].active.get(vid)
                if move is None or move.index != index:
                    raise RuntimeError(f"Unreserved VA entry at {j}/{index} by {vid} at {now}s")
                crossing[j].add(vid)
                continue
            if lane not in self.incoming:
                continue
            j = self.incoming[lane]
            node = self.nodes[j]
            distance = node.incoming[lane] - data[tc.VAR_LANEPOSITION]
            if distance > CHECKPOINTS[0][0]:
                continue
            # Intent must be read from the next edge, not the final destination.
            route, at = data[tc.VAR_EDGES], data[tc.VAR_ROUTE_INDEX]
            moves = node.movements.get((lane, route[at + 1])) if 0 <= at < len(route) - 1 else None
            if not moves:
                # A trip may end here or still need a strategic lane change.
                # Keep its followers from opening this lane on its behalf.
                blocked[lane] = min(distance, blocked.get(lane, float("inf")))
                continue
            if len(moves) != 1:
                raise RuntimeError(f"Ambiguous movement at {j} from {lane}")
            key = (j, vid)
            seen.add(key)
            first = self.first.setdefault(key, now)
            car = self._car(vid, data, moves[0], first, distance)
            approaches[j].append((lane, car))

        for j, gate in self.gates.items():
            for vid, move in gate.active.items():
                data = vehicles.get(vid)
                if not data:
                    continue
                # Short inter-junction roads can be both the exit of one gate
                # and the approach to the next. Hold these locks independently.
                if (data[tc.VAR_LANE_ID] in self.nodes[j].outgoing
                        and data[tc.VAR_LANEPOSITION] < data[tc.VAR_LENGTH]):
                    crossing[j].add(vid)
                if vid in crossing[j] and (j, vid) in self.first:
                    car = self._car(vid, data, move, self.first[j, vid], 0)
                    self._record(j, now, car, "checkpoint", detector=8000 + move.detector)
        for key in self.first.keys() - seen:
            del self.first[key]
            self.stages.pop(key, None)
        return {j: [car for lane, car in pairs if lane not in blocked or car.distance < blocked[lane]]
                for j, pairs in approaches.items()}, crossing

    def tick(self, now, vehicles):
        approaches, crossing = self._observe(now, vehicles)
        caps, granted = {}, set()
        for j, gate in self.gates.items():
            cars = approaches.get(j, [])
            if not cars and not gate.active:
                continue
            previous = set(gate.active)
            green, plans = gate.update(now, cars, crossing[j])
            granted.update(gate.active)
            state = ["r"] * self.nodes[j].size
            for car in cars:
                vid, move = car.vehicle, car.movement
                plan = plans[vid]
                stage = self.stages.get((j, vid), 0)
                while stage < 3 and car.distance <= CHECKPOINTS[stage][0]:
                    self._record(j, now, car, "checkpoint", plan, CHECKPOINTS[stage][1] + move.detector)
                    stage += 1
                self.stages[j, vid] = stage
                if vid in green:
                    state[move.index] = "G"
                    if vid not in previous:
                        self.grants[j] += 1
                        self._record(j, now, car, "grant", plan)
                elif plan.speed_cap is not None:
                    cap = round(plan.speed_cap, 3)
                    old = self.caps.get(vid)
                    if old is None or old[0] != j or abs(old[1] - cap) >= 0.25:
                        traci.vehicle.setSpeed(vid, cap)
                        caps[vid] = (j, cap)
                        self._record(j, now, car, "advice", plan)
                    else:
                        caps[vid] = old
            signal = "".join(state)
            if signal != self.signals[j]:
                traci.trafficlight.setRedYellowGreenState(j, signal)
                self.signals[j] = signal
        # SUMO can change lanes *inside* a multi-lane internal edge in
        # the very step the car crosses the stop line. Keep its assigned
        # lane from admission through rear clearance. Mode 512 retains
        # collision avoidance and safety-gap checks. Restore on release.
        for vid in sorted(granted - self.lane_modes.keys()):
            self.lane_modes[vid] = traci.vehicle.getLaneChangeMode(vid)
            traci.vehicle.setLaneChangeMode(vid, 512)
        for vid in self.lane_modes.keys() - granted:
            original = self.lane_modes.pop(vid)
            if vid in vehicles:
                traci.vehicle.setLaneChangeMode(vid, original)
        for vid in self.caps.keys() - caps.keys():
            if vid in vehicles:
                traci.vehicle.setSpeed(vid, -1)
                self.counts["released"] += 1
        self.caps = caps
        return granted
