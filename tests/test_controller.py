from dataclasses import replace
import unittest

from arebic.controller import Admission, Approach, CLEARANCE_S, schedule
from arebic.network import Movement


A = Movement(0, 1, "T", ((92, 10.0),), 10.0, frozenset({1}))
B = Movement(1, 4, "T", ((92, 10.0),), 10.0, frozenset({0, 2}))
C = Movement(2, 7, "T", ((77, 10.0),), 10.0, frozenset({1}))


def vehicle(vid, movement, distance=60.0, first=0.0):
    return Approach(vid, movement, first, distance, 10.0, 10.0, 5.0, True)


class ScheduleTests(unittest.TestCase):
    def test_fifo_by_time_then_detector(self):
        a, b, c = vehicle("a", A), vehicle("b", B), vehicle("c", C)
        slots = schedule(10, [b, c, a])
        self.assertEqual(slots["a"].arrival, 16.0)
        self.assertEqual(slots["c"].arrival, 16.0)
        self.assertAlmostEqual(slots["b"].delay, 5 / 10 + CLEARANCE_S)
        self.assertAlmostEqual(slots["b"].speed_cap, (60 - 18) / (6.7 - 1.8))
        earlier = schedule(10, [replace(a, first_seen=1), b])
        self.assertGreater(earlier["a"].delay, 0)
        self.assertEqual(earlier["b"].delay, 0)

    def test_latency_and_vehicle_length(self):
        a = replace(vehicle("a", A), length=12.0, speed=5.0)
        b = replace(vehicle("b", B), connected=False)
        slots = schedule(0, [a, b])
        self.assertAlmostEqual(slots["a"].arrival, 1.8 + (60 - 9) / 10)
        self.assertAlmostEqual(slots["b"].arrival, 6.9 + 1.2 + CLEARANCE_S)
        self.assertIsNone(slots["b"].speed_cap)

    def test_duplicate_cell_and_no_division_at_stop(self):
        repeated = replace(A, cells=((92, 1.0), (92, 18.0)))
        a = replace(vehicle("a", repeated, 0), speed=0)
        b = vehicle("b", B, 1)
        slots = schedule(0, [a, b])
        self.assertAlmostEqual(slots["b"].arrival, 1.8 + (18 + 5 - 10) / 10 + CLEARANCE_S)
        self.assertIsNone(slots["b"].speed_cap)

    def test_no_delay_for_uncontested_motion(self):
        for distance in [0.0, 10.0, 90.0]:
            plan = schedule(100, [vehicle("car", A, distance)])["car"]
            self.assertAlmostEqual(plan.arrival, 100 + distance / 10)
            self.assertIsNone(plan.speed_cap)


def advance(gate, cars, crossing):
    return gate.update(10, cars, crossing)[0]


class AdmissionTests(unittest.TestCase):
    def test_shared_cell_delay_blocks_a_physical_non_foe(self):
        a = vehicle("a", A, 10)
        other = replace(C, cells=A.cells)
        b = vehicle("b", other, 10)
        gate = Admission()
        self.assertEqual(advance(gate, [a, b], set()), {"a"})

    def test_blocked_request_does_not_reserve_before_eligible_head(self):
        gate = Admission()
        blocker = replace(A, foes=frozenset({1, 3}))
        head = replace(B, foes=frozenset({0}))
        queued = replace(B, index=3, detector=12, foes=frozenset({0}))
        ready = replace(C, cells=B.cells, foes=frozenset())
        gate.active = {"crossing": blocker}
        cars = [vehicle("oldest", head, 10), vehicle("queued", queued, 10, 1),
                vehicle("ready", ready, 10, 2)]
        green, plans = gate.update(10, cars, {"crossing"})
        self.assertEqual(green, {"ready"})
        self.assertAlmostEqual(plans["ready"].delay, 0)

    def test_wait_for_rear_then_release(self):
        gate = Admission()
        a, b, c = vehicle("a", A, 10), vehicle("b", B, 10, 1), vehicle("c", C, 10)
        self.assertEqual(advance(gate, [a, b, c], set()), {"a", "c"})
        self.assertEqual(advance(gate, [b], {"a", "c"}), set())
        self.assertEqual(advance(gate, [b], {"c"}), set())
        self.assertEqual(advance(gate, [b], set()), {"b"})
        self.assertEqual(set(gate.active), {"b"})

    def test_queue_head_and_starvation_protection(self):
        gate = Admission()
        a, b = vehicle("a", A, 5), vehicle("b", B, 10, 1)
        tail = vehicle("tail", A, 15, 2)
        self.assertFalse(advance(gate, [vehicle("far", C)], set()))
        self.assertEqual(advance(gate, [tail, a, b], set()), {"a"})
        self.assertEqual(advance(gate, [b, tail], {"a"}), set())
        self.assertEqual(advance(gate, [b, tail], set()), {"b"})
