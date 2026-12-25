"""Check that the bundled interactive examples match their SUMO and SSAM data."""

import csv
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
    def test_public_viewer_links(self):
        readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf8")
        site = "https://ycanns.github.io/AReBIC/"
        self.assertIn(f"[웹 뷰어 열기]({site})", readme)
        self.assertIn(f"[**주행 기록 비교하기**]({site}?demo=va_arebic)", readme)
        self.assertIn(f"[**VA 부분망 비교**]({site}?demo=district_arebic)", readme)

    def test_downloads_match_each_seed_and_first_replay(self):
        records = load("demo.js", "AREBIC_DEMOS")
        for network in ("va", "district"):
            path = Path(__file__).parents[1] / "docs" / f"{network}-trials.csv"
            with path.open(encoding="utf8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 9)
            self.assertEqual({r["network"] for r in rows}, {network})
            for seed in ("1", "2", "3"):
                group = [r for r in rows if r["seed"] == seed]
                self.assertEqual({r["policy"] for r in group}, {"fixed", "optimized", "arebic"})
                for key in ("duration", "step", "scale", "penetration", "requested", "demand_sha256"):
                    self.assertEqual(len({r[key] for r in group}), 1, key)
                self.assertRegex(group[0]["demand_sha256"], r"^[a-f0-9]{64}$")
                if seed == "1":
                    for row in group:
                        suffix = "" if row["policy"] == "fixed" else "_" + row["policy"]
                        summary = records[network + suffix]["summary"]
                        for key in ("demand_sha256", "requested", "total_delay_s",
                                    "vehicle_km", "arrived", "ssam_conflicts", "ssm_conflicts"):
                            self.assertEqual(row[key], str(summary[key]), key)

    def test_page_loads_matching_versions(self):
        docs = Path(__file__).parents[1] / "docs"
        html = (docs / "index.html").read_text(encoding="utf8")
        for asset in ("style.css", "viewer.js", "demo.js", "comparison.js"):
            version = hashlib.sha256((docs / asset).read_bytes()).hexdigest()[:12]
            self.assertIn(f'"{asset}?v={version}"', html, asset)

    def test_replays_and_safety_navigation(self):
        records = load("demo.js", "AREBIC_DEMOS")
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
                self.assertEqual((summary["collisions"], summary["teleports"]), (0, 0))
                self.assertEqual(frames[-1][0:2], [summary["duration"], summary["arrived"]])
                self.assertEqual(len(frames[-1][2]), summary["in_network"])
                self.assertEqual(summary["requested"], 139 if data["network"] == "single"
                                 else (351 if data["network"] == "va" else 262))
                times = [event["time"] for event in events]
                self.assertEqual(times, sorted(times))
                self.assertTrue(0 <= min(times) <= max(times) <= summary["duration"])
                self.assertTrue(all(e["first"] != e["second"] for e in events))

    def test_matched_regional_replays(self):
        records = load("demo.js", "AREBIC_DEMOS")
        for network in ("va", "district"):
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
