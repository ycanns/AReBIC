"""Rolling cell reservations for the improved regional AReBIC policy.

A slot is advisory. Re-check the real approach head, receiving space and
all physical conflict locks every step before displaying a green.
"""

from collections import Counter, defaultdict
import math
import xml.etree.ElementTree as ET

import traci.constants as tc

from .controller import Plan, CLEARANCE_S, CHECKPOINTS
from .va_control import RegionalController
from .lane_guard import LaneGuard
from .exit_meter import ExitMeter

LOOKAHEAD_M = 38.0
HORIZON_M = 300.
STARTUP_S = 1.5
HEADWAY_S = 1.8
MAX_WINDOW_S = 16.


def neighbours(path, nodes):
    """Follow lane connections across short, unsignalized continuation links."""
    net = ET.parse(path)
    length = {l.get("id"): float(l.get("length")) for l in net.iter("lane")}
    following = defaultdict(set)
    for c in net.iter("connection"):
        if c.get("from").startswith(":") or c.get("tl"):
            continue
        lane = c.get("from") + "_" + c.get("fromLane")
        following[lane].add(c.get("to") + "_" + c.get("toLane"))
    targets = {src: (j, moves[0].detector) for j, n in nodes.items()
               for (src, _), moves in n.movements.items()}
    links = {}
    for j, n in nodes.items():
        for i, (lane, total) in n.receivers.items():
            visited = {lane}
            while total <= HORIZON_M:
                if lane in targets:
                    dest, detector = targets[lane]
                    if dest != j:
                        links[j, i] = dest, detector, total
                    break
                if len(following[lane]) != 1:
                    break
                lane, = following[lane]
                if lane in visited:
                    break
                visited.add(lane)
                total += length[lane]
    return links


def advisory(car, seconds, step, leader):
    """Track a reserved time with bounded speed changes and a moving leader."""
    if not car.connected or car.distance < 2.:
        return None
    target = min(car.cruise, car.distance / max(step, seconds))
    if leader:
        gap = max(0., car.distance - leader.distance - leader.length - 2.5)
        # Comfortable following speed at the observed gap, including braking
        # distance if the preceding car slows. SUMO retains final authority.
        decel = 2.
        reaction = 1.4 * decel
        follow = math.sqrt(reaction**2 + leader.speed**2 + 2 * decel * gap) - reaction
        target = min(target, follow)
    # Let SUMO handle the final crawl, starting from rest and mandatory stops.
    if target >= car.cruise - .25 or car.speed < 1.5:
        return None
    return min(car.cruise, max(1.5, car.speed - 1.8 * step, min(car.speed + 1.2 * step, target)))


