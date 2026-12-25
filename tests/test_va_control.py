"""Per-junction reservation invariants and paired regional TraCI runs."""

from collections import Counter, defaultdict
import csv
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch
import xml.etree.ElementTree as ET

import traci.constants as tc

from arebic.network import Movement
from arebic.simulation import Experiment, run
from arebic.va_control import RegionalController
from arebic.va_geometry import Junction


def _vehicle(lane, pos, at=0, route=("in", "short", "out")):
    return {tc.VAR_LANE_ID: lane, tc.VAR_LANEPOSITION: pos, tc.VAR_SPEED: 5.,
            tc.VAR_ALLOWED_SPEED: 10., tc.VAR_LENGTH: 4.76, tc.VAR_TYPE: "cv",
            tc.VAR_EDGES: route, tc.VAR_ROUTE_INDEX: at}


class RegionalAdmissionTests(unittest.TestCase):
    def setUp(self):
        straight = Movement(0, 1, "T", ((1, 0.), (2, 9.)), 10., frozenset({1}))
        right = replace(straight, index=1, turn="R", foes=frozenset({0}))
        nodes = {
            "A": Junction("A", 2, {("in_0", "short"): (straight,), ("in_0", "side"): (right,)},
                          {":A_0": 0, ":A_1": 1}, {"in_0": 100.}, frozenset({"short_0", "side_0"})),
            "B": Junction("B", 1, {("short_0", "out"): (replace(straight, foes=frozenset()),)},
                          {":B_0": 0}, {"short_0": 12.}, frozenset({"out_0"})),
        }
        api = patch("arebic.va_control.traci")
        self.api = api.start()
        self.addCleanup(api.stop)
        self.api.trafficlight.getIDList.return_value = tuple(nodes)
        self.api.vehicle.getLaneChangeMode.return_value = 1621
        self.events = Mock()
        with patch("arebic.va_control.load_junctions", return_value=nodes):
            self.control = RegionalController(Path("network.net.xml"), self.events)

    def test_next_edge_and_overlapping_rear_locks(self):
        def advance(t, lane, pos, at):
            self.control.tick(t, {"cv": _vehicle(lane, pos, at)})
            return {j for j, gate in self.control.gates.items() if "cv" in gate.active}

        # The route ends at "out", while the turn at A leads to "short".
        self.assertEqual(advance(1, "in_0", 98, 0), {"A"})
        self.assertEqual(self.control.signals, {"A": "Gr", "B": "r"})
        self.assertEqual(advance(2, ":A_0", 3, 0), {"A"})
        self.assertEqual(advance(3, "short_0", 2, 1), {"A", "B"})
        self.assertEqual(self.control.signals, {"A": "rr", "B": "G"})
        self.assertEqual(advance(4, "short_0", 7, 1), {"B"})
        self.assertEqual(advance(5, ":B_0", 3, 1), {"B"})
        self.assertEqual(advance(6, "out_0", 1, 2), {"B"})
        self.assertEqual(advance(7, "out_0", 8, 2), set())
        self.assertEqual(self.control.grants, {"A": 1, "B": 1})
        self.assertEqual(self.api.vehicle.setLaneChangeMode.call_args_list,
                         [call("cv", 512), call("cv", 1621)])
        events = [args[0][0] for args in self.events.writerow.call_args_list]
        self.assertEqual([e[-1] for e in events if e[3] == 8001], ["A", "B"])

    def test_unreserved_and_wrong_movement_fail(self):
        with self.assertRaisesRegex(RuntimeError, "Unreserved VA entry"):
            self.control.tick(1, {"cv": _vehicle(":A_0", 1)})
        self.control.tick(2, {"cv": _vehicle("in_0", 99)})
        with self.assertRaisesRegex(RuntimeError, "Unreserved VA entry"):
            self.control.tick(3, {"cv": _vehicle(":A_1", 1)})

    def test_ineligible_leader_keeps_lane_red(self):
        follower = _vehicle("in_0", 89)
        for route in (("in",), ("in", "wrong")):
            with self.subTest(route=route):
                vehicles = {"follower": follower, "leader": _vehicle("in_0", 99, route=route)}
                self.assertFalse(self.control.tick(1, vehicles))
                self.assertEqual(self.control.signals["A"], "rr")
        self.assertEqual(self.control.tick(2, {"follower": follower}), {"follower"})


