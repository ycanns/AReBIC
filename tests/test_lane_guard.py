"""67 protection is independent of admission. Preserve route and CV identity."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch
import xml.etree.ElementTree as ET

import traci.constants as tc

from arebic.lane_guard import LaneGuard
from arebic.simulation import Experiment, run


def car(pos, lane="in_1", target="out", kind="human"):
    return {tc.VAR_LANE_ID: lane, tc.VAR_LANEPOSITION: pos, tc.VAR_TYPE: kind,
            tc.VAR_ROUTE_INDEX: 0, tc.VAR_EDGES: [lane.rsplit("_", 1)[0], target]}


class LaneSafetyTests(unittest.TestCase):
    def setUp(self):
        node = Mock(incoming={"in_1": 100., "in_0": 100.}, outgoing={"out_1", "out_0"})
        net = ET.fromstring('<net><connection from="in" fromLane="1" to="out"/>'
                            '<connection from="in" fromLane="0" to="side"/>'
                            '<connection from="out" fromLane="1" to="exit"/></net>')
        self.guard = LaneGuard(node, net, .5, "warning")
        api = patch("arebic.lane_guard.traci")
        self.api = api.start().vehicle
        self.addCleanup(api.stop)
        self.api.getTau.return_value = 1.

    def test_inclusive_buffers_and_route_required_changes(self):
        g = self.guard
        g.mode = "lanes"
        cars = {"near": car(55), "far": car(54.99), "wrong": car(99, "in_0"),
                "end": car(25, "out_1", "exit"), "after": car(25.01, "out_1", "exit"),
                "exit_change": car(6, "out_0", "exit")}
        self.assertEqual(g.update(cars, cars), {"near", "end"})
        self.assertEqual(g.update(cars, cars), {"near", "end"})
        self.assertEqual((g.starts, g.alerts), (2, 0))
        self.assertEqual(g.update({}, {}), set())
        self.api.setTau.assert_not_called()

    def test_approach_alert_only_for_follower_and_original_type_restored(self):
        g = self.guard
        cars = {"head": car(99), "tail": car(50, kind="cv"), "distant": car(38)}
        self.assertEqual(g.update(cars, cars), {"head"})
        self.assertEqual(g.alerts, 1)
        self.api.setTau.assert_called_once_with("tail", 1.1)
        for _ in range(12):
            cars["tail"][tc.VAR_TYPE] = "cv@tail"
            g.restore_labels(cars)
            self.assertEqual(cars["tail"][tc.VAR_TYPE], "cv")
            g.update(cars, cars)
        self.assertEqual(g.responding, {"tail": ("cv", 1.8)})
        self.assertEqual(self.api.setTau.call_count, 8)
        self.assertEqual(g.alerts, 1)
        g.update({}, cars)
        self.api.setType.assert_called_once_with("tail", "cv")
        self.assertFalse(g.responding)
        self.api.setSpeed.assert_not_called()

    def test_no_reduced_headway_no_call_after_departure(self):
        cars = {"a": car(97), "b": car(70)}
        self.api.getTau.return_value = 2.
        self.guard.update(cars, cars)
        self.api.setTau.assert_not_called()
        self.api.getTau.return_value = 1.
        self.guard.update(cars, cars)
        self.assertEqual(self.guard.alerts, 1)
        self.guard.update({}, {})
        self.api.setType.assert_not_called()
        self.assertFalse(self.guard.responding)

    def test_off_leaves_vehicles_unchanged(self):
        self.guard.mode = "off"
        cars = {"a": car(97), "b": car(70)}
        self.assertEqual(self.guard.update(cars, cars), set())
        self.assertEqual(self.api.mock_calls, [])
        for options in (dict(guard67="lanes"), dict(improved=True, guard67="bad")):
            with self.assertRaises(ValueError):
                Experiment(network="va", **options).validate()

    def test_zone_is_not_a_grant_and_original_mode_returns_after_exit(self):
        from arebic.va_control import RegionalController
        with patch("arebic.va_control.traci") as driver, patch(
                "arebic.va_control.load_junctions", return_value={}):
            driver.trafficlight.getIDList.return_value = ()
            driver.vehicle.getLaneChangeMode.return_value = 1620
            controller = RegionalController(None, Mock())
            cars = {"veh": car(97)}
            controller.lane_holds = {"veh"}
            for t in (1, 2):
                self.assertEqual(controller.tick(t, cars), set())
            controller.lane_holds = set()
            self.assertEqual(controller.tick(3, cars), set())
            self.assertEqual(driver.vehicle.setLaneChangeMode.call_args_list,
                             [call("veh", 512), call("veh", 1620)])
            self.assertFalse(controller.grants)

    def test_sumo_cv_flags_survive_individual_type_changes(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            result = run(Experiment(network="district", duration=350, penetration=.5,
                                    improved=True), out)
            self.assertGreater(result["headway_alerts_67"], 0)
            self.assertGreater(result["lane_holds_67"], 0)
            self.assertEqual(result["guard67"], "warning")
            types = {v.get("id"): v.get("type") == "cv"
                     for v in ET.parse(out / "demand.rou.xml").iter("vehicle")}
            with (out / "events.csv").open() as stream:
                for r in csv.DictReader(stream):
                    self.assertEqual(bool(int(r["cv"])), types[r["vehicle"]])
                    if r["event"] == "advice":
                        self.assertTrue(types[r["vehicle"]])
