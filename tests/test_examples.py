"""Check that the bundled interactive examples match their SUMO and SSAM data."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import unittest
from arebic.va_plans import PLANS, EXTRA_PLANS
from tests.local_tables import table


def load(name, variable):
    script = (Path(__file__).parents[1] / "docs" / name).read_text(encoding="utf8")
    prefix = "window." + variable + "="
    if not script.startswith(prefix) or not script.endswith(";\n"):
        raise ValueError("Invalid example script")
    return json.loads(script[len(prefix):-2])


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hour = load("hour.js", "AREBIC_HOUR")
        cls.regional = {k: {**data["summary"], **data} for k, data in cls.hour["records"].items()}

    def test_public_viewer_links(self):
        readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf8")
        site = "https://ycanns.github.io/AReBIC/"
        self.assertIn(f"[웹 뷰어 열기]({site})", readme)
        self.assertIn(f"[**주행 기록 비교하기**]({site}?demo=va_arebic)", readme)
        self.assertIn(f"[**VA 부분망 비교**]({site}?demo=district_arebic)", readme)

    def test_local_exports_match_each_seed_and_first_replay(self):
        records = self.regional
        collisions = Counter((e["network"], e["seed"], e["policy"])
                             for e in table("collisions.csv"))
        for network in ("va", "district"):
            rows = table(f"{network}-trials.csv")
            plans = table(f"{network}-signals.csv")
            self.assertEqual(len(rows), 9)
            self.assertEqual({p["network"] for p in plans}, {network})
            self.assertEqual({p["seed"] for p in plans}, {"1", "2", "3"})
            self.assertEqual({r["network"] for r in rows}, {network})
            for seed in ("1", "2", "3"):
                group = [r for r in rows if r["seed"] == seed]
                self.assertEqual({r["policy"] for r in group}, {"fixed", "optimized", "arebic"})
                for key in ("duration", "step", "scale", "penetration", "requested", "demand_sha256"):
                    self.assertEqual(len({r[key] for r in group}), 1, key)
                self.assertRegex(group[0]["demand_sha256"], r"^[a-f0-9]{64}$")
                candidates = [r for r in plans if r["seed"] == seed]
                primary = [r for r in candidates if r["plan"] in PLANS]
                extra = () if any(r["feasible"] == "True" for r in primary) else EXTRA_PLANS
                self.assertCountEqual([r["plan"] for r in candidates], PLANS + extra)
                self.assertEqual({r["demand_sha256"] for r in candidates}, {group[0]["demand_sha256"]})
                best = min((r for r in candidates if r["collisions"] == r["teleports"] == "0"),
                           key=lambda r: float(r["total_delay_s"]))
                self.assertEqual([r for r in candidates if r["selected"] == "True"], [best])
                for r in group:
                    self.assertEqual((float(r["duration"]), float(r["step"]), float(r["scale"]),
                                      float(r["penetration"])), (3600, .5, 1., .5))
                    self.assertEqual(int(r["requested"]), int(r["not_departed"]) + int(r["departed"]))
                    self.assertEqual(int(r["departed"]), int(r["in_network"]) + int(r["arrived"]))
                    self.assertEqual(int(r["collisions"]), collisions[network, seed, r["policy"]])
                    self.assertEqual(r["ssm_conflicts"], "")
                    if r["policy"] == "optimized":
                        self.assertEqual(r["regional_plan"], best["plan"])
                        self.assertEqual(r["total_delay_s"], best["total_delay_s"])
                if seed == "1":
                    for row in group:
                        suffix = "" if row["policy"] == "fixed" else "_" + row["policy"]
                        summary = records[network + suffix]["summary"]
                        for key in ("demand_sha256", "requested", "total_delay_s",
                                    "vehicle_km", "arrived", "ssam_conflicts", "collisions", "teleports"):
                            self.assertEqual(row[key], str(summary[key]), key)
            for item in records.values():
                if item["network"] != network:
                    continue
                pooled = item["pooled"]
                runs = [r for r in rows if r["policy"] == item["policy"]]
                for name in ("requested", "in_network", "arrived", "not_departed", "total_delay_s",
                             "vehicle_km", "ssam_conflicts", "collisions", "teleports"):
                    self.assertAlmostEqual(pooled[name], sum(float(r[name]) for r in runs), places=5)

    def test_page_loads_matching_versions(self):
        docs = Path(__file__).parents[1] / "docs"
        html = (docs / "index.html").read_text(encoding="utf8")
        for asset in ("lang.js", "style.css", "viewer.js", "demo.js", "comparison.js", "hour.js", "stream.js", "prior.js",
                      "improved.js", "paired.js", "exits.js", "requests.js", "rse.js", "turns.js",
                      "indicators.js", "traffic.js", "traffic-data.js",
                      "vehicle-events.js", "vehicle-data.js", "vehicle-profile.js", "od-data.js", "od.js",
                      "od-map.js"):
            version = hashlib.sha256((docs / asset).read_bytes()).hexdigest()[:12]
            self.assertIn(f'"{asset}?v={version}"', html, asset)

    def test_fourway_assets_match_shared_language_and_report(self):
        docs = Path(__file__).parents[1] / "docs"
        html = (docs / "fourway.html").read_text(encoding="utf8")
        for asset in ("lang.js", "fourway.css", "fourway.js", "fourway-view.js"):
            version = hashlib.sha256((docs / asset).read_bytes()).hexdigest()[:12]
            self.assertIn(f'"{asset}?v={version}"', html, asset)

    def test_readme_rounds_exposure_rates_only_once(self):
        readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf8").splitlines()
        for key, record in self.regional.items():
            row = record["pooled"]
            network = {"va": "전체망", "district": "부분망"}[record["network"]]
            label = {"fixed": "고정 신호", "optimized": "최적화 신호", "arebic": "AReBIC"}[row["policy"]]
            cells = [network, label]
            cells.extend(format(row[c], ",") for c in ("requested", "not_departed", "in_network", "arrived"))
            cells.extend([format(row["total_delay_s"] / row["requested"], ",.2f"),
                          format(row["ssam_conflicts"], ","),
                          format(1000 * row["ssam_conflicts"] / row["vehicle_km"], ".2f"),
                          str(row["collisions"]), str(row["teleports"])])
            self.assertTrue("| " + " | ".join(cells) + " |" in readme, key)

    def test_replays_and_safety_navigation(self):
        records = load("demo.js", "AREBIC_DEMOS")
        records.update(self.regional)
        self.assertEqual(set(records), {"demo", "half", "unequipped", "fixed",
                                        "optimized", "va", "va_optimized", "va_arebic",
                                        "district", "district_optimized", "district_arebic"})
        for key, data in records.items():
            with self.subTest(key=key):
                summary = data["summary"]
                frames, events = data["frames"], data["conflicts"]
                self.assertEqual(summary["ssam_conflicts"], len(events))
                self.assertEqual(summary["ssam_min_ttc_s"], min(e["ttc"] for e in events))
                self.assertEqual(summary["ssam_min_pet_s"], min(e["pet"] for e in events))
                self.assertEqual(frames[-1][0:2], [summary["duration"], summary["arrived"]])
                if data["network"] == "single":
                    self.assertEqual((summary["collisions"], summary["teleports"]), (0, 0))
                    self.assertEqual(len(frames[-1][2]), summary["in_network"])
                    self.assertEqual(summary["requested"], 139)
                else:
                    self.assertEqual(summary["collisions"], len(data["incidents"]))
                    self.assertEqual(summary["requested"], 17071 if data["network"] == "va" else 6494)
                    self.assertEqual((len(frames), len(data["chunks"]), data["block"]), (7200, 60, 120))
                    self.assertEqual(sum(f[4] for f in frames), summary["ssam_trajectory"]["records"])
                    self.assertEqual(frames[-1][4], summary["in_network"])
                    self.assertEqual([f[0] for f in frames], [i / 2 for i in range(1, 7201)])
                times = [event["time"] for event in events]
                self.assertEqual(times, sorted(times))
                self.assertTrue(0 <= min(times) <= max(times) <= summary["duration"])
                self.assertTrue(all(e["first"] != e["second"] for e in events))

    def test_matched_regional_replays(self):
        records = self.regional
        for network in ("va", "district"):
            geometry = self.hour["maps"][network]
            self.assertEqual({j["id"] for j in geometry["priority"]},
                             {"32", "82", "335"} if network == "va" else set())
            self.assertEqual(len({j["id"] for j in geometry["junctions"]}), 51 if network == "va" else 11)
            self.assertTrue(geometry["markings"]["stops"])
            self.assertTrue(geometry["markings"]["dividers"])
            runs = [r for r in records.values() if r["network"] == network]
            self.assertEqual({r["policy"] for r in runs}, {"fixed", "optimized", "arebic"})
            self.assertEqual(len({r["summary"]["demand_sha256"] for r in runs}), 1)
            for r in runs:
                s = r["summary"]
                self.assertEqual(s["policy"], r["policy"])
                self.assertEqual(bool(s["grants"]), r["policy"] == "arebic")
                self.assertEqual(r["pooled"]["requested"], 3 * s["requested"])
                for row in (s, r["pooled"]):
                    self.assertEqual(row["requested"], row["not_departed"] + row["departed"])
                    self.assertEqual(row["departed"], row["in_network"] + row["arrived"])
                    self.assertEqual(row["ssam_per_1000_vehicle_km"],
                                     round(1000 * row["ssam_conflicts"] / row["vehicle_km"], 3))
                    self.assertEqual(row["delay_per_request_s"],
                                     round(row["total_delay_s"] / row["requested"], 3))
                for incident in r["incidents"]:
                    self.assertNotIn(incident["lane"].split("_")[0], {":32", ":82", ":335"})
                self.assertEqual(set(r["stops"]), {j["id"] for j in geometry["junctions"]})
                for site in r["stops"].values():
                    self.assertEqual(site["entries"], site["stopped"] + site["rolling"])
                    self.assertLessEqual(site["pending_stopped"], site["pending"])
                    self.assertLessEqual(site["last_entry_s"], s["duration"])

    def test_signal_stops_and_playback_use_same_observations(self):
        for network in ("va", "district"):
            records = table(network + "-stops.csv")
            signals = {j["id"] for j in self.hour["maps"][network]["junctions"]}
            self.assertEqual(len(records), len(signals) * 9)
            for trial in table(network + "-trials.csv"):
                policy = trial["policy"]
                rows = [r for r in records if r["seed"] == trial["seed"] and r["policy"] == policy]
                self.assertCountEqual([r["junction"] for r in rows], signals)
                for r in rows:
                    self.assertEqual(r["network"], network)
                    self.assertEqual(r["demand_sha256"], trial["demand_sha256"])
                    self.assertEqual(int(r["entries"]), int(r["stopped"]) + int(r["rolling"]))
                    self.assertLessEqual(int(r["pending_stopped"]), int(r["pending"]))
                    self.assertLessEqual(float(r["last_entry_s"]), float(trial["duration"]))
                    if r["seed"] == "1":
                        key = network if policy == "fixed" else network + "_" + policy
                        item = self.regional[key]["stops"][r["junction"]]
                        self.assertEqual({k: float(r[k]) for k in item}, item)

    def test_priority_sites_have_no_remaining_collisions_in_published_trials(self):
        for event in table("collisions.csv"):
            if event["network"] == "va":
                self.assertNotIn(event["lane"].split("_")[0], {":32", ":82", ":335"})

    def test_prior_incident_clips_are_separate_and_end_at_logged_impact(self):
        clips = load("prior.js", "AREBIC_PRIOR")
        self.assertEqual(set(clips), {"32", "82", "335"})
        for j, seed, t, a, b, va, vb in (
                ("32", 1, 2398., "v389", "v8866", 14.08, 13.93),
                ("82", 1, 1354.5, "v4398", "v1690", 0., 0.),
                ("335", 2, 1662., "v7470", "v7336", 9.87, 2.49)):
            clip = clips[j]
            self.assertEqual((clip["id"], clip["seed"], clip["time"]), (j, seed, t))
            self.assertEqual((clip["first"], clip["second"]), (a, b))
            self.assertTrue(clip["lanes"])
            self.assertEqual([s for s, _ in clip["frames"]], [t - 8 + i / 2 for i in range(17)])
            for _, cars in clip["frames"]:
                poses = {car[0]: car for car in cars}
                self.assertEqual(len(poses), len(cars))
                self.assertTrue({a, b}.issubset(poses))
            self.assertEqual((poses[a][4], poses[b][4]), (va, vb))
            self.assertEqual(poses[a][1:3], [clip["x"], clip["y"]])

    def test_archived_and_current_comparisons_have_identical_demand(self):
        trials = table("va-trials.csv")
        old = table("va-stops-before.csv")
        frozen = table("va-prior-plan.csv")
        self.assertEqual((len(old), len(frozen)), (153, 3))
        for row in frozen:
            self.assertEqual(row["regional_plan"], "demand-8")
            self.assertTrue(row["ssam_conflicts"])
        for seed in ("1", "2", "3"):
            prior = [r for r in old if r["seed"] == seed]
            self.assertEqual(len({r["junction"] for r in prior}), 51)
            self.assertEqual({r["policy"] for r in prior}, {"arebic"})
            self.assertEqual(len([r for r in frozen if r["seed"] == seed]), 1)
            self.assertEqual(len({r["demand_sha256"] for r in trials + old + frozen
                                  if r["seed"] == seed}), 1)

    def test_va_diagnostic_evidence(self):
        rows = table("va-audit.csv")
        self.assertEqual(Counter(r["stage"] for r in rows),
                         {"after": 9, "before": 9, "geometry_only": 1})
        for row in rows:
            if row["stage"] == "geometry_only":
                self.assertFalse(row["ssam_conflicts"])
                continue
            counts = sum(int(row[k]) for k in ("rear_end", "crossing", "lane_change"))
            self.assertEqual(int(row["ssam_conflicts"]), counts)
        for r in table("va-trials.csv"):
            (match,) = (a for a in rows if a["stage"] == "after" and a["seed"] == r["seed"]
                        and a["policy"] == r["policy"])
            for k in ("arrived", "total_delay_s", "vehicle_km", "collisions", "teleports",
                      "ssam_conflicts", "regional_plan", "demand_sha256"):
                self.assertEqual(match[k], r[k])
            if r["policy"] == "arebic":
                for signal in ("228", "229"):
                    self.assertGreaterEqual(float(match[f"last_grant_{signal}_s"]), 3596)

    def test_time_and_conflict_tradeoff(self):
        comparison = load("comparison.js", "AREBIC_COMPARISON")
        rows = comparison["rows"]
        self.assertEqual(len(rows), 15)
        self.assertEqual(comparison["best"], rows[0]["candidate"])
        self.assertEqual(min(r["system_time_s"] for r in rows if r["feasible"]),
                         rows[0]["system_time_s"])
        self.assertIn(1, comparison["pareto_candidates"])
        self.assertIn(comparison["best"], comparison["pareto_candidates"])
        for r in rows:
            self.assertEqual(r["cycle_s"], sum(r["greens"]) + 20)
