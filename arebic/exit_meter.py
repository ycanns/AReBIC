"""Lane-specific backpressure from signal 102 to the v76 exit of signal 67."""

from collections import Counter

import traci.constants as tc


# Both VA classes use a 4.76 m car and 2.50 m minimum gap. In a queue,
# leave room for the new car plus two more at the tail. Reopen with
# an extra space to avoid switching on every small forward movement.
SPACE_M = 4.76 + 2.50
CLOSE_M = 3 * SPACE_M
REOPEN_M = 4 * SPACE_M
SLOW_M_S = 4.


class ExitMeter:
    """Track the nearest slow rear bumper and account for pending inflow."""

    def __init__(self, net, receivers, links):
        lengths = {l.get("id"): float(l.get("length")) for l in net.iter("lane")}
        self.watch = {}
        self.dest = {}
        self.detectors = {}
        for i in (0, 1):
            start, via, end = f"v76_{i}", f":101_0_{i}", f"v77_{i}"
            self.watch[start] = i, 0.
            self.watch[via] = i, lengths[start]
            self.watch[end] = i, lengths[start] + lengths[via]
            for m, (lane, _) in receivers.items():
                if lane == start:
                    node, detector, _ = links["67", m]
                    if node != "102" or self.detectors.setdefault(i, detector) != detector:
                        raise ValueError("Inconsistent v76 downstream detector")
                    self.dest[m] = i
        if Counter(self.dest.values()) != {0: 2, 1: 2}:
            raise ValueError("Expected two feeders per v76 lane")
        self.closed = set()
        self.hold_steps = self.drain_steps = 0

    def update(self, observed, active, gates):
        # One longitudinal coordinate from the start of each v76 lane,
        # including the unsignalized continuation between v76 and v77.
        lanes = [[], []]
        for data in observed.values():
            i, start = self.watch[data[tc.VAR_LANE_ID]]
            rear = start + data[tc.VAR_LANEPOSITION] - data[tc.VAR_LENGTH]
            lanes[i].append((rear, data[tc.VAR_SPEED]))
        # A vehicle straddling the exit and the internal lane has a rear
        # lock but is already measured on v76. Charge it only once.
        committed = Counter(self.dest[m.index] for vid, m in active.items()
                            if m.index in self.dest and vid not in observed)
        for i, stream in enumerate(lanes):
            slow = [rear for rear, speed in stream if speed < SLOW_M_S]
            if not slow:
                self.closed.discard(i)
                continue
            tail = min(slow)
            following = sum(rear < tail for rear, _ in stream)
            space = tail - SPACE_M * (following + committed[i])
            if space < (REOPEN_M if i in self.closed else CLOSE_M):
                self.closed.add(i)
                self.hold_steps += 1
            else:
                self.closed.discard(i)
            if space < 7 * SPACE_M or len(slow) >= 6:
                # Advance the matching queue's rank by at most 12 seconds.
                # The downstream gate still checks exit space and conflicts.
                detector = self.detectors[i]
                drain = gates["102"].drain
                drain[detector] = max(drain.get(detector, 0.), min(12., 2. * len(slow) + 4.))
                self.drain_steps += 1
        gates["67"].defer = {m for m, i in self.dest.items() if i in self.closed}
