"""Fixed signal timing and paired VA optimization tests."""

import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from arebic.regional import _separate_lanes
from arebic.simulation import Experiment
from arebic.va_plans import EXTRA_PLANS, PLANS, apply_plan, search


class LaneTimingTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "demand.rou.xml"
        self.path.write_text(
            '<routes><route id="ab" edges="z a b"/><route id="ac" edges="a c"/>'
            '<vehicle route="ab"/><vehicle route="ac"/><vehicle route="ab"/></routes>')
        # The a->b turn has two eligible inbound lanes. Two connectors on
        # lane 0 must still count as a single share of that turn's volume.
        self.net = ET.ElementTree(ET.fromstring(
            '<net><tlLogic id="J"><phase state="rrrrr"/></tlLogic>'
            '<connection tl="J" from="a" fromLane="0" to="b" linkIndex="0"/>'
            '<connection tl="J" from="a" fromLane="0" to="b" linkIndex="4"/>'
            '<connection tl="J" from="a" fromLane="0" to="c" linkIndex="2"/>'
            '<connection tl="J" from="a" fromLane="1" to="b" linkIndex="1"/>'
            '<connection tl="J" from="d" fromLane="0" to="c" linkIndex="3"/></net>'))
        _separate_lanes(self.net)

    def test_lane_shares_clearances_and_cycle_budgets(self):
        phases = self.net.findall("tlLogic/phase")
        before = ET.tostring(self.net.getroot())
        original = [p.get("state") for p in phases]
        apply_plan(self.net, self.path, "fixed")
        self.assertEqual(before, ET.tostring(self.net.getroot()))
        with self.assertRaises(ValueError):
            apply_plan(self.net, self.path, "unknown")
        for plan in PLANS[1:] + EXTRA_PLANS:
            with self.subTest(plan=plan):
                apply_plan(self.net, self.path, plan)
                self.assertEqual([p.get("state") for p in phases], original)
                self.assertTrue(all(p.get("duration") == "3" for i, p in enumerate(phases)
                                    if i % 3))
                greens = [int(p.get("duration")) for p in phases[::3]]
                target = int(plan.split("-")[1])
                self.assertEqual(sum(greens), 3 * target)
                self.assertGreaterEqual(min(greens), 5)
                if plan == "demand-8":
                    self.assertEqual(greens, [11, 8, 5])
                if plan.startswith("uniform"):
                    self.assertEqual(greens, [target] * 3)

    def test_no_requests_falls_back_to_uniform_durations(self):
        self.path.write_text("<routes/>")
        apply_plan(self.net, self.path, "demand-16")
        self.assertEqual([p.get("duration") for p in self.net.findall("tlLogic/phase")[::3]],
                         ["16"] * 3)


class SearchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.experiment = Experiment(mode="fixed", network="district", duration=60,
                                     penetration=.5, safety=True, ssam=True)

    def test_invalid_inputs_and_existing_files(self):
        for exp, workers in ((Experiment(), 1), (self.experiment, 0)):
            with self.assertRaises(ValueError):
                search(exp, self.directory, workers=workers)
        existing = self.directory / "optimization.json"
        existing.write_text("previous")
        with self.assertRaisesRegex(ValueError, "--output"):
            search(self.experiment, self.directory)
        self.assertEqual(existing.read_text(), "previous")

    def fake_run(self, exp, path):
        self.assertFalse(exp.safety or exp.ssam)
        self.assertEqual((exp.mode, exp.backend), ("fixed", "cpu"))
        path.mkdir()
        index = PLANS.index(exp.regional_plan)
        (path / "network.net.xml").write_text(f'<net id="{index}"/>')
        (path / "demand.rou.xml").write_text('<routes><vehicle id="x" depart="0"/></routes>')
        arrival = [10, 20, 21, 40, 39, 30][index]
        (path / "tripinfo.xml").write_text(
            f'<tripinfos><tripinfo id="x" arrival="{arrival}"/></tripinfos>')
        return dict(total_delay_s=[2, 3, 1, 4, 4, 5][index], arrived=1,
                    collisions=int(index == 0), teleports=int(index == 2))

    def test_selection_uses_delay_first_and_excludes_unsafe_plans(self):
        with patch("arebic.simulation.run", side_effect=self.fake_run):
            report = search(self.experiment, self.directory)
        self.assertEqual(report["best_plan"], PLANS[1])
        self.assertEqual([r["candidate"] for r in report["results"]], [2, 5, 4, 6, 3, 1])
        self.assertEqual([r["rank"] for r in report["results"]], [1, 2, 3, 4, None, None])

    def test_changed_demand_is_not_comparable(self):
        def mismatch(exp, path):
            row = self.fake_run(exp, path)
            if exp.regional_plan == "fixed":
                (path / "demand.rou.xml").write_text('<routes><vehicle id="x" depart="1"/></routes>')
            return row

        with patch("arebic.simulation.run", side_effect=mismatch):
            with self.assertRaisesRegex(RuntimeError, "Demand changed"):
                search(self.experiment, self.directory)
        self.assertFalse((self.directory / "optimization.json").exists())

    def test_extension_only_after_all_original_timings_fail(self):
        def screen(exp, path):
            path.mkdir()
            (path / "demand.rou.xml").write_text("<routes/>")
            plan = exp.regional_plan
            safe = plan in ("demand-10", "demand-15")
            return dict(plan=plan, feasible=safe, collisions=int(not safe), teleports=0,
                        total_delay_s=20 if plan == "demand-10" else 10,
                        system_time_s=100, arrived=3)

        with patch("arebic.va_plans._evaluate", side_effect=screen):
            report = search(self.experiment, self.directory)
        self.assertTrue(report["extended"])
        self.assertEqual(report["best_plan"], "demand-15")
        self.assertEqual({r["plan"] for r in report["results"]}, set(PLANS + EXTRA_PLANS))
        self.assertTrue(all(r["rank"] is None for r in report["results"] if r["collisions"]))

    def test_no_unsafe_fallback_even_after_extension(self):
        def screen(exp, path):
            path.mkdir()
            (path / "demand.rou.xml").write_text("<routes/>")
            return dict(plan=exp.regional_plan, feasible=False, collisions=1, teleports=0,
                        total_delay_s=10, system_time_s=100, arrived=2)

        with patch("arebic.va_plans._evaluate", side_effect=screen):
            with self.assertRaisesRegex(RuntimeError, "No VA plan"):
                search(self.experiment, self.directory)
        report = json.loads((self.directory / "optimization.json").read_text())
        self.assertIsNone(report["best_plan"])
        self.assertEqual(len(report["results"]), len(PLANS + EXTRA_PLANS))

    def test_paired_district_search_with_spawned_sumo(self):
        report = search(self.experiment, self.directory, workers=3)
        self.assertEqual(json.loads((self.directory / "optimization.json").read_text()), report)
        with (self.directory / "optimization.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), len(PLANS))
        self.assertEqual({r["plan"] for r in rows}, set(PLANS))
        self.assertEqual(rows[0]["plan"], report["best_plan"])
        self.assertEqual(len({r["network_sha256"] for r in rows}), len(PLANS))
        for r in report["results"]:
            directory = self.directory / r["directory"]
            demand = (directory / "demand.rou.xml").read_bytes()
            self.assertEqual(sha256(demand).hexdigest(), report["demand_sha256"])
            self.assertEqual(r["requested"], 101)
            self.assertEqual(r["not_departed"] + r["in_network"] + r["arrived"], 101)
            self.assertEqual(r["collisions"] + r["teleports"], 0)
            self.assertEqual(r["arrived"], 0)
            self.assertGreater(r["total_delay_s"], 0)
            self.assertLessEqual(report["best"]["total_delay_s"], r["total_delay_s"])
