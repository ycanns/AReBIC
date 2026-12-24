"""Check that the bundled interactive examples match their SUMO and SSAM data."""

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
    def test_page_loads_matching_versions(self):
        docs = Path(__file__).parents[1] / "docs"
        html = (docs / "index.html").read_text(encoding="utf8")
        for asset in ("style.css", "viewer.js", "demo.js", "comparison.js"):
            version = hashlib.sha256((docs / asset).read_bytes()).hexdigest()[:12]
            self.assertIn(f'"{asset}?v={version}"', html, asset)

    def test_replays_and_safety_navigation(self):
        records = load("demo.js", "AREBIC_DEMOS")
        self.assertEqual(set(records), {"demo", "half", "unequipped", "fixed",
                                        "optimized", "va", "district"})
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
                                 else (351 if key == "va" else 262))
                times = [event["time"] for event in events]
                self.assertEqual(times, sorted(times))
                self.assertTrue(0 <= min(times) <= max(times) <= summary["duration"])
                self.assertTrue(all(e["first"] != e["second"] for e in events))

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
