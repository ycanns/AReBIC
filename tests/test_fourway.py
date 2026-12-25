"""Validate the matched four-controller export without a SUMO installation run."""

import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic import fourway, hourly, paired, request_audit
from tests.local_tables import table


class FourWayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.roots = [self.root / name for name in fourway.POLICIES]
        for mock in (patch.object(paired, "NETWORKS", {"va": 10}),
                     patch.object(paired, "SEEDS", (1, 2)),
                     patch.object(request_audit, "v75_detectors", return_value={1, 2})):
            mock.start()
            self.addCleanup(mock.stop)
        for root, policy in zip(self.roots, fourway.POLICIES):
            for seed in paired.SEEDS:
                self.trial(root, policy, seed)
        self.hybrid = self.roots[-1] / "va/seed-1/hybrid"

    def test_simulate_protects_all_preexisting_trials(self):
        with patch.object(fourway, "ProcessPoolExecutor") as pool:
            with self.assertRaisesRegex(ValueError, "Existing trial"):
                fourway.simulate(self.roots, workers=2)
            pool.assert_not_called()

    def test_simulation_flags_and_fresh_output_layout(self):
        roots = [self.root / "new"] * 4
        with patch.object(fourway, "ProcessPoolExecutor") as pool, patch("arebic.simulation.run") as run:
            pool.return_value.__enter__.return_value.map.side_effect = map
            fourway.simulate(roots, workers=2)
        self.assertEqual(run.call_count, 8)
        for i, call in enumerate(run.call_args_list):
            exp, folder = call.args
            exp.validate()
            self.assertEqual(exp.policy, fourway.POLICIES[i % 4])
            self.assertTrue(exp.ssam_only)
            self.assertEqual((exp.duration, exp.step, exp.scale, exp.penetration), (3600, .5, 1., .5))
            self.assertEqual(folder, self.root / "new" / "va" / f"seed-{exp.seed}" / exp.policy)

    def trial(self, root, policy, seed):
        path = root / "va" / f"seed-{seed}" / policy
        path.mkdir(parents=True)
        cooperative = policy in fourway.COOPERATIVE
        upstream = policy in ("orchestrate", "hybrid")
        demand = f'<routes seed="{seed}"/>'.encode()
        (path / "demand.rou.xml").write_bytes(demand)
        (path / "scenario.sumocfg").write_text(f"<seed>{seed}</seed>")
        (path / "network.net.xml").write_text(
            '<net><tlLogic id="67"/><junction id="67" x="0" y="0"/>'
            '<junction id="299" x="0" y="30"/><junction id="302" x="0" y="31" type="priority"/></net>')
        (path / "collisions.xml").write_text("<collisions/>")
        (path / "sumo.log").write_text(
            "Warning: Vehicle 'v0' performs emergency braking on lane 'a'\n"
            "Warning: 13 total messages of type: Vehicle '%' performs emergency braking on lane '%'\n")
        (path / "ssam.log").write_text("arg 3: ttc=1.5\narg 4: pet=5.0\nAnalysis complete.\n"
                                      "Completed exporting to CSV file: ssam.csv\n")
        (path / "ssam.csv").write_text(
            "Conflict Listing,3\nTime (min TTC),X (min PET),Y (min PET),ConflictType,FristVID,"
            "SecondVID,TTC,PET,MaxS,MaxD\n"
            "1,0,30.0001,rear end,1,2,0.5,1.5,3,-3\n"
            "2,0,30,rear end,3,4,0.4,1,4,-5\n"
            "3,0,60.0001,crossing,4,5,0.2,1,6,-6\n")
        distance = 89 + seed if upstream else 25
        grant = 38 if cooperative else 29
        (path / "events.csv").write_text(
            "event,cv,distance_m,junction,detector,arrival_s,acceleration_m_s2,first_seen_s,time_s,"
            "plan_rank,priority_basis,queue_shift_s\n"
            f"checkpoint,0,{distance},67,101,20,-1,1,1,2,request,0\n"
            "advice,1,78,67,,19,-0.5,1,3,3,queue,-2\n"
            f"grant,1,{grant},67,,22,0,1,12,1,window,0\n"
            "checkpoint,1,0,67,8001,,0,1,22,,,\n")
        summary = dict(**paired.SETTINGS, network="va", seed=seed, policy=policy,
                       demand_sha256=sha256(demand).hexdigest(), improved=policy == "improved",
                       orchestrate=policy == "orchestrate", hybrid=policy == "hybrid",
                       guard67="queue" if cooperative else "", requested=10, observed_trips=5,
                       arrived=seed, departed=5, not_departed=5, in_network=5 - seed,
                       controlled_signals=1, grants=1, speed_commands=1, grants_by_signal={"67": 1},
                       total_delay_s=100, total_duration_s=20, total_waiting_s=3, system_time_s=150,
                       vehicle_km=seed * 10, collisions=0, teleports=0, ssam_conflicts=3,
                       ssam_min_ttc_s=.2, ssam_min_pet_s=1, ssam_by_type={"rear end": 2, "crossing": 1},
                       ssam_trajectory={"timesteps": 7200, "vehicles": 5, "records": 36000})
        if cooperative:
            summary.update(coordinated_links=4, **dict.fromkeys(fourway.ACTIVITY, 5))
        if policy == "hybrid":
            summary["planning_samples"] = dict(plans=50, followers=12, extended=8,
                                               ahead_of_older=3, ahead_window=1, ahead_queue=2)
        (path / "summary.json").write_text(json.dumps(summary))

    def test_weighted_rates_raw_coordinates_warning_totals_and_upstream_limits(self):
        report = fourway.analyze(*self.roots)
        self.assertEqual(len(report["runs"]), 8)
        base, improved, requests, hybrid = report["pooled"]
        self.assertIsNone(base["queue_messages"])
        self.assertIsNone(requests["coordinated_links"])
        self.assertEqual(improved["coordinated_links"], 4)
        self.assertEqual(hybrid["queue_messages"], 10)
        self.assertIsNone(improved["plans"])
        self.assertEqual((hybrid["plans"], hybrid["followers"], hybrid["extended"]), (100, 24, 16))
        self.assertEqual((hybrid["ahead_of_older"], hybrid["ahead_queue"], hybrid["ahead_retained"]),
                         (6, 4, 0))
        self.assertEqual(hybrid["j67_rear_end_30m"], 2)
        self.assertEqual(hybrid["j67_rear_end_50m"], 4)
        self.assertEqual(hybrid["j67_entries"], 2)
        self.assertEqual(hybrid["j67_rear_end_30m_per_1000_entries"], 1000)
        self.assertEqual(hybrid["far_first_checkpoints"], 2)
        self.assertEqual((hybrid["j299_crossing"], hybrid["j302_crossing"]), (0, 2))
        self.assertEqual(hybrid["ssam_per_1000_vehicle_km"], 200)
        self.assertAlmostEqual(hybrid["rear_end_per_1000_vehicle_km"], 4000 / 30)
        self.assertEqual(hybrid["delay_per_request_s"], 10)
        self.assertAlmostEqual(hybrid["mean_duration_s"], 40 / 3)
        self.assertEqual(hybrid["emergency_braking_warnings"], 26)
        self.assertEqual([r["max_grant_m"] for r in report["pooled"]], [29, 38, 29, 38])
        self.assertEqual([r["j67_v75_far"] for r in report["pooled"]], [0, 0, 2, 2])
        self.assertEqual(hybrid["j67_v75_max_m"], 91)
        self.assertIsNone(hybrid["demand_sha256"])
        output = self.root / "export"
        fourway.publish(report, output)
        self.assertEqual(hourly.manifest(output, "fourway.js", "AREBIC_FOURWAY"), report)
        with (output / "fourway.csv").open() as stream:
            table = list(csv.DictReader(stream))
        self.assertEqual(table, [{k: "" if v is None else str(v) for k, v in row.items()}
                                 for row in report["runs"]])

    def test_reject_mismatched_input_for_any_controller(self):
        for root in self.roots:
            for name in ("demand.rou.xml", "network.net.xml", "scenario.sumocfg"):
                path = root / "va/seed-1" / root.name / name
                source = path.read_bytes()
                path.write_bytes(source + b" ")
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unmatched"):
                    fourway.analyze(*self.roots)
                path.write_bytes(source)

    def test_reject_missing_or_inconsistent_observations(self):
        path = self.hybrid / "summary.json"
        valid = json.loads(path.read_text())
        for key, value in (("step", 1), ("hybrid", False), ("guard67", "warning"),
                           ("queue_messages", 0), ("arrived", 5), ("observed_trips", 4),
                           ("ssam_conflicts", 1), ("collisions", 1), ("grants", 2),
                           ("planning_samples", dict(valid["planning_samples"], ahead_queue=0))):
            path.write_text(json.dumps(dict(valid, **{key: value})))
            with self.subTest(key=key), self.assertRaises(ValueError):
                fourway.analyze(*self.roots)
        path.write_text(json.dumps(valid))
        for name, before, after in (("ssam.log", "ttc=1.5", "ttc=1.0"),
                                    ("ssam.csv", "Listing,3", "Listing,4"),
                                    ("events.csv", "grant,1,38", "grant,1,38.001"),
                                    ("events.csv", "advice,1", "advice,0"),
                                    ("events.csv", "window", "unknown"),
                                    ("events.csv", "-1,1,1", "-1,3,1")):
            path = self.hybrid / name
            original = path.read_text()
            path.write_text(original.replace(before, after))
            with self.subTest(name=name), self.assertRaises(ValueError):
                fourway.analyze(*self.roots)
            path.write_text(original)

    def test_warning_samples_without_summary(self):
        message = "Warning: Vehicle 'v1' performs emergency braking on lane 'a'\n"
        self.assertEqual(fourway._braking(""), 0)
        self.assertEqual(fourway._braking(message * 3), 3)


