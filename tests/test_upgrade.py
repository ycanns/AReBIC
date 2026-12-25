"""Keep the two public controller comparisons matched to the actual replays."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arebic import hourly, upgrade


class UpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = Path(__file__).parents[1] / "docs"
        cls.report = hourly.manifest(cls.docs, "paired.js", "AREBIC_PAIRED")
        cls.index = hourly.manifest(cls.docs, "hour.js", "AREBIC_HOUR")
        cls.extra = hourly.manifest(cls.docs, "improved.js", "AREBIC_IMPROVED")

    def table(self, name):
        with (self.docs / name).open(encoding="utf8", newline="") as f:
            return list(csv.DictReader(f))

    def test_matched_public_results_and_counts(self):
        records = self.report["rows"]
        trials = self.table("paired.csv")
        self.assertEqual(len(records), 16)
        self.assertEqual(len(trials), len(records))
        for row, trial in zip(records, trials):
            for k, v in row.items():
                self.assertEqual(trial[k], str(v) if v is not None else "", k)
        stops = self.table("paired-stops.csv")
        incidents = self.table("improved-collisions.csv")
        for network, count in (("va", 51), ("district", 11)):
            rows = [r for r in records if r["network"] == network]
            for seed in (1, 2, 3):
                group = [r for r in rows if r["seed"] == seed]
                self.assertCountEqual([r["policy"] for r in group], ["arebic", "improved"])
                for k in ("network_sha256", "demand_sha256", "requested"):
                    self.assertEqual(group[0][k], group[1][k])
                for r in group:
                    selected = [v for v in stops if v["network"] == network
                                and v["seed"] == str(seed) and v["policy"] == r["policy"]]
                    self.assertEqual(len(selected), count)
                    site, = [v for v in selected if v["junction"] == "67"]
                    for k in ("entries", "stopped", "rolling", "pending", "interrupted"):
                        self.assertEqual(r["j67_" + k], int(site[k]))
                        self.assertEqual(r[k], sum(int(v[k]) for v in selected))
                    self.assertEqual(r["ssam_conflicts"], r["rear_end"] + r["crossing"] + r["lane_change"])
                    if r["policy"] == "improved":
                        self.assertEqual(r["collisions"], sum(e["network"] == network and
                                         e["seed"] == str(seed) for e in incidents))
                        self.assertGreater(r["queue_messages"], 0)
                        self.assertGreater(r["reservation_windows"], 0)
            for policy in ("arebic", "improved"):
                total, = [r for r in rows if r["policy"] == policy and r["seed"] == "pooled"]
                runs = [r for r in rows if r["policy"] == policy and r["seed"] != "pooled"]
                for k in ("j67_entries", "j67_stopped", "j67_rear_end", "arrived", "total_delay_s",
                          "vehicle_km", "ssam_conflicts", "rear_end", "collisions", "j299_crossing"):
                    self.assertAlmostEqual(total[k], sum(r[k] for r in runs), places=5)
                self.assertAlmostEqual(total["j67_stop_pct"], 100 * total["j67_stopped"] / total["j67_entries"])
                self.assertAlmostEqual(total["j67_rear_end_per_1000_entries"],
                                       1000 * total["j67_rear_end"] / total["j67_entries"])

    def test_all_local_rear_end_replay_indices(self):
        for network, indices in self.report["indices"].items():
            for policy, items in indices.items():
                record = (self.index if policy == "arebic" else self.extra)["records"][network + "_" + policy]
                first, = [r for r in self.report["rows"] if r["network"] == network and
                          r["policy"] == policy and r["seed"] == 1]
                self.assertEqual(len(items), first["j67_rear_end"])
                self.assertEqual(len(record["chunks"]), 60)
                self.assertEqual(first["j67_entries"], record["stops"]["67"]["entries"])
                self.assertEqual(first["demand_sha256"], record["summary"]["demand_sha256"])
                self.assertEqual(items, sorted(set(items)))
                for i in items:
                    self.assertEqual(record["conflicts"][i]["type"], "rear end")

    def test_fresh_runs_do_not_overwrite_existing_results(self):
        with TemporaryDirectory() as temp:
            before, after = Path(temp) / "original", Path(temp) / "new"
            with self.assertRaisesRegex(ValueError, "Missing baseline"):
                upgrade.simulate(before, after, 1)
            (after / "va/seed-1/improved").mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "new output"):
                upgrade.simulate(before, after, 1, run_baseline=True)
