"""Exercise v76 storage, 102 pressure and the 67 grant boundary without SUMO."""

from types import SimpleNamespace
import unittest
import xml.etree.ElementTree as ET

import traci.constants as tc

from arebic.exit_meter import ExitMeter
from arebic.cooperative import WindowGate
from tests.test_cooperative import create_node, vehicle


def car(lane, rear, speed=0.):
    return {tc.VAR_LANE_ID: lane, tc.VAR_LANEPOSITION: rear + 4.76, tc.VAR_SPEED: speed,
            tc.VAR_LENGTH: 4.76}


class MeterTests(unittest.TestCase):
    def setUp(self):
        net = ET.Element("net")
        for lane in ("0", "1"):
            for name, length in (("v76_", "28.89"), (":101_0_", ".49"), ("v77_", "93.90")):
                ET.SubElement(net, "lane", id=name + lane, length=length)
        receivers = {m: (f"v76_{i}", 28.89) for m, i in ((0, 0), (2, 1), (4, 0), (5, 1))}
        links = {("67", m): ("102", int(lane[-1]) + 1, 122.79)
                 for m, (lane, _) in receivers.items()}
        self.meter = ExitMeter(net, receivers, links)
        self.gates = {"67": SimpleNamespace(), "102": SimpleNamespace(drain={})}

    def check(self, observed, expected, active=None):
        self.meter.update(observed, active or {}, self.gates)
        self.assertEqual(self.gates["67"].defer, expected)

    def test_lane_specific_hysteresis_and_drain(self):
        self.check({"a": car("v76_1", 20)}, {2, 5})
        self.assertEqual(self.gates["102"].drain, {2: 6.})
        self.check({"a": car("v76_1", 23)}, {2, 5})
        self.check({"a": car("v77_1", 1)}, set())
        self.check({"a": car("v76_1", 23)}, set())
        self.check({"a": car("v76_1", 1, 8)}, set())
        self.assertEqual(self.meter.hold_steps, 2)
        self.assertEqual(self.meter.drain_steps, 4)

    def test_committed_vehicles_and_observed_followers_charged_once(self):
        active = {"p": SimpleNamespace(index=4)}
        self.check({"slow": car("v76_0", 23)}, {0, 4}, active)
        self.check({}, set())
        self.check({"p": car("v76_0", 23)}, set(), active)
        self.check({"slow": car("v76_0", 23), "f": car("v76_0", 8, 7)}, {0, 4})
        self.check({"slow": car("v77_0", 1)}, set())
        self.check({"a": car(":101_0_0", -4)}, set())

    def test_backlog_priority_is_bounded(self):
        slow = {str(i): car("v77_1", 8 * i + 5) for i in range(8)}
        self.check(slow, set())
        self.assertEqual(self.gates["102"].drain, {2: 12.})

    def test_holds_a_new_head_but_preserves_grants_and_queue_age(self):
        node, a, b, c = create_node()
        gate = WindowGate(node, .5)
        head, parallel, side = vehicle("a", a), vehicle("b", b), vehicle("c", c)
        gate.defer = {0}
        green, plans = gate.update(1., [head, parallel], set())
        self.assertEqual(green, {"b"})
        self.assertGreater(plans["a"].delay, 0)
        self.assertIsNotNone(plans["a"].speed_cap)
        self.assertEqual(gate.waiting["a"], 1.)
        gate.defer = {1}
        self.assertEqual(gate.update(2., [head, parallel], set())[0], {"a", "b"})
        gate.defer = {0}
        gate.remaining = {"a": 2.}
        self.assertFalse(gate.update(3., [side], {"a"})[0])
        self.assertEqual(gate.active["a"], a)
