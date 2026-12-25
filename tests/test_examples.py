"""Check that the bundled interactive examples match their SUMO and SSAM data."""

import csv
from collections import Counter
import hashlib
import json
from pathlib import Path
import unittest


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

    def table(self, name):
        with (Path(__file__).parents[1] / "docs" / name).open(encoding="utf8", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_public_viewer_links(self):
        readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf8")
        site = "https://ycanns.github.io/AReBIC/"
        self.assertIn(f"[웹 뷰어 열기]({site})", readme)
        self.assertIn(f"[**주행 기록 비교하기**]({site}?demo=va_arebic)", readme)
        self.assertIn(f"[**VA 부분망 비교**]({site}?demo=district_arebic)", readme)

    def test_downloads_match_each_seed_and_first_replay(self):
        records = self.regional
        collisions = Counter((e["network"], e["seed"], e["policy"])
                             for e in self.table("collisions.csv"))
        for network in ("va", "district"):
            rows = self.table(f"{network}-trials.csv")
            plans = self.table(f"{network}-signals.csv")
            self.assertEqual(len(rows), 9)
            self.assertEqual(len(plans), 18)
            self.assertEqual({r["network"] for r in rows}, {network})
            for seed in ("1", "2", "3"):
                group = [r for r in rows if r["seed"] == seed]
                self.assertEqual({r["policy"] for r in group}, {"fixed", "optimized", "arebic"})
                for key in ("duration", "step", "scale", "penetration", "requested", "demand_sha256"):
                    self.assertEqual(len({r[key] for r in group}), 1, key)
                self.assertRegex(group[0]["demand_sha256"], r"^[a-f0-9]{64}$")
                candidates = [r for r in plans if r["seed"] == seed]
                self.assertEqual(len({r["plan"] for r in candidates}), 6)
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
                self.assertEqual(pooled["ssam_per_1000_vehicle_km"],
                                 round(pooled["ssam_conflicts"] * 1000 / pooled["vehicle_km"], 3))
                self.assertEqual(pooled["delay_per_request_s"],
                                 round(pooled["total_delay_s"] / pooled["requested"], 3))

    def test_page_loads_matching_versions(self):
        docs = Path(__file__).parents[1] / "docs"
        html = (docs / "index.html").read_text(encoding="utf8")
        for asset in ("style.css", "viewer.js", "demo.js", "comparison.js", "hour.js", "stream.js"):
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
                self.assertEqual(s["ssam_per_1000_vehicle_km"],
                                 round(1000 * len(r["conflicts"]) / s["vehicle_km"], 3))
                self.assertEqual(s["delay_per_request_s"], round(s["total_delay_s"] / s["requested"], 3))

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
