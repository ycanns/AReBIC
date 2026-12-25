"""Pure, SI-unit port of the single-junction RSE / ComSys planning loop."""

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, NamedTuple, Optional

from .network import Movement

# The outer three checkpoints use distance to the stop line. Crossing into
# the first internal lane is the fourth (0 ft) checkpoint.
CHECKPOINTS = ((91.44, 100), (60.96, 6000), (30.48, 7000), (0.0, 8000))
RESPONSE_S = 0.9
COMMUNICATION_S = 0.9
CLEARANCE_S = 0.2


@dataclass(frozen=True)
class Approach:
    vehicle: str
    movement: Movement
    first_seen: float
    distance: float
    speed: float
    cruise: float
    length: float
    connected: bool
    acceleration: float = 0.
    upstream: bool = False  # can request a slot, cannot open the final approach


@dataclass(frozen=True)
class Plan:
    arrival: float
    delay: float
    speed_cap: Optional[float]


class Prediction(NamedTuple):
    latency: float
    remaining: float
    earliest: float
    within: float


def predict(now: float, car: Approach) -> Prediction:
    """Travel at observed speed during latency, clipped at the stop line."""
    latency = RESPONSE_S + COMMUNICATION_S
    if car.speed > 0:
        latency = min(latency, car.distance / car.speed)
    remaining = max(0.0, car.distance - car.speed * latency)
    earliest = now + latency + remaining / car.cruise
    return Prediction(latency, remaining, earliest, min(car.cruise, car.movement.speed_limit))


def make_plan(now: float, car: Approach, estimate: Prediction, arrival: float) -> Plan:
    delay = arrival - estimate.earliest
    cap = None
    if car.connected and delay > 1e-6 and estimate.remaining > 1e-6:
        cap = estimate.remaining / (arrival - now - estimate.latency)
    return Plan(arrival, delay, cap)


def ordered_requests(approaches: list[Approach], priority: dict[str, int]) -> list[Approach]:
    """Serve each lane's head before followers, then use the MATLAB FIFO key."""
    queues = defaultdict(list)
    for car in sorted(approaches, key=lambda a: (a.distance, a.vehicle)):
        queues[car.movement.detector].append(car)
    ranked = [(depth, car) for queue in queues.values() for depth, car in enumerate(queue)]
    ranked.sort(key=lambda pair: (pair[0], priority.get(pair[1].vehicle, 2),
                                  pair[1].first_seen, pair[1].movement.detector))
    return [car for _, car in ranked]


def schedule(now: float, approaches: list[Approach],
             priority: Optional[dict[str, int]] = None) -> dict[str, Plan]:
    """Rebuild cell windows from live observations, in seconds and metres.

    Each cell records the latest predicted rear clearance. A later request
    may use a different cell concurrently, but never overtakes an earlier
    request at a shared cell. All offsets, even repeated visits, participate.
    """
    clear_at = {}
    lane_ready = {}
    plans = {}
    for car in ordered_requests(approaches, priority or {}):
        move = car.movement
        estimate = predict(now, car)
        within = estimate.within
        arrival = max(estimate.earliest, lane_ready.get(move.detector, now))
        for cell, offset in move.cells:
            arrival = max(arrival, clear_at.get(cell, now) - offset / within)
        for cell, offset in move.cells:
            rear_exit = arrival + (offset + car.length) / within
            clear_at[cell] = max(clear_at.get(cell, now), rear_exit + CLEARANCE_S)
        lane_ready[move.detector] = arrival + car.length / within + CLEARANCE_S
        plans[car.vehicle] = make_plan(now, car, estimate, arrival)
    return plans


Scheduler = Callable[[float, list[Approach], dict[str, int]], dict[str, Plan]]


class Admission:
    """Latch permissions until the vehicle rear actually clears the junction."""

    def __init__(self, scheduler: Scheduler = schedule) -> None:
        self.schedule = scheduler
        self.active: dict[str, Movement] = {}

    def update(self, now: float, approaches: list[Approach],
               crossing: set[str]) -> tuple[set[str], dict[str, Plan]]:
        """Return IDs to signal green for the next step, plus the advisory plans.

        Crossing includes vehicles on internal lanes or straddling their end.
        Their locks persist but their entry lights need not remain green.
        """
        heads = {}
        for car in sorted(approaches, key=lambda a: (a.distance, a.vehicle)):
            heads.setdefault(car.movement.detector, car)
        # A vehicle with a changed lane or a new leader must request again.
        keep = {a.vehicle for a in heads.values() if self.active.get(a.vehicle) == a.movement}
        self.active = {k: v for k, v in self.active.items() if k in keep or k in crossing}
        blocked = set()
        for move in self.active.values():
            blocked.update(move.foes)
        # Protect the oldest blocked head, while admitting compatible traffic.
        # Letting *every* blocked head veto others causes cascading idle time.
        candidates = []
        protected = False
        for car in sorted(heads.values(), key=lambda a: (a.first_seen, a.movement.detector)):
            if car.vehicle in self.active or car.distance > CHECKPOINTS[2][0]:
                continue
            if car.movement.index not in blocked:
                candidates.append(car)
                blocked.update(car.movement.foes)
            elif not protected:
                protected = True
                blocked.update(car.movement.foes)

        # A queue waiting behind a red light must not reserve cells ahead of
        # the movements that can actually use the intersection this step.
        priority = {vid: 0 for vid in keep}
        priority.update({car.vehicle: 1 for car in candidates})
        plans = self.schedule(now, approaches, priority)
        for car in candidates:
            if plans[car.vehicle].delay <= 1e-6:
                self.active[car.vehicle] = car.movement
        return set(self.active) - crossing, plans