class PublishedStudyTests(unittest.TestCase):
    def test_local_export_matches_fourway_runs(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        report = hourly.manifest(docs, "fourway.js", "AREBIC_FOURWAY")
        rows = table("fourway.csv")
        self.assertEqual(len(rows), 24)
        for raw, trial in zip(rows, report["runs"]):
            self.assertEqual(raw, {k: "" if v is None else str(v) for k, v in trial.items()})

    def test_complete_matrix_matches_references_and_weighted_totals(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        report = hourly.manifest(docs, "fourway.js", "AREBIC_FOURWAY")
        self.assertEqual(len(report["runs"]), 24)
        self.assertEqual(len(report["pooled"]), 8)
        for trial in report["runs"]:
            self.assertEqual(trial["requested"], trial["not_departed"] + trial["in_network"] + trial["arrived"])
            self.assertEqual(trial["ssam_conflicts"], sum(trial[k] for k in ("rear_end", "crossing", "lane_change")))
            self.assertEqual((trial["duration"], trial["step"], trial["scale"], trial["penetration"],
                              trial["ttc_limit_s"], trial["pet_limit_s"]), (3600, .5, 1, .5, 1.5, 5.))
        # Compare the two common policies using the published manifests
        # even when no raw seed-level exports are installed.
        for ref in hourly.manifest(docs, "paired.js", "AREBIC_PAIRED")["rows"]:
            if ref["seed"] == "pooled":
                pooled, = (r for r in report["pooled"]
                           if all(ref[k] == r[k] for k in ("network", "policy")))
                for k in ("arrived", "ssam_conflicts", "total_delay_s", "vehicle_km"):
                    self.assertAlmostEqual(pooled[k], ref[k], places=5)
                continue
            same, = (r for r in report["runs"] if all(ref[k] == r[k] for k in ("network", "seed", "policy")))
            for k in ("demand_sha256", "requested", "arrived", "not_departed", "in_network",
                      "collisions", "teleports", "total_delay_s", "ssam_conflicts", "vehicle_km"):
                self.assertEqual(same[k], ref[k])
        for network in paired.NETWORKS:
            for seed in paired.SEEDS:
                trials = [r for r in report["runs"] if r["network"] == network and r["seed"] == seed]
                self.assertEqual(tuple(r["policy"] for r in trials), fourway.POLICIES)
                for key in ("demand_sha256", "network_sha256", "config_sha256"):
                    self.assertEqual(len({r[key] for r in trials}), 1)
            for policy in fourway.POLICIES:
                trials = [r for r in report["runs"] if r["network"] == network and r["policy"] == policy]
                pooled, = (r for r in report["pooled"] if r["network"] == network and r["policy"] == policy)
                self.assertEqual(fourway._pool(trials), pooled)
                self.assertAlmostEqual(pooled["ssam_per_1000_vehicle_km"],
                                       1000 * sum(r["ssam_conflicts"] for r in trials)
                                       / sum(r["vehicle_km"] for r in trials))
