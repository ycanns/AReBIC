"""Cross-check controller pairing, pooled exposure and actual playback samples."""
from pathlib import Path
import unittest

from arebic import exits, hourly
from tests.local_tables import table


class ExitStudyTests(unittest.TestCase):
    def test_mean_weights_arrivals_and_zero_visits(self):
        blank = dict.fromkeys(exits.TOTALS + exits.PEAKS, 0)
        empty = exits._combine({}, [blank])
        self.assertIsNone(empty["v76_mean_passage_s"])
        self.assertIsNone(empty["v76_stop_pct"])
        combined = exits._combine({}, [dict(blank, v76_entries=1, v76_passed=1,
                                            v76_passage_s=1, v76_max_queue_vehicles=1),
                                      dict(blank, v76_entries=4, v76_passed=3, v76_passage_s=9,
                                           v76_max_queue_vehicles=2, v76_stopped_visits=2)])
        self.assertEqual(combined["v76_mean_passage_s"], 2.5)
        self.assertEqual(combined["v76_stop_pct"], 40)
        self.assertEqual(combined["v76_max_queue_vehicles"], 2)

    def test_bad_exposure_or_history_rejected(self):
        row = dict(network="va", seed=1, policy="improved", guard67="queue", step=.5, duration=1.,
                   demand_sha256="D", network_sha256="N", j67_rear_end_30m=0,
                   crossing=0, collisions=0)
        obs = dict(row, **dict.fromkeys(exits.TOTALS + exits.PEAKS, 0))
        history = [[0, 0], [0, 0]]
        exits._validate(row, obs, history, history)
        for kw in (dict(guard67="warning"), dict(network_sha256="Y"), dict(v76_entries=1),
                   dict(j302_collisions=1), dict(v76_max_stopped_vehicles=1),
                   dict(v76_queue_s=.5), dict(v76_rear_end_30m=1)):
            with self.assertRaises(ValueError):
                exits._validate(row, dict(obs, **kw), history, history)

    def test_local_export_matches_public_controllers(self):
        docs = Path(__file__).parents[1] / "docs"
        public = hourly.manifest(docs, "exits.js", "AREBIC_EXITS")["rows"]
        exported = table("exits.csv")
        self.assertEqual(len(public), len(exported))
        for row, values in zip(public, exported):
            self.assertEqual(values, {k: "" if v is None else str(v) for k, v in row.items()
                                      if k not in ("q76", "slow76")})

    def test_public_controllers_on_matched_inputs(self):
        docs = Path(__file__).parents[1] / "docs"
        public = hourly.manifest(docs, "exits.js", "AREBIC_EXITS")["rows"]
        paired = hourly.manifest(docs, "paired.js", "AREBIC_PAIRED")["rows"]
        self.assertEqual(len(public), 24)
        lookup = {(r["network"], r["seed"], r["variant"]): r for r in public}
        self.assertEqual(len(lookup), len(public))
        for n in ("va", "district"):
            for seed in (1, 2, 3, "pooled"):
                group = [lookup[n, seed, v] for v in exits.MODES]
                for field in ("demand_sha256", "network_sha256", "requested", "step", "duration"):
                    self.assertEqual(len({row[field] for row in group}), 1)
                for row in group:
                    self.assertEqual(row["guard67"], exits.MODES[row["variant"]])
                    self.assertEqual(row["v76_entries"], row["v76_passed"] + row["v76_pending"]
                                     + row["v76_interrupted"])
                    self.assertEqual(row["j102_entries"], row["j102_stopped"] + row["j102_rolling"])
                    self.assertLessEqual(row["j302_collisions"], row["collisions"])
                    if seed == 1:
                        self.assertEqual(len(row["q76"]), 7200)
                        self.assertEqual(sum(map(sum, row["q76"])) / 2, row["v76_stopped_s"])
                        self.assertEqual(len(row["slow76"]), 7200)
                        self.assertEqual(sum(max(x) >= 2 for x in row["slow76"]) / 2,
                                         row["v76_queue_s"])
                    else:
                        self.assertNotIn("q76", row)
                        self.assertNotIn("slow76", row)
                    if seed == "pooled":
                        source = [lookup[n, s, row["variant"]] for s in (1, 2, 3)]
                        for field in (*exits.TOTALS, "j102_entries", "j102_stopped"):
                            self.assertEqual(row[field], sum(v[field] for v in source))
                        for field in exits.PEAKS:
                            self.assertEqual(row[field], max(v[field] for v in source))
                        self.assertAlmostEqual(row["v76_mean_passage_s"],
                                               row["v76_passage_s"] / row["v76_passed"])
        for r in paired:
            name = "baseline" if r["policy"] == "arebic" else "improved"
            measured = lookup[r["network"], r["seed"], name]
            self.assertEqual({k: measured[k] for k in r}, r)
