"""Horizon accounting, replay transfer and reproducibility of VA studies."""

import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic.comparison import POLICIES, evaluate_region, pool_trials, repeat_comparison
from arebic.simulation import Experiment, _regional_metrics


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.exp = Experiment(network="district", duration=60, penetration=0.5)

    def test_all_requests_including_pending_and_unfinished(self):
        d = self.directory
        (d / "demand.rou.xml").write_text(
            '<routes><vehicle id="a" depart="0.125"/><vehicle id="b" depart="2"/>'
            '<vehicle id="c" depart="3"/></routes>')
        (d / "all_tripinfo.xml").write_text(
            '<tripinfos><tripinfo id="a" depart="0.5" arrival="5" routeLength="30" timeLoss="1"/>'
            '<tripinfo id="b" depart="4" arrival="-1" routeLength="20" timeLoss="2"/></tripinfos>')
        stats = _regional_metrics(d, 10)
        self.assertEqual(stats, dict(observed_trips=2, total_delay_s=12.375,
                                     system_time_s=19.875, vehicle_km=0.05))
        self.assertNotIn('id="b"', (d / "tripinfo.xml").read_text())

    def test_actual_matched_replays_and_report(self):
        report = evaluate_region(self.exp, self.directory, workers=3, replay=True)
        self.assertEqual(report, json.loads((self.directory / "comparison.json").read_text()))
        with (self.directory / "comparison.csv").open(newline="") as stream:
            table = list(csv.DictReader(stream))
        bundle = json.loads((self.directory / "comparison.replay.json").read_text())
        self.assertEqual(bundle["format"], "arebic-comparison-v1")
        self.assertEqual([r["policy"] for r in table], list(POLICIES))
        self.assertEqual([r["summary"] for r in bundle["records"]], report["results"])
        for name, row in zip(POLICIES, report["results"]):
            xml = (self.directory / name / "demand.rou.xml").read_bytes()
            self.assertEqual(sha256(xml).hexdigest(), report["demand_sha256"])
            self.assertGreater(row["vehicle_km"], 0)
            self.assertTrue(row["safety"])
            self.assertEqual(row["ssm_per_1000_vehicle_km"],
                             round(row["ssm_conflicts"] * 1000 / row["vehicle_km"], 3))
        with self.assertRaisesRegex(ValueError, "empty"):
            evaluate_region(self.exp, self.directory)

    def test_replications_pool_by_distance_and_requests(self):
        def fake(exp, *args, **kwargs):
            a = exp.seed == 1
            return dict(results=[
                dict(policy=p, requested=5 if a else 15, arrived=0,
                     in_network=4 if a else 14, not_departed=1, total_delay_s=50 if a else 70,
                     vehicle_km=1 if a else 3, ssm_conflicts=2, ssm_geometry_warning=a,
                     collisions=0, teleports=0) for p in POLICIES])
        with patch("arebic.comparison.evaluate_region", side_effect=fake):
            report = repeat_comparison(self.exp, self.directory, replications=2)
        self.assertEqual(len(report["results"]), 6)
        for row in report["pooled"]:
            self.assertEqual(row["delay_per_request_s"], 6)
            self.assertEqual(row["ssm_per_1000_vehicle_km"], 1000)
            self.assertTrue(row["ssm_geometry_warning"])

    def test_offline_safety_pool_preserves_counts_and_missing_instruments(self):
        rows = [dict(policy=p, requested=10, not_departed=2, in_network=4, arrived=4,
                     departed=8, total_delay_s=30, system_time_s=50, vehicle_km=km,
                     ssam_conflicts=5, ssam_min_ttc_s=ttc, collisions=1, teleports=1)
                for p in POLICIES for km, ttc in [(20, None), (80, .2)]]
        for result in pool_trials("va", 2, rows)["pooled"]:
            self.assertEqual(result["ssam_per_1000_vehicle_km"], 100)
            self.assertEqual(result["ssam_min_ttc_s"], .2)
            self.assertEqual(result["collisions"], 2)
            self.assertEqual(result["system_time_s"], 100)
            self.assertNotIn("ssm_conflicts", result)
        with self.assertRaisesRegex(ValueError, "Incomplete group"):
            pool_trials("va", 2, rows[:-1])

    def test_offline_safety_keeps_all_vehicles_without_ssm(self):
        from arebic.assessment import check_ssam
        try:
            check_ssam()
        except RuntimeError as error:
            self.skipTest(str(error))
        exp = Experiment(network="district", duration=30, penetration=.5,
                         ssam_only=True, ssam=True)
        report = evaluate_region(exp, self.directory, workers=3)
        for row in report["results"]:
            self.assertEqual(row["ssam_trajectory"]["timesteps"], 60)
            self.assertEqual(row["ssam_trajectory"]["vehicles"], row["departed"])
            self.assertNotIn("ssm_conflicts", row)
            self.assertFalse((self.directory / row["policy"] / "ssm.xml").exists())
