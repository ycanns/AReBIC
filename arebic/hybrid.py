"""Upstream requests with cooperative, lane-specific release windows."""

from collections import Counter
import heapq

from .cooperative import WindowGate
from .orchestration import arrival_time


class HybridGate(WindowGate):
    """Keep the original request clock even during a downstream hold.

    Only real heads can be committed. All other requests participate in
    the rolling plan from first detection, including projected approach
    segments and followers. The next candidate on a lane is exposed only
    after its physical predecessor has a slot.
    """

    def __init__(self, node, step):
        super().__init__(node, step)
        self.priorities = {}
        self.audit = Counter()

    def _request_time(self, car):
        return car.first_seen

    def _earliest(self, car):
        return arrival_time(car.distance, car.speed, car.acceleration, car.cruise, self.step)

    def _sequence(self, lanes, keep, priority):
        # The heap only contains one vehicle per detector. A later arrival
        # cannot jump the queue by moving into a faster downstream stream.
        pending = []
        self.priorities.clear()

        def offer(detector, depth):
            car = lanes[detector][depth]
            shift = self._shift(car.movement)
            if car.vehicle in keep:
                tier, order, basis = 0, car.first_seen, "retained"
            elif car.vehicle in priority:
                tier, order = 1, priority[car.vehicle]
                basis = "window" if self.stream[car.movement.index] == self.anchor else "compatible"
            else:
                tier, order = 2, car.first_seen + shift
                basis = "queue" if shift else "request"
            heapq.heappush(pending, (tier, order, car.first_seen, detector, depth, basis, shift))

        for detector in lanes:
            offer(detector, 0)
        while pending:
            _, _, first, detector, depth, basis, shift = heapq.heappop(pending)
            queue = lanes[detector]
            car = queue[depth]
            # Compare with the other, physically available requests at
            # this decision. Count samples, never interpret them as trips.
            if any(first > entry[2] for entry in pending):
                self.audit["ahead_of_older"] += 1
                self.audit["ahead_" + basis] += 1
            self.audit["plans"] += 1
            if depth:
                self.audit["followers"] += 1
            if car.upstream:
                self.audit["extended"] += 1
            self.priorities[car.vehicle] = [len(self.priorities) + 1, basis, round(shift, 4)]
            yield queue, depth
            if depth + 1 < len(queue):
                offer(detector, depth + 1)
