"""Vehicle-specific planning upstream and physical cooperative admission."""

import csv
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arebic.__main__ import _parser, _execute
from arebic.hybrid import HybridGate
from arebic.request_audit import audit, v75_detectors
from arebic.simulation import Experiment, run
from arebic.va_geometry import load_junctions
from tests.test_cooperative import create_node, vehicle


class HybridTests(unittest.TestCase):
    def setUp(self):
        self.node, a, b, c = create_node()
        self.gate = HybridGate(self.node, .5)
        self.a = vehicle("a", a, first_seen=1)
        self.b = vehicle("b", b, first_seen=2)
        self.c = vehicle("c", c, first_seen=3)

    def test_merge_followers_by_request_age_and_use_observed_acceleration(self):
        lead = replace(self.a, distance=70., upstream=True)
        follower = replace(lead, vehicle="f", distance=86., first_seen=2., connected=False)
        rival = replace(self.c, distance=65.)
        times = []
        for rate in (2., 0., -2.):
            grants, plans = self.gate.update(4., [rival, follower, replace(lead, acceleration=rate)], set())
            self.assertFalse(grants)
            self.assertEqual(list(plans), ["a", "f", "c"])
            self.assertGreaterEqual(plans["f"].arrival, plans["a"].arrival + 1.8 - 1e-6)
            self.assertIsNone(plans["f"].speed_cap)
            times.append(plans["a"].arrival)
        self.assertLess(times[0], times[1])
        self.assertLess(times[1], times[2])
        self.assertEqual(self.gate.audit["followers"], 3)
        self.assertEqual(self.gate.audit["extended"], 6)
        # An early request which has actually moved behind another car waits.
        _, plans = self.gate.update(5., [lead, replace(follower, first_seen=0.)], set())
        self.assertEqual(list(plans), ["a", "f"])

    def test_neighbour_adjustment_retention_and_real_rear_lock(self):
        self.gate.backlog = {0: 6.}
        self.assertEqual(self.gate.update(8., [self.a, self.c], set())[0], {"c"})
        self.assertEqual(self.gate.priorities["c"], [1, "window", 0.])
        self.assertEqual(self.gate.audit["ahead_window"], 1)
        self.assertEqual(self.gate.priorities["a"], [2, "queue", 6.])
        self.gate.backlog = {2: 10.}
        self.assertEqual(self.gate.update(12., [self.a, self.c], set())[0], {"c"})
        self.assertEqual(self.gate.priorities["c"][1], "retained")
        self.gate.remaining = {"c": .5}
        self.assertFalse(self.gate.update(24., [self.a], {"c"})[0])
        self.assertEqual(self.gate.update(24.5, [self.a], set())[0], {"a"})

    def test_no_green_from_extension_and_meter_holds_only_new_grants(self):
        self.assertFalse(self.gate.update(5., [replace(self.a, upstream=True)], set())[0])
        self.gate.defer = {0}
        green, plans = self.gate.update(6., [self.a, self.b], set())
        self.assertEqual(green, {"b"})
        self.assertGreater(plans["a"].delay, 0)
        self.gate.defer = {1}
        self.assertEqual(self.gate.update(7., [self.a, self.b], set())[0], {"a", "b"})

    def test_exclusive_policy(self):
        for kwargs in ({"network": "single"}, {"backend": "metal"}, {"mode": "fixed"},
                       {"improved": True}, {"orchestrate": True}, {"guard67": "off"}):
            with self.assertRaises(ValueError):
                Experiment(hybrid=True, **dict({"network": "va"}, **kwargs)).validate()
        for option in ("--compare", "--optimize"):
            with self.assertRaises(ValueError):
                _execute(_parser().parse_args(["--network", "va", "--hybrid", option]))

    def test_live_hybrid_observations_and_symmetric_parallel_turns(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            result = run(Experiment(network="district", hybrid=True, penetration=.5), folder)
            self.assertEqual(result["policy"], "hybrid")
            self.assertEqual(result["guard67"], "queue")
            self.assertGreater(result["planning_samples"]["followers"], 0)
            self.assertGreater(result["planning_samples"]["extended"], 0)
            path = folder / "network.net.xml"
            row = audit(folder, v75_detectors(path))
            self.assertGreater(row["grants"], 0)
            self.assertLessEqual(row["max_grant_m"], 38.)
            self.assertEqual((result["collisions"], result["teleports"]), (0, 0))
            original, adjusted = load_junctions(path), load_junctions(path, parallel_turns=True)
            changed = set()
            for j, node in adjusted.items():
                movements = {m.index: m for ms in node.movements.values() for m in ms}
                for k, moves in node.movements.items():
                    for old, m in zip(original[j].movements[k], moves):
                        self.assertLessEqual(m.foes, old.foes)
                        for i in old.foes - m.foes:
                            other = movements[i]
                            self.assertNotIn(m.index, other.foes)
                            self.assertEqual({m.turn, other.turn}, {"L", "R"})
                            self.assertNotEqual(node.receivers[i][0], node.receivers[m.index][0])
                            self.assertTrue(set(dict(m.cells)).isdisjoint(dict(other.cells)))
                            changed.add((j, min(m.index, i), max(m.index, i)))
            self.assertEqual(len(changed), 9)
            self.assertIn(("67", 3, 6), changed)
            with (folder / "events.csv").open() as f:
                events = list(csv.DictReader(f))
            self.assertTrue(any(r["event"] == "grant" and r["priority_basis"] == "window"
                                for r in events))
