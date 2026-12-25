"""Keep the two public controller comparisons matched to the actual replays."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arebic import hourly, upgrade
from tests.local_tables import table


class UpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = Path(__file__).parents[1] / "docs"
        cls.report = hourly.manifest(cls.docs, "paired.js", "AREBIC_PAIRED")
        cls.extra = hourly.manifest(cls.docs, "improved.js", "AREBIC_IMPROVED")

    def test_local_exports_match_each_seed(self):
        records = self.report["rows"]
        trials = table("paired.csv")
        self.assertEqual(len(trials), len(records))
        for row, trial in zip(records, trials):
            for k, v in row.items():
                self.assertEqual(trial[k], str(v) if v is not None else "", k)
        stops = table("paired-stops.csv")
        incidents = table("paired-collisions.csv")
        self.assertEqual([r for r in incidents if r["policy"] == "improved"],
                         table("improved-collisions.csv"))
        for row in records:
            if row["seed"] == "pooled":
                continue
            def same_trial(item):
                return all(item[k] == str(row[k]) for k in ("network", "seed", "policy"))
            sites = [v for v in stops if same_trial(v)]
            self.assertEqual(len(sites), 51 if row["network"] == "va" else 11)
            site, = [v for v in sites if v["junction"] == "67"]
            for k in ("entries", "stopped", "rolling", "pending", "interrupted"):
                self.assertEqual(row["j67_" + k], int(site[k]))
                self.assertEqual(row[k], sum(int(v[k]) for v in sites))
            self.assertEqual(row["collisions"], sum(map(same_trial, incidents)))

    def test_matched_public_results_and_counts(self):
        records = self.report["rows"]
        self.assertEqual(len(records), 16)
        for network in ("va", "district"):
            rows = [r for r in records if r["network"] == network]
            for seed in (1, 2, 3):
                group = [r for r in rows if r["seed"] == seed]
                self.assertCountEqual([r["policy"] for r in group], ["arebic", "improved"])
                for k in ("network_sha256", "demand_sha256", "requested"):
                    self.assertEqual(group[0][k], group[1][k])
                for r in group:
                    self.assertEqual(r["entries"], r["stopped"] + r["rolling"])
                    self.assertEqual(r["j67_entries"], r["j67_stopped"] + r["j67_rolling"])
                    self.assertEqual(r["ssam_conflicts"], r["rear_end"] + r["crossing"] + r["lane_change"])
                    if r["policy"] == "improved":
                        self.assertGreater(r["lane_holds_67"], 0)
                        self.assertGreater(r["queue_messages"], 0)
                        self.assertGreater(r["reservation_windows"], 0)
            for policy in ("arebic", "improved"):
                total, = [r for r in rows if r["policy"] == policy and r["seed"] == "pooled"]
                runs = [r for r in rows if r["policy"] == policy and r["seed"] != "pooled"]
                for k in ("j67_entries", "j67_stopped", "j67_rear_end", "arrived", "total_delay_s",
                          "vehicle_km", "ssam_conflicts", "rear_end", "collisions", "j299_crossing",
                          "j67_rear_end_30m", "j67_rear_end_30m_short_ttc", "j67_rear_end_30m_hard_braking",
                          "j67_collisions_30m", "j299_collisions"):
                    self.assertAlmostEqual(total[k], sum(r[k] for r in runs), places=5)
                self.assertAlmostEqual(total["j67_stop_pct"], 100 * total["j67_stopped"] / total["j67_entries"])
                self.assertAlmostEqual(total["j67_rear_end_per_1000_entries"],
                                       1000 * total["j67_rear_end"] / total["j67_entries"])
                self.assertAlmostEqual(total["j67_rear_end_30m_per_1000_entries"],
                                       1000 * total["j67_rear_end_30m"] / total["j67_entries"])

    def test_restored_maps_and_local_replay_indices(self):
        for network, indices in self.report["indices"].items():
            geometry = self.extra["maps"][network]
            center = {j["id"]: (j["x"], j["y"]) for j in geometry["junctions"] + geometry["priority"]}
            self.assertIn("299", center)
            self.assertNotIn("300", center)
            for policy in indices:
                record = self.extra["records"][network + "_" + policy]
                first, = [r for r in self.report["rows"] if r["network"] == network and
                          r["policy"] == policy and r["seed"] == 1]
                self.assertEqual(len(record["chunks"]), 60)
                self.assertEqual(len(record["stops"]), 51 if network == "va" else 11)
                for field in ("entries", "stopped", "rolling", "pending", "interrupted"):
                    self.assertEqual(first["j67_" + field], record["stops"]["67"][field])
                    self.assertEqual(first[field], sum(v[field] for v in record["stops"].values()))
                self.assertEqual(first["collisions"], len(record["incidents"]))
                for key in ("demand_sha256", "arrived", "ssam_conflicts", "total_delay_s", "vehicle_km"):
                    self.assertEqual(first[key], record["summary"][key])
                self.assertEqual(first["network_sha256"], record["pooled"]["network_sha256"])
                core = self.report["indices30"][network][policy]
                self.assertTrue(set(core) <= set(indices[policy]))
                for key, junction, kind, radius, metric in (
                        ("indices", "67", "rear end", 100, "j67_rear_end"),
                        ("indices30", "67", "rear end", 30, "j67_rear_end_30m"),
                        ("crossing299", "299", "crossing", 30, "j299_crossing")):
                    items = self.report[key][network][policy]
                    self.assertEqual(len(items), first[metric])
                    self.assertEqual(items, sorted(set(items)))
                    for i in items:
                        event = record["conflicts"][i]
                        self.assertEqual(event["type"], kind)
                        # The viewer rounds coordinates to 1 cm *after* membership is determined.
                        self.assertLessEqual(math.dist(center[junction], (event["x"], event["y"])), radius + .01)

    def test_fresh_runs_do_not_overwrite_existing_results(self):
        with TemporaryDirectory() as temp:
            before, after = Path(temp) / "original", Path(temp) / "new"
            with self.assertRaisesRegex(ValueError, "Missing baseline"):
                upgrade.simulate(before, after, 1)
            (after / "va/seed-1/improved").mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "new output"):
                upgrade.simulate(before, after, 1, run_baseline=True)
