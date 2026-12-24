"""Fixed-time search checks, including paired demand across spawned SUMO jobs."""

import csv
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from arebic.optimize import _pareto_candidates, _proportional, _system_time, _transfers, optimize
from arebic.simulation import Experiment


class TimingSearchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def test_green_budget_and_stage_minima(self):
        base = (18, 6, 18, 16)
        minimum = (10, 6, 7, 12)
        self.assertEqual(_proportional(base, minimum, 78), base)
        self.assertEqual(_proportional(base, minimum, 55), minimum)
        for cycle in range(55, 130):
            plan = _proportional(base, minimum, cycle)
            transfers = list(_transfers(plan, minimum))
            self.assertEqual(len(transfers), len(set(transfers)))
            for greens in [plan, *transfers]:
                self.assertEqual(sum(greens) + 20, cycle)
                self.assertTrue(all(g >= m for g, m in zip(greens, minimum)))
        self.assertEqual(len(list(_transfers(base, (5,) * 4))), 12)

    def test_objective_includes_unfinished_and_not_inserted(self):
        (self.directory / "demand.rou.xml").write_text(
            '<routes><vehicle id="v0" depart="1.125"/><vehicle id="v1" depart="10.5"/>'
            '<vehicle id="v2" depart="20"/></routes>')
        (self.directory / "tripinfo.xml").write_text(
            '<tripinfos><tripinfo id="v0" depart="7" duration="16" arrival="23"/></tripinfos>')
        self.assertAlmostEqual(_system_time(self.directory, 70), 21.875 + 59.5 + 50.0)

    def test_invalid_search_and_existing_outputs(self):
        exp = Experiment(mode="fixed")
        for cycles, workers in (((), 1), ((39,), 1), ((80.5,), 2), ((60,), 0)):
            with self.assertRaises(ValueError):
                optimize(exp, self.directory, cycles=cycles, workers=workers)
        with self.assertRaises(ValueError):
            optimize(replace(exp, mode="arebic"), self.directory, cycles=(70,))
        self.assertEqual(list(self.directory.iterdir()), [])
        output = self.directory / "optimization.json"
        output.write_text("previous")
        with self.assertRaisesRegex(ValueError, "--output"):
            optimize(exp, self.directory, cycles=(80,))
        self.assertEqual(output.read_text(), "previous")

    def test_infeasible_plans_cannot_win(self):
        def fake_run(exp, directory, replay):
            (directory / "demand.rou.xml").write_text('<routes><vehicle id="a" depart="0"/></routes>')
            collision = int(sum(exp.greens) == 21)
            teleport = int(sum(exp.greens) == 22)
            arrival = 55 if collision or teleport else 60
            (directory / "tripinfo.xml").write_text(
                f'<tripinfos><tripinfo id="a" arrival="{arrival}"/></tripinfos>')
            return dict(arrived=1, collisions=collision, teleports=teleport)

        with patch("arebic.optimize.run", side_effect=fake_run):
            report = optimize(Experiment(mode="fixed", greens=(5,) * 4), self.directory,
                              cycles=(42, 41, 42))
        self.assertEqual(report["best"]["cycle_s"], 40)
        self.assertEqual([row["rank"] for row in report["results"]], [1, None, None])

    def test_pareto_frontier_preserves_tied_ids_and_excludes_unsafe_plans(self):
        def point(number, time, conflicts, feasible=True):
            return dict(candidate=number, system_time_s=time, ssam_conflicts=conflicts,
                        feasible=feasible)

        rows = [point(7, 5, 9), point(4, 5, 7), point(1, 6, 7), point(2, 7, 3),
                point(3, 7, 3), point(2, 7, 3), point(5, 8, 6), point(6, 9, 0),
                point(8, 1, 0, feasible=False)]
        self.assertEqual(_pareto_candidates(rows), [4, 2, 3, 6])

    def test_ssam_on_each_plan_and_ssm_still_breaks_ties(self):
        calls = []

        def fake_run(exp, directory, replay):
            calls.append((exp.safety, exp.ssam, replay))
            directory.mkdir(exist_ok=True)
            (directory / "demand.rou.xml").write_text('<routes><vehicle id="v" depart="0"/></routes>')
            (directory / "tripinfo.xml").write_text(
                '<tripinfos><tripinfo id="v" arrival="65"/></tripinfos>')
            return dict(arrived=1, collisions=0, teleports=0, ssm_conflicts=exp.greens[0] - 5,
                        ssam_conflicts=6 - exp.greens[0])

        with patch("arebic.optimize.run", side_effect=fake_run), patch("arebic.assessment.check_ssam"):
            report = optimize(Experiment(mode="fixed", greens=(6, 5, 5, 5), ssam=True),
                              self.directory, cycles=(40,))
        self.assertEqual(report["best"]["cycle_s"], 40)
        self.assertEqual(report["best_directory"], "winner")
        self.assertEqual(calls, [(True, True, False), (True, True, False), (True, True, True)])
        self.assertEqual(report["best"]["candidate"], 2)
        self.assertEqual(report["pareto_candidates"], [1])
        self.assertIn("SSAM", report["objective"])
        self.assertEqual(json.loads((self.directory / "optimization.json").read_text()), report)
        with (self.directory / "optimization.csv").open(newline="") as stream:
            self.assertEqual([row["ssam_conflicts"] for row in csv.DictReader(stream)], ["1", "0"])

    def test_both_safety_counts_must_be_reproducible(self):
        for metric in ("ssm_conflicts", "ssam_conflicts"):
            def fake_run(exp, directory, replay):
                directory.mkdir(exist_ok=True)
                (directory / "demand.rou.xml").write_text("<routes/>")
                (directory / "tripinfo.xml").write_text("<tripinfos/>")
                stats = dict(arrived=0, collisions=0, teleports=0, ssm_conflicts=0, ssam_conflicts=0)
                if replay:
                    stats[metric] = 1
                return stats

            output = self.directory / metric
            exp = Experiment(mode="fixed", greens=(5,) * 4, ssam=True)
            with self.subTest(metric=metric), patch("arebic.assessment.check_ssam"):
                with patch("arebic.optimize.run", side_effect=fake_run):
                    with self.assertRaisesRegex(RuntimeError, metric):
                        optimize(exp, output, cycles=(40,))
                self.assertFalse((output / "optimization.json").exists())

    def test_paired_sumo_search_and_replay(self):
        experiment = Experiment(mode="fixed", duration=80, greens=(5,) * 4, safety=True)
        report = optimize(experiment, self.directory, cycles=(40, 41), workers=2, replay=True)
        self.assertNotIn("pareto_candidates", report)
        self.assertEqual(json.loads((self.directory / "optimization.json").read_text()), report)
        with (self.directory / "optimization.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(len(rows), len(report["results"]))
        self.assertEqual(rows[0]["rank"], "1")
        self.assertEqual(float(rows[0]["system_time_s"]), report["best"]["system_time_s"])
        winner = self.directory / report["best_directory"]
        self.assertTrue((winner / "replay.json").exists())
        self.assertTrue((winner / "ssm.csv").exists())
        expected_demand = (winner / "demand.rou.xml").read_bytes()
        for row in report["results"]:
            directory = self.directory / row["directory"]
            self.assertEqual((directory / "demand.rou.xml").read_bytes(), expected_demand)
            actual = ET.parse(directory / "network.net.xml").findall("tlLogic/phase")[::3]
            self.assertEqual([int(float(p.get("duration"))) for p in actual], row["greens"])
            self.assertIn("ssm_conflicts", row)
            self.assertGreaterEqual(row["system_time_s"], report["best"]["system_time_s"])