class RegionalRunTests(unittest.TestCase):
    def test_paired_fixed_and_arebic(self):
        for name, duration, scale, signals in (("district", 140, .5, 11), ("va", 200, .25, 51)):
            with self.subTest(network=name), TemporaryDirectory() as tmp:
                exp = Experiment(network=name, duration=duration, scale=scale, penetration=.5)
                active, baseline = Path(tmp) / "active", Path(tmp) / "fixed"
                a = run(exp, active)
                f = run(replace(exp, mode="fixed"), baseline)
                demand = (active / "demand.rou.xml").read_bytes()
                self.assertEqual(demand, (baseline / "demand.rou.xml").read_bytes())
                self.assertEqual(a["demand_sha256"], sha256(demand).hexdigest())
                self.assertEqual(f["demand_sha256"], a["demand_sha256"])
                for result in (a, f):
                    self.assertEqual((result["collisions"], result["teleports"]), (0, 0))
                    self.assertEqual(result["requested"], result["not_departed"]
                                     + result["in_network"] + result["arrived"])
                self.assertEqual((f["grants"], f["speed_commands"]), (0, 0))
                self.assertEqual(a["controlled_signals"], signals)
                self.assertEqual(len(a["grants_by_signal"]), signals)
                self.assertGreater(a["speed_commands"], 0)
                self.assertGreater(a["releases"], 0)
                vehicles = {v.attrib["id"]: v.attrib["type"]
                            for v in ET.fromstring(demand).findall("vehicle")}
                with (active / "events.csv").open(newline="") as stream:
                    self.check_events(list(csv.DictReader(stream)), vehicles, a)

    def check_events(self, events, vehicles, summary):
        grants, visited = Counter(), defaultdict(set)
        advised, entries, types = 0, 0, set()
        # Lane changes can alter detector IDs, and trips can revisit a junction.
        # Each new visit must progress through the three approach checkpoints
        # and receive a local grant before the 8000-series entry is logged.
        stages = defaultdict(list)
        for row in events:
            vid, junction = row["vehicle"], row["junction"]
            key = (vid, junction)
            self.assertIn(junction, summary["grants_by_signal"])
            self.assertEqual(row["cv"] == "1", vehicles[vid] == "cv")
            if row["event"] == "advice":
                self.assertEqual(vehicles[vid], "cv")
                self.assertGreaterEqual(float(row["cap_m_s"]), 0)
                advised += 1
            elif row["event"] == "grant":
                self.assertEqual(stages[key], [100, 6000, 7000])
                stages[key].append("grant")
                grants[junction] += 1
                types.add(vehicles[vid])
                visited[vid].add(junction)
            else:
                self.assertEqual(row["event"], "checkpoint")
                base, lane = divmod(int(row["detector"]), 100)
                self.assertTrue(1 <= lane <= 16)
                if base == 80:
                    self.assertEqual(stages.pop(key, None), [100, 6000, 7000, "grant"])
                    entries += 1
                else:
                    stages[key].append(base * 100)
        self.assertGreater(entries, 0)
        self.assertGreater(len(grants), 1)
        self.assertGreater(max(map(len, visited.values())), 1)
        self.assertEqual(types, {"cv", "human"})
        self.assertEqual(advised, summary["speed_commands"])
        self.assertEqual(sum(grants.values()), summary["grants"])
        self.assertEqual({j: grants[j] for j in summary["grants_by_signal"]},
                         summary["grants_by_signal"])

    def test_zero_demand(self):
        with TemporaryDirectory() as tmp:
            stats = run(Experiment(network="district", duration=3, scale=0), Path(tmp))
            self.assertEqual(stats["controlled_signals"], 11)
            self.assertFalse(any(stats["grants_by_signal"].values()))
            for field in ("requested", "speed_commands", "grants", "vehicle_km", "total_delay_s"):
                self.assertEqual(stats[field], 0)