class WindowGate:
    def __init__(self, node, step):
        self.active = {}
        self.step = step
        self.anchor = None
        self.until = 0.
        self.waiting = {}
        self.backlog = {}
        self.drain = {}
        self.remaining = {}
        self.windows = 0
        self.defer = set()
        # Parallel lanes with the same origin and destination form a platoon.
        self.stream = {m.index: (src.rsplit("_", 1)[0], dest)
                       for (src, dest), moves in node.movements.items() for m in moves}

    def _request_time(self, car):
        return self.waiting[car.vehicle]

    def _shift(self, movement):
        return self.backlog.get(movement.index, 0.) - self.drain.get(movement.detector, 0.)

    def update(self, now, cars, crossing):
        lanes = defaultdict(list)
        for car in sorted(cars, key=lambda c: (c.distance, c.vehicle)):
            lanes[car.movement.detector].append(car)
        heads = [lane[0] for lane in lanes.values()]
        keep = {c.vehicle for c in heads if not c.upstream and self.active.get(c.vehicle) == c.movement}
        self.active = {v: m for v, m in self.active.items() if v in crossing or v in keep}
        ready = [c for c in heads if not c.upstream and c.distance <= LOOKAHEAD_M and c.vehicle not in keep]
        self.waiting = {c.vehicle: self.waiting.get(c.vehicle, now) for c in ready}

        # Age upstream queues even when downstream storage is unavailable.
        ready = [c for c in ready if c.movement.index not in self.defer]

        def rank(c):
            m = c.movement
            # Bounded bias. A queued neighbour gets an earlier discharge
            # window, while competing flows retain their elapsed waiting age.
            return (self._request_time(c) + self._shift(m), c.first_seen, m.detector)

        ready.sort(key=rank)
        blocked = set()
        for m in self.active.values():
            blocked.update(m.foes)
        streams = {self.stream[c.movement.index] for c in ready}
        if self.anchor not in streams and not any(self.stream[m.index] == self.anchor
                                                   for m in self.active.values()):
            self.anchor = None
        if ready and (self.anchor is None or now >= self.until):
            # Let the oldest conflicting queue drain the current platoon.
            others = [c for c in ready if self.stream[c.movement.index] != self.anchor]
            first = (others or ready)[0]
            self.anchor = self.stream[first.movement.index]
            depth = max(len(lanes[c.movement.detector]) for c in ready
                        if self.stream[c.movement.index] == self.anchor)
            self.until = now + min(MAX_WINDOW_S, 3. + 2. * depth)
            self.windows += 1

        ready.sort(key=lambda c: self.stream[c.movement.index] != self.anchor)
        chosen = []
        for car in ready:
            m = car.movement
            if m.index not in blocked:
                chosen.append(car)
                blocked.update(m.foes)
            elif self.stream[m.index] == self.anchor:
                # Do not let a blocked rival interrupt an active platoon
                # before the window expires. Its own turn retains priority.
                blocked.update(m.foes)
        priority = {c.vehicle: rank for rank, c in enumerate(chosen)}
        plans = self._slots(now, lanes, keep, priority, crossing)
        for c in chosen:
            if plans[c.vehicle].delay <= 1e-6:
                self.active[c.vehicle] = c.movement
        return self.active.keys() - crossing, plans

    def _sequence(self, lanes, keep, priority):
        # Existing grants first. Schedule every eligible lane head before
        # any follower, then one vehicle per queue at each subsequent depth.
        groups = sorted(lanes.values(), key=lambda q: (
            q[0].vehicle not in keep, priority.get(q[0].vehicle, len(priority)),
            self.stream[q[0].movement.index] != self.anchor,
            q[0].first_seen, q[0].movement.detector))
        for depth in range(max(map(len, groups), default=0)):
            for queue in groups:
                if depth >= len(queue):
                    continue
                yield queue, depth

    def _earliest(self, car):
        # Earliest arrival with finite acceleration up to cruise speed.
        v = min(car.speed, car.cruise)
        ramp = min((car.cruise - v) / 2., (math.sqrt(v*v + 4.*car.distance) - v) / 2.)
        return ramp + max(0., car.distance - ramp * (v + ramp)) / car.cruise

    def _slots(self, now, lanes, keep, priority, crossing):
        # Relative seconds to the latest occupied cell and movement clearance.
        occupied, release = {}, {}
        for vid in crossing:
            m = self.active[vid]
            clear = self.remaining[vid]
            for foe in m.foes:
                release[foe] = max(release.get(foe, 0.), clear)
        plans = {}
        for queue, depth in self._sequence(lanes, keep, priority):
            car = queue[depth]
            m = car.movement
            leader = queue[depth - 1] if depth else None
            lane_ready = plans[leader.vehicle].arrival - now + HEADWAY_S if leader else 0.
            within = min(car.cruise, m.speed_limit)
            earliest = self._earliest(car)
            slot = max(earliest, lane_ready, release.get(m.index, 0.))
            if car.vehicle not in keep and car.vehicle not in priority:
                slot = max(slot, self.backlog.get(m.index, 0.))
                if m.index in self.defer:
                    slot = max(slot, earliest + HEADWAY_S)
            for cell, offset in m.cells:
                slot = max(slot, occupied.get(cell, 0.) - offset / within)
            # Reserve until the rear leaves each cell, including travel
            # across the cell and the safety buffer. Re-plan at the next tick.
            previous = m.cells[0][0]
            for cell, offset in m.cells:
                occupied[previous] = slot + (offset + car.length) / within + CLEARANCE_S
                previous = cell
            if not leader:
                end = slot + (m.cells[-1][1] + car.length) / within
                if car.speed < 1.:
                    end += STARTUP_S
                if self.stream[m.index] == self.anchor and len(queue) > 1:
                    end = max(end, min(self.until - now, slot + HEADWAY_S * len(queue)))
                for foe in m.foes:
                    release[foe] = max(release.get(foe, 0.), end)
            permit = car.vehicle in keep or (car.vehicle in priority and slot - earliest <= 1e-6)
            cap = None if permit else advisory(car, slot, self.step, leader)
            plans[car.vehicle] = Plan(now + slot, slot - earliest, cap)
        return plans


