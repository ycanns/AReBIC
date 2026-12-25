"""Reservation order, approach speed limits and neighbour queue feedback."""

import csv
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import traci.constants as tc

from arebic.controller import Approach
from arebic.cooperative import CooperativeController, WindowGate, advisory, neighbours
from arebic.network import Movement
from arebic.simulation import Experiment, run
from arebic.va_geometry import Junction, load_junctions


def vehicle(vid, move, distance=15., **changes):
    return replace(Approach(vid, move, 0., distance, 10., 13., 4.76, True), **changes)


def create_node():
    a = Movement(0, 1, "T", ((1, 0.), (2, 5.), (2, 15.)), 12., frozenset({2}))
    b = replace(a, index=1, detector=2, cells=((3, 0.), (4, 5.), (4, 15.)))
    c = replace(a, index=2, detector=3, foes=frozenset({0, 1}))
    node = Junction("A", 3, {("in_0", "out"): (a,), ("in_1", "out"): (b,),
                              ("side_0", "out"): (c,)}, {},
                    {"in_0": 100., "in_1": 100., "side_0": 100.}, frozenset({"out_0"}))
    return node, a, b, c


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.node, a, b, c = create_node()
        self.a, self.b, self.c = vehicle("a", a), vehicle("b", b), vehicle("c", c)
        self.gate = WindowGate(self.node, .5)

    def test_platoon_then_rival_and_observed_rear_clearance(self):
        follower = replace(self.a, vehicle="f", distance=25.)
        permitted, plans = self.gate.update(1., [self.c, follower, self.b, self.a], set())
        self.assertEqual(permitted, {"a", "b"})
        self.assertGreater(plans["c"].delay, 0)
        self.assertGreaterEqual(plans["f"].arrival, plans["a"].arrival + 1.8 - 1e-6)
        self.gate.remaining = {"a": 1.}
        permitted, _ = self.gate.update(3., [self.c, follower], {"a"})
        self.assertEqual(permitted, {"f"})
        # A scheduled window does not override an observed active conflict.
        self.gate.remaining = {"f": .5}
        next_car = replace(self.a, vehicle="next")
        permitted, _ = self.gate.update(12., [self.c, next_car], {"f"})
        self.assertFalse(permitted)
        permitted, _ = self.gate.update(13., [self.c, next_car], set())
        self.assertEqual(permitted, {"c"})

    def test_cell_time_separation_for_otherwise_compatible_paths(self):
        # The geometric grid can put adjacent swept paths in a shared cell.
        same = replace(self.b, movement=replace(self.b.movement, cells=self.a.movement.cells))
        granted, plans = self.gate.update(0., [self.a, same], set())
        self.assertEqual(granted, {"a"})
        self.assertGreater(plans["b"].delay, 0.)
        granted, _ = WindowGate(self.node, .5).update(
            0., [replace(self.a, distance=2.), replace(same, distance=37.)], set())
        self.assertEqual(granted, {"a", "b"})

    def test_waiting_follower_does_not_delay_parallel_head(self):
        follower = replace(self.a, vehicle="f", distance=24.,
                           movement=replace(self.a.movement, cells=self.b.movement.cells))
        granted, plans = self.gate.update(0., [self.a, follower, self.b], set())
        self.assertEqual(granted, {"a", "b"})
        self.assertEqual(plans["b"].delay, 0.)
        self.assertGreater(plans["f"].arrival, plans["b"].arrival)

    def test_downstream_backlog_changes_order_without_revoking_existing_grant(self):
        self.gate.backlog = {0: 5.}
        granted, _ = self.gate.update(1., [self.a, self.c], set())
        self.assertEqual(granted, {"c"})
        self.gate.backlog = {2: 10.}
        self.assertEqual(self.gate.update(8., [self.a, self.c], set())[0], {"c"})

    def test_cv_advice_smooth_and_leader_sensitive(self):
        self.assertIsNone(advisory(replace(self.a, connected=False), 20., .5, None))
        self.assertIsNone(advisory(replace(self.a, speed=.2), 5., .5, None))
        self.assertAlmostEqual(advisory(self.a, 20., .5, None), 9.1)
        self.assertLessEqual(advisory(self.a, 1.3, .5, None), 10.6)
        leader = replace(self.a, vehicle="lead", speed=0., distance=7.)
        self.assertLess(advisory(self.a, 1.3, .5, leader), advisory(self.a, 1.3, .5, None))

    def test_blocked_vehicle_still_contributes_to_congestion_message(self):
        control = CooperativeController.__new__(CooperativeController)
        control.guard = Mock(lanes=set())
        control.meter = None
        control.monitored = {"in_0": ("B", 1, 25.)}
        control.links = {("A", 0): ("B", 1, 25.)}
        control.gates = {"A": self.gate, "B": WindowGate(self.node, .5)}
        control.communications = 0
        vehicles = {"lead": {tc.VAR_SPEED: 0., tc.VAR_LANE_ID: "in_0", tc.VAR_LANEPOSITION: 23.}}
        with patch("arebic.va_control.RegionalController._observe",
                   return_value=({}, {"A": set(), "B": set()})):
            control._observe(6., vehicles)
            self.assertGreater(control.gates["A"].backlog[0], 0.)
            self.assertGreater(control.gates["B"].drain[1], 0.)
            control._observe(6.5, {})
            self.assertFalse(control.gates["A"].backlog)
            self.assertFalse(control.gates["B"].drain)


class ImprovedIntegrationTests(unittest.TestCase):
    def test_improved_mode_validation(self):
        for kw in (dict(network="single"), dict(network="va", mode="fixed"),
                   dict(network="district", backend="metal")):
            with self.assertRaises(ValueError):
                Experiment(improved=True, **kw).validate()

    def test_sumo_paired_xml_and_signal_policy(self):
        with TemporaryDirectory() as tmp:
            before, after = Path(tmp) / "base", Path(tmp) / "improved"
            experiment = Experiment(network="district", duration=165, penetration=.5)
            base = run(experiment, before)
            improved = run(replace(experiment, improved=True), after, replay=True)
            for f in ("network.net.xml", "demand.rou.xml", "scenario.sumocfg"):
                self.assertEqual((before / f).read_bytes(), (after / f).read_bytes())
            self.assertEqual((base["policy"], improved["policy"]), ("arebic", "improved"))
            self.assertGreater(improved["grants"], 0)
            self.assertGreater(improved["reservation_windows"], 0)
            path = after / "network.net.xml"
            links = neighbours(path, load_junctions(path))
            self.assertEqual(links["67", 0][:2], ("102", 1))
            self.assertAlmostEqual(links["67", 0][2], 28.89 + 93.90)
            with (after / "events.csv").open() as f:
                events = list(csv.DictReader(f))
            self.assertTrue(any(r["event"] == "advice" for r in events))
            for row in events:
                if row["event"] == "advice":
                    self.assertEqual(row["cv"], "1")
                if row["event"] == "grant":
                    self.assertEqual(float(row["delay_s"]), 0.)
