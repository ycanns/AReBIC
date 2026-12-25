"""Regression tests for the paired AReBIC motion and safety audit."""

from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic import paired, stops


class PairedTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.before, self.after = self.root / "before", self.root / "after"
        for name, value in (("NETWORKS", {"va": 10}), ("SEEDS", (1, 2))):
            scoped = patch.object(paired, name, value)
            scoped.start()
            self.addCleanup(scoped.stop)
        for policy, root in zip(paired.POLICIES, (self.before, self.after)):
            for seed in paired.SEEDS:
                self.make_trial(root, seed, policy)
        self.path = self.after / "va/seed-1/improved"

    def make_trial(self, root, seed, policy):
        path = root / "va" / f"seed-{seed}" / policy
        path.mkdir(parents=True)
        demand = f'<routes seed="{seed}"/>'.encode()
        (path / "demand.rou.xml").write_bytes(demand)
        (path / "network.net.xml").write_text(
            '<net><tlLogic id="67"/><junction id="67" x="300" y="400"/>'
            '<junction id="299" x="300" y="430" type="priority"/></net>')
        (path / "scenario.sumocfg").write_text(f"<seed>{seed}</seed>")
        (path / "collisions.xml").write_text('<collisions><collision colliderFront="300,500"/></collisions>')
        (path / "fcd.xml.gz").touch()
        (path / "ssam.log").write_text("arg 3: ttc=1.5\narg 4: pet=5.0\nAnalysis complete.\n"
                                      "Completed exporting to CSV file: ssam.csv\n")
        # Event 0 would fall inside after rounding its coordinates to cm.
        # Simultaneous events 1 and 3 must keep their file order on replay.
        (path / "ssam.csv").write_text(
            "Conflict Listing,4\nTime (min TTC),X (min PET), Y (min PET), ConflictType, FristVID,"
            "SecondVID,TTC,PET,MaxS,MaxD\n"
            "1,300,500.0001,rear end,4,5,0.5,1.5,3,-3\n"
            "0,300,400,crossing,2,6,0.2,1,6,-6\n"
            "2,300,500,rear end,1,2,0.4,1,4,-5\n"
            "0,240,320,rear end,2,1,0.5,1,3,-4\n")
        attrs = dict(network="va", seed=seed, policy=policy, demand_sha256=sha256(demand).hexdigest())
        summary = dict(**attrs, **paired.SETTINGS, requested=10, arrived=seed, departed=5,
                       not_departed=5, in_network=5 - seed, controlled_signals=1,
                       grants=seed, speed_commands=15, grants_by_signal={"67": seed},
                       total_delay_s=100, total_duration_s=20, total_waiting_s=3, system_time_s=150,
                       vehicle_km=seed * 10, collisions=1, teleports=1, ssam_conflicts=4,
                       ssam_min_ttc_s=.2, ssam_min_pet_s=1, ssam_by_type={"rear end": 3, "crossing": 1},
                       ssam_trajectory={"timesteps": 7200, "vehicles": 5})
        if policy == "improved":
            summary.update(improved=True, coordinated_links=3, queue_messages=10, reservation_windows=6,
                           guard67="warning", lane_holds_67=seed, headway_alerts_67=0)
        (path / "summary.json").write_text(json.dumps(summary))
        stops.save([dict(**attrs, junction="67", entries=seed, stopped=1, rolling=seed - 1,
                         pending=3, pending_stopped=2, interrupted=0, last_entry_s=3599)],
                   path / "stops.csv")

    def read(self):
        return paired.analyze(self.before, self.after, cached_stops=True)

    def test_exact_radius_stable_indices_and_different_exposures(self):
        report, visits = self.read()
        self.assertEqual(report["indices"]["va"]["improved"], [1, 3])
        self.assertEqual(report["indices30"]["va"]["improved"], [])
        self.assertEqual(report["crossing299"]["va"]["improved"], [0])
        self.assertEqual(len(visits), 4)
        pooled = report["rows"][-1]
        self.assertEqual((pooled["seed"], pooled["policy"]), ("pooled", "improved"))
        self.assertEqual((pooled["grants"], pooled["speed_commands"]), (3, 30))
        self.assertEqual(pooled["coordinated_links"], 3)
        self.assertEqual((pooled["queue_messages"], pooled["reservation_windows"]), (20, 12))
        self.assertEqual((pooled["lane_holds_67"], pooled["headway_alerts_67"]), (3, 0))
        self.assertEqual(pooled["guard67"], "warning")
        for row in report["rows"]:
            if row["policy"] == "arebic":
                for key in paired.COOPERATION + paired.SITE_CONTROLS:
                    self.assertIsNone(row[key])
        self.assertEqual(pooled["j67_rear_end_pairs"], 2)
        self.assertEqual(pooled["j67_rear_end"], 4)
        self.assertEqual(pooled["j67_collisions"], 2)
        self.assertEqual(pooled["j67_ssam_conflicts"], 6)
        self.assertEqual(pooled["j299_radius_m"], 30)
        self.assertEqual(pooled["j299_crossing"], 2)
        for suffix in ("hard_braking", "low_speed", "short_ttc"):
            self.assertEqual(pooled["j67_rear_end_" + suffix], 2)
        self.assertAlmostEqual(pooled["j67_rear_end_per_1000_entries"], 4000 / 3)
        self.assertAlmostEqual(pooled["j67_stop_pct"], 200 / 3)
        self.assertAlmostEqual(pooled["mean_duration_s"], 40 / 3)
        self.assertEqual(pooled["rear_end_per_1000_vehicle_km"], 200)
        self.assertAlmostEqual(pooled["crossing_per_1000_vehicle_km"], 2000 / 30)
        self.assertEqual(pooled["lane_change_per_1000_vehicle_km"], 0)
        self.assertEqual(pooled["j67_pending"], 6)
        output = self.root / "export"
        paired.publish(report, visits, output, write_json=True)
        self.assertEqual(json.loads((output / "paired.json").read_text()), report)
        js = (output / "paired.js").read_text()
        self.assertTrue(js.startswith("window.AREBIC_PAIRED="))
        self.assertEqual(json.loads(js.split("=", 1)[1][:-2]), report)
        self.assertEqual(len((output / "paired.csv").read_text().splitlines()), 7)
        self.assertEqual(len((output / "paired-stops.csv").read_text().splitlines()), 5)

    def test_mismatched_inputs_rejected_before_publishing(self):
        for name in ("network.net.xml", "scenario.sumocfg", "demand.rou.xml"):
            path = self.path / name
            before = path.read_bytes()
            path.write_bytes(before + b" ")
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Unmatched"):
                self.read()
            path.write_bytes(before)

    def test_reject_wrong_run_or_instrument(self):
        path = self.path / "summary.json"
        valid = json.loads(path.read_text())
        for key, value in (("step", 1), ("improved", False), ("ssm_conflicts", 0),
                           ("arrived", 5), ("ssam_conflicts", 1), ("collisions", 0),
                           ("grants", 2), ("speed_commands", 0), ("coordinated_links", -1),
                           ("queue_messages", None), ("reservation_windows", 0), ("lane_holds_67", -1),
                           ("demand_sha256", "wrong")):
            path.write_text(json.dumps(dict(valid, **{key: value})))
            with self.subTest(key=key), self.assertRaises(ValueError) as error:
                self.read()
            self.assertNotIn("Stale", str(error.exception))

    def test_measurement_presence_must_match_across_seeds(self):
        path = self.path / "summary.json"
        summary = json.loads(path.read_text())
        del summary["headway_alerts_67"]
        del summary["guard67"]
        path.write_text(json.dumps(summary))
        os.utime(self.path / "stops.csv", None)
        with self.assertRaisesRegex(ValueError, "Site control measurements changed"):
            self.read()

    def test_inactive_alerts_and_legacy_trials_remain_distinct_from_zero(self):
        paths = list(self.after.rglob("summary.json"))
        for guard in ("lanes", "off"):
            for i, path in enumerate(paths):
                summary = json.loads(path.read_text())
                if i == 0:
                    summary.pop("guard67", None)
                    summary.pop("headway_alerts_67", None)
                    if guard == "off":
                        summary.pop("lane_holds_67")
                else:
                    summary["guard67"] = guard
                    if guard == "off":
                        summary["lane_holds_67"] = 0
                path.write_text(json.dumps(summary))
                os.utime(path.parent / "stops.csv", None)
            report, _ = self.read()
            total = report["rows"][-1]
            self.assertEqual(total["guard67"], guard)
            self.assertEqual(total["lane_holds_67"], 3 if guard == "lanes" else None)
            self.assertIsNone(total["headway_alerts_67"])

    def test_zero_exposure_and_confirmed_empty_ssam(self):
        row = paired._rates(dict.fromkeys((
            "requested", "entries", "arrived", "vehicle_km", "j67_entries"), 0))
        self.assertIsNone(row["j67_stop_pct"])
        self.assertIsNone(row["j67_rear_end_per_1000_entries"])
        self.assertIsNone(row["j67_rear_end_30m_per_1000_entries"])
        self.assertIsNone(row["ssam_per_1000_vehicle_km"])
        (self.path / "ssam.csv").unlink()
        empty = dict(ssam_conflicts=0, ssam_by_type={}, ssam_min_ttc_s=None, ssam_min_pet_s=None)
        with self.assertRaisesRegex(ValueError, "incomplete analysis"):
            paired._ssam(self.path, empty, (0, 0), (200, 0))
        (self.path / "ssam.log").write_text("arg 3: ttc=1.5\narg 4: pet=5.0\nAnalysis complete.\n"
                                           "No conflicts to export to a .csv file.\n")
        counts, indices = paired._ssam(self.path, empty, (0, 0), (200, 0))
        self.assertEqual(counts["rear_end"], 0)
        self.assertEqual(indices, dict(indices=[], indices30=[], crossing299=[]))

    def test_crossing_diagnostic_uses_raw_min_pet_point_and_own_radius(self):
        summary = json.loads((self.path / "summary.json").read_text())
        # Moving node 299 just beyond 30 m must not change the main 67 counts.
        counts, ids = paired._ssam(self.path, summary, (300, 400), (300, 430.001))
        self.assertEqual((counts["j299_crossing"], counts["j67_crossing"]), (0, 1))
        self.assertEqual(ids["crossing299"], [])
        # A rear-end event directly at 299 is not a crossing.
        counts, _ = paired._ssam(self.path, summary, (300, 400), (240, 320))
        self.assertEqual(counts["j299_crossing"], 0)

    def test_nested_rear_end_radii_include_exact_boundary(self):
        summary = json.loads((self.path / "summary.json").read_text())
        for y, expected in ((470, (1, 2)), (450, (0, 1)), (449.999, (0, 0))):
            counts, ids = paired._ssam(self.path, summary, (300, y), (1000, 1000))
            self.assertEqual((counts["j67_rear_end_30m"], counts["j67_rear_end_50m"]), expected)
            self.assertEqual(ids["indices30"], [3] if y == 470 else [])
            self.assertEqual(counts["j67_rear_end_30m_hard_braking"], expected[0])
            self.assertEqual(counts["j67_rear_end_30m_short_ttc"], expected[0])

    def test_collision_front_positions_have_independent_diagnostic_radii(self):
        for y, expected in ((370, (1, 0)), (460, (0, 1)), (460.0001, (0, 0))):
            (self.path / "collisions.xml").write_text(
                f'<collisions><collision colliderFront="300,{y},0"/></collisions>')
            report, _ = self.read()
            first = report["rows"][1]
            self.assertEqual((first["j67_collisions_30m"], first["j299_collisions"]), expected)
            self.assertEqual(first["j67_collisions"], 1)
            self.assertEqual(first["j299_crossing"], 1)
            self.assertEqual(first["j67_rear_end_30m"], 0)

    def test_core_rate_uses_total_entries_and_counts(self):
        for path in self.root.rglob("network.net.xml"):
            path.write_text(path.read_text().replace('y="400"', 'y="470"'))
            os.utime(path.parent / "stops.csv", None)
        report, _ = self.read()
        self.assertEqual(report["indices30"]["va"]["arebic"], [3])
        total = report["rows"][-1]
        self.assertEqual(total["j67_rear_end_30m"], 2)
        self.assertAlmostEqual(total["j67_rear_end_30m_per_1000_entries"], 2000 / 3)

    def test_stop_cache_explicit_and_fresh(self):
        os.utime(self.path / "stops.csv", (0, 0))
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.read()
        with patch.object(stops, "report", side_effect=RuntimeError("rescanning")):
            with self.assertRaisesRegex(RuntimeError, "rescanning"):
                paired.analyze(self.before, self.after)
