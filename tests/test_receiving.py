"""Downstream space must not deadlock adjacent VA reservation gates."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import traci.constants as tc

from arebic.regional import build_region
from arebic.simulation import Experiment, binary
from arebic.va_control import RegionalController
from arebic.va_geometry import load_junctions


def vehicle(lane, pos, target=None, speed=0.):
    source = lane.rsplit("_", 1)[0]
    return {tc.VAR_LANE_ID: lane, tc.VAR_LANEPOSITION: pos, tc.VAR_SPEED: speed,
            tc.VAR_ALLOWED_SPEED: 13.89, tc.VAR_LENGTH: 4.76, tc.VAR_TYPE: "cv",
            tc.VAR_EDGES: (source, target) if target else (source,), tc.VAR_ROUTE_INDEX: 0}


class ReceivingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            build_region(directory, Experiment(network="va", duration=1), binary("netconvert"))
            nodes = load_junctions(directory / "network.net.xml")
            cls.nodes = {key: nodes[key] for key in ("228", "229")}

    def setUp(self):
        api = patch("arebic.va_control.traci")
        traci = api.start()
        self.addCleanup(api.stop)
        traci.trafficlight.getIDList.return_value = tuple(self.nodes)
        traci.vehicle.getLaneChangeMode.return_value = 1621
        with patch("arebic.va_control.load_junctions", return_value=self.nodes):
            self.ctrl = RegionalController(Path("network.net.xml"), Mock())
        self.west = vehicle("v224_1", self.nodes["228"].incoming["v224_1"] - 1, "v214")
        self.east = vehicle("v218_0", self.nodes["229"].incoming["v218_0"] - 1, "v215")

    def test_drain_opposed_short_links_before_releasing_waiting_heads(self):
        # VA seed 1 had four cars stopped in this configuration at t=863 s.
        waiting = {"v635": self.west, "v2734": self.east}
        on_links = {"v1226": vehicle("v214_0", 10.4, "v217"),
                    "v2842": vehicle("v215_0", 10.4, "v213")}
        self.assertEqual(self.ctrl.tick(863, {**waiting, **on_links}), set(on_links))
        self.assertEqual(self.ctrl.tick(869, waiting), set(waiting))
        self.assertEqual(self.ctrl.first["228", "v635"], 863)
        self.assertEqual(self.ctrl.first["229", "v2734"], 863)

    def test_deferred_head_also_holds_follower_bound_for_different_exit(self):
        cars = {"lead": self.west, "tail": vehicle("v224_1", self.west[tc.VAR_LANEPOSITION] - 8, "v213"),
                "occupant": vehicle("v214_0", 8, speed=5)}
        self.assertFalse(self.ctrl.tick(1, cars))
        self.assertEqual(self.ctrl.signals["228"], "r" * self.nodes["228"].size)
        del cars["occupant"]
        self.assertEqual(self.ctrl.tick(2, cars), {"lead"})

    def test_halted_head_can_defer_but_a_moving_green_is_not_revoked(self):
        cars = {"head": self.west}
        self.assertEqual(self.ctrl.tick(1, cars), {"head"})
        cars["occupant"] = vehicle("v214_0", 10.4)
        cars["head"][tc.VAR_SPEED] = 3.
        self.assertEqual(self.ctrl.tick(2, cars), {"head"})
        cars["head"][tc.VAR_SPEED] = 0.
        self.assertFalse(self.ctrl.tick(3, cars))
        del cars["occupant"]
        self.assertEqual(self.ctrl.tick(4, cars), {"head"})
        self.assertEqual(self.ctrl.first["228", "head"], 1)

    def test_short_exit_reserved_during_crossing_and_rear_clearance(self):
        self.assertEqual(self.ctrl.tick(1, {"first": self.west}), {"first"})
        lane = next(k for k, i in self.nodes["228"].internal.items()
                    if i == self.nodes["228"].movements["v224_1", "v214"][0].index)
        for t, car in enumerate((vehicle(lane, 3), vehicle("v214_0", 3)), 2):
            self.assertEqual(self.ctrl.tick(t, {"first": car, "second": self.west}), {"first"})
        self.assertFalse(self.ctrl.tick(4, {"first": vehicle("v214_0", 9), "second": self.west}))
        self.assertEqual(self.ctrl.tick(5, {"second": self.west}), {"second"})

    def test_available_space_is_per_exit_lane_and_measured_to_rear(self):
        head = vehicle("v215_0", 10.4, "v213")
        # A queue occupying lane 0 does not block a turn destined for lane 1.
        cars = {"head": head, "other": vehicle("v213_0", 3), "lead": vehicle("v213_1", 12)}
        self.assertFalse(self.ctrl.tick(1, cars))
        cars["lead"][tc.VAR_LANEPOSITION] = 12.1  # rear at 7.34 m, enough for 4.76 + 2.50 m
        self.assertEqual(self.ctrl.tick(2, cars), {"head"})
