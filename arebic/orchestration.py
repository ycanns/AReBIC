"""Request-time AReBIC reference policy. Separate from the published comparisons."""

from collections import defaultdict, deque
import math

from .controller import CHECKPOINTS, CLEARANCE_S, Plan
from .cooperative import advisory, HEADWAY_S


def arrival_time(distance, speed, acceleration, cruise, step):
    """Seconds to the line. Extrapolate the measured rate for one sample only.

    Stop at zero or saturate at cruise, including partial steps. After the
    sample assume a free acceleration of 2 m/s². Re-estimate on every tick.
    """
    if distance <= 0:
        return 0.
    speed = max(0., min(speed, cruise))
    # Limit extrapolation to the time to reach zero or the speed ceiling.
    ramp = step
    if acceleration > 0:
        ramp = min(step, (cruise - speed) / acceleration)
    elif acceleration < 0:
        ramp = min(step, -speed / acceleration)
    end = min(cruise, max(0., speed + acceleration * ramp))
    covered = (speed + end) * ramp / 2
    if distance <= covered:
        return 2 * distance / (speed + math.sqrt(max(0., speed**2 + 2 * acceleration * distance)))
    left = distance - covered
    if left <= end * (step - ramp):
        return ramp + left / end
    left -= end * (step - ramp)
    grow = min((cruise - end) / 2, (math.sqrt(end**2 + 4 * left) - end) / 2)
    return step + grow + max(0., left - (end + grow) * grow) / cruise


def ordered(cars, retained):
    """Merge physical lane queues by request time, including followers.

    Only the next unplanned car in each lane may compete. A follower can
    precede a later request from another lane, never its own leader.
    """
    lanes = defaultdict(deque)
    for car in sorted(cars, key=lambda c: (c.distance, c.vehicle)):
        lanes[car.movement.detector].append(car)
    leaders = {}
    while lanes:
        car = min((q[0] for q in lanes.values()), key=lambda c: (
            c.vehicle not in retained, c.first_seen, c.movement.detector, c.vehicle))
        lane = car.movement.detector
        yield car, leaders.get(lane)
        leaders[lane] = lanes[lane].popleft()
        if not lanes[lane]:
            del lanes[lane]


class RequestGate:
    """Order all valid requests at observation, commit only near the line."""

    def __init__(self, step):
        self.step = step
        self.active = {}

    def update(self, now, cars, crossing):
        heads = {}
        for car in sorted(cars, key=lambda c: (c.distance, c.vehicle)):
            heads.setdefault(car.movement.detector, car)
        retained = {c.vehicle for c in heads.values() if not c.upstream
                    and self.active.get(c.vehicle) == c.movement}
        self.active = {v: m for v, m in self.active.items() if v in crossing or v in retained}
        occupied, plans = {}, {}
        locked = {i for m in self.active.values() for i in m.foes}
        for car, leader in ordered(cars, retained):
            vid, move = car.vehicle, car.movement
            eta = now + arrival_time(car.distance, car.speed, car.acceleration, car.cruise, self.step)
            slot = max(eta, plans[leader.vehicle].arrival + HEADWAY_S) if leader else eta
            within = min(move.speed_limit, car.cruise)
            for cell, offset in move.cells:
                slot = max(slot, occupied.get(cell, now) - offset / within)
            for index, (cell, offset) in enumerate(move.cells):
                end = move.cells[index + 1][1] if index + 1 < len(move.cells) else offset
                leave = slot + (end + car.length) / within + CLEARANCE_S
                occupied[cell] = max(occupied.get(cell, now), leave)
            # No green from a projected upstream lane. Actual clearance and
            # downstream availability take precedence over all predictions.
            if (not leader and not car.upstream and car.distance <= CHECKPOINTS[2][0]
                    and move.index not in locked and slot <= eta + 1e-6):
                self.active[vid] = move
                locked.update(move.foes)
            cap = None if vid in self.active else advisory(car, slot - now, self.step, leader)
            plans[vid] = Plan(slot, slot - eta, cap)
        return self.active.keys() - crossing, plans


def trace_plans(trace, junction, cars, plans):
    """Compact per-frame audit trail. Rank is planning order, not a grant."""
    by_id = {c.vehicle: c for c in cars}
    for rank, (vid, plan) in enumerate(plans.items(), 1):
        car = by_id[vid]
        trace[vid] = (junction, round(car.distance, 2), car.first_seen, rank,
                      round(plan.arrival, 2), car.movement.turn)