class CooperativeController(RegionalController):
    """Share downstream queue estimates before any gate is updated."""

    def __init__(self, path, events, step, guard67="queue", *, hybrid=False):
        super().__init__(path, events, request_step=step if hybrid else None, hybrid=hybrid)
        gate = WindowGate
        if hybrid:
            from .hybrid import HybridGate
            gate = HybridGate
        self.gates = {j: gate(node, step) for j, node in self.nodes.items()}
        self.links = neighbours(path, self.nodes)
        self.communications = 0
        self.monitored = {src: (j, movements[0].detector, n.incoming[src])
                          for j, n in self.nodes.items()
                          for (src, _), movements in n.movements.items()}
        # A turn may be split into several SUMO internal lanes. Positions
        # restart at zero on each part, so measure to the end of the chain.
        net = ET.parse(path)
        self.guard = LaneGuard(self.nodes["67"], net, step, guard67)
        self.meter = (ExitMeter(net, self.nodes["67"].receivers, self.links)
                      if guard67 == "queue" else None)
        lanes = {l.get("id"): float(l.get("length")) for l in net.iter("lane")}
        self.to_end = {}
        for node in self.nodes.values():
            lengths = Counter()
            for lane, i in reversed(list(node.internal.items())):
                lengths[i] += lanes[lane]
                self.to_end[lane] = lengths[i]

    def _observe(self, now, vehicles):
        self.guard.restore_labels(vehicles)
        approaches, crossing = super()._observe(now, vehicles)
        # A queue remains visible to its neighbours even when a full
        # exit has removed the entire lane from the current candidate set.
        queues = Counter()
        local, observed = {}, {}
        watch = self.meter.watch if self.meter else ()
        for vid, data in vehicles.items():
            if data[tc.VAR_LANE_ID] in watch:
                observed[vid] = data
            if data[tc.VAR_LANE_ID] in self.guard.lanes:
                local[vid] = data
            if data[tc.VAR_SPEED] < 4.:
                lane = self.monitored.get(data[tc.VAR_LANE_ID])
                if lane and lane[2] - data[tc.VAR_LANEPOSITION] <= CHECKPOINTS[0][0]:
                    queues[lane[0], lane[1]] += 1
        self.lane_holds = self.guard.update(local, vehicles)
        for j, gate in self.gates.items():
            gate.backlog.clear()
            gate.drain.clear()
            gate.remaining.clear()
            for vid in crossing[j]:
                data = vehicles[vid]
                end = self.to_end.get(data[tc.VAR_LANE_ID], 0.)
                distance = end + data[tc.VAR_LENGTH] - data[tc.VAR_LANEPOSITION]
                gate.remaining[vid] = max(gate.step, distance / max(2., data[tc.VAR_SPEED]))
        for (j, i), (down, detector, length) in self.links.items():
            count = queues[down, detector]
            if not count:
                continue
            # Expected queue discharge minus travel time to the downstream
            # junction. Increase downstream priority as storage fills.
            delay = count * HEADWAY_S + STARTUP_S - length / 13.89
            if delay > 0.:
                self.gates[j].backlog[i] = min(delay, 10.)
                drain = self.gates[down].drain
                drain[detector] = max(drain.get(detector, 0.), min(6., 8. * count * 7.26 / length))
                self.communications += 1
        if self.meter:
            self.meter.update(observed, self.gates["67"].active, self.gates)
        return approaches, crossing

    def summary(self):
        activity = (dict(v76_hold_steps=self.meter.hold_steps, v76_drain_steps=self.meter.drain_steps)
                    if self.meter else {})
        if self.hybrid:
            totals = Counter()
            for gate in self.gates.values():
                totals.update(gate.audit)
            activity["planning_samples"] = dict(totals)
        return dict(super().summary(), **activity, coordinated_links=len(self.links),
                    queue_messages=self.communications, lane_holds_67=self.guard.starts,
                    guard67=self.guard.mode, headway_alerts_67=self.guard.alerts,
                    reservation_windows=sum(g.windows for g in self.gates.values()))
