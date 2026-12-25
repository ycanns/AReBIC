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


# Both VA vehicle types use SUMO's 2.50 m minimum gap. A link under
# 16 m has little room for two 4.76 m cars, gaps and the stop-line offset.
MIN_GAP_M = 2.5
SHORT_EXIT_M = 16.0
HALTED_M_S = 0.1


class RegionalController:
    def __init__(self, path: Path, events, scheduler: Scheduler = schedule, *, request_step=None, hybrid=False):
        self.hybrid = hybrid
        self.nodes = load_junctions(path, parallel_turns=hybrid)
        self.events = events
        self.gates = {j: Admission(scheduler) for j in self.nodes}
        self.trace = self.upstream = None
        if request_step is not None:
            from .orchestration import RequestGate
            from .upstream import Upstream
            self.gates = {j: RequestGate(request_step) for j in self.nodes}
            self.upstream = Upstream(path, self.nodes)
            self.trace = {}
        self.incoming = {lane: j for j, node in self.nodes.items() for lane in node.incoming}
        self.internal = {lane: (j, i) for j, node in self.nodes.items()
                         for lane, i in node.internal.items()}
        self.receivers = {(j, i): lane for j, node in self.nodes.items()
                          for i, (lane, _) in node.receivers.items()}
        self.exits = set(self.receivers.values())
        self.short = {lane for node in self.nodes.values() for lane, length in
                      node.receivers.values() if length < SHORT_EXIT_M}
        self.signals = {j: "r" * node.size for j, node in self.nodes.items()}
        self.counts = Counter()
        self.grants = Counter()
        self.first = {}
        self.stages = {}
        self.caps = {}
        self.lane_modes = {}
        self.lane_holds = set()  # local lane restrictions are never grants
        if set(traci.trafficlight.getIDList()) != self.nodes.keys():
            raise RuntimeError("SUMO and the reservation map disagree on VA signal IDs")
        for j, state in self.signals.items():
            traci.trafficlight.setRedYellowGreenState(j, state)

    def summary(self):
        return dict(controlled_signals=len(self.nodes),
                    grants_by_signal={j: self.grants[j] for j in self.nodes})

    def _record(self, j, now, car, event, plan=None, detector=""):
        self.counts[event] += 1
        priority = []
        if self.hybrid:
            priority = self.gates[j].priorities[car.vehicle] if plan else ["", "", ""]
        self.events.writerow([now, car.vehicle, event, detector, car.movement.turn,
                              int(car.connected), round(car.distance, 3), round(car.speed, 3),
                              round(plan.arrival, 3) if plan else "",
                              round(plan.delay, 3) if plan else "",
                              round(plan.speed_cap, 3) if event == "advice" else "", j] +
                             ([round(car.acceleration, 4), car.first_seen] if self.trace is not None else []) +
                             priority)

    @staticmethod
    def _car(vid, data, move, first, distance, upstream=False):
        return Approach(vid, move, first, distance, data[tc.VAR_SPEED],
                        data[tc.VAR_ALLOWED_SPEED], data[tc.VAR_LENGTH], data[tc.VAR_TYPE] == "cv",
                        data.get(tc.VAR_ACCELERATION, 0.), upstream)

    def _observe(self, now, vehicles):
        approaches, crossing = defaultdict(list), defaultdict(set)
        blocked = {}
        # Available space before the nearest downstream rear bumper. A
        # moving vehicle on a long exit need not block a new reservation.
        free = {}
        seen = set()
        for vid, data in vehicles.items():
            lane = data[tc.VAR_LANE_ID]
            if lane in self.exits and (lane in self.short or data[tc.VAR_SPEED] < HALTED_M_S):
                rear = data[tc.VAR_LANEPOSITION] - data[tc.VAR_LENGTH]
                free[lane] = min(free.get(lane, rear), rear)
            if lane in self.internal:
                j, index = self.internal[lane]
                move = self.gates[j].active.get(vid)
                if move is None or move.index != index:
                    raise RuntimeError(f"Unreserved VA entry at {j}/{index} by {vid} at {now}s")
                crossing[j].add(vid)
                # An in-flight vehicle has already claimed the short exit
                # even when its front bumper has not reached that lane.
                dst = self.receivers.get((j, index))
                if dst in self.short:
                    free[dst] = 0.
                continue
            extra = lane not in self.incoming
            if extra:
                resolved = self.upstream.resolve(data) if self.upstream else None
                if not resolved:
                    continue
                lane, distance, exit_edge = resolved
            else:
                distance = self.nodes[self.incoming[lane]].incoming[lane] - data[tc.VAR_LANEPOSITION]
                if distance > CHECKPOINTS[0][0]:
                    continue
                route, at = data[tc.VAR_EDGES], data[tc.VAR_ROUTE_INDEX]
                exit_edge = route[at + 1] if 0 <= at < len(route) - 1 else None
            j = self.incoming[lane]
            node = self.nodes[j]
            # Intent must be read from the next edge, not the final destination.
            moves = node.movements.get((lane, exit_edge))
            if self.upstream and exit_edge is not None:
                # A request can be observed before a required lane change.
                seen.add((j, vid))
                requested = self.first.setdefault((j, vid), now)
                # Pending is distinct from an assigned slot. The planner
                # overwrites this sample only when the request is eligible.
                self.trace[vid] = (j, round(distance, 2), requested, 0, None,
                                   moves[0].turn if moves else "?")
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
            car = self._car(vid, data, moves[0], first, distance, extra)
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
        # Two adjacent gates can otherwise each grant a car that needs
        # the other's full exit and indefinitely deny its occupants green.
        # Defer that lane's head AND followers, retaining their FIFO times.
        # Never revoke green from a moving vehicle. A halted head still
        # upstream may re-queue. Internal and rear locks remain in crossing.
        for j, pairs in approaches.items():
            for lane, car in pairs:
                dest = self.receivers.get((j, car.movement.index))
                if (dest in free and free[dest] < car.length + MIN_GAP_M
                        and not (car.vehicle in self.gates[j].active and car.speed >= HALTED_M_S)):
                    blocked[lane] = min(car.distance, blocked.get(lane, car.distance))
        return {j: [car for lane, car in pairs if lane not in blocked or car.distance < blocked[lane]]
                for j, pairs in approaches.items()}, crossing

    def tick(self, now, vehicles):
        if self.trace is not None:
            self.trace.clear()
        approaches, crossing = self._observe(now, vehicles)
        caps, granted = {}, set()
        for j, gate in self.gates.items():
            cars = approaches.get(j, [])
            if not cars and not gate.active:
                continue
            previous = set(gate.active)
            green, plans = gate.update(now, cars, crossing[j])
            if self.trace is not None:
                from .orchestration import trace_plans
                trace_plans(self.trace, j, cars, plans)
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
        held = granted | self.lane_holds
        for vid in sorted(held - self.lane_modes.keys()):
            self.lane_modes[vid] = traci.vehicle.getLaneChangeMode(vid)
            traci.vehicle.setLaneChangeMode(vid, 512)
        for vid in self.lane_modes.keys() - held:
            original = self.lane_modes.pop(vid)
            if vid in vehicles:
                traci.vehicle.setLaneChangeMode(vid, original)
        for vid in self.caps.keys() - caps.keys():
            if vid in vehicles:
                traci.vehicle.setSpeed(vid, -1)
                self.counts["released"] += 1
        self.caps = caps
        return granted
