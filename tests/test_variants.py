"""Validate four controller variants and independently counted lane changes."""

from collections import Counter
import csv
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic import hourly, variants


class VariantTests(unittest.TestCase):
    def test_collision_frames_leave_missing_teleported_vehicle_out(self):
        event = dict(time=3., lane=":302_0_0", first="a", second="b", type="side")
        with TemporaryDirectory() as folder, patch("arebic.hourly.incidents", return_value=[event]):
            trial = Path(folder)
            (trial / "sumo.log").write_text(
                "Warning: Teleporting vehicle 'a'; side collision with vehicle 'b', "
                "lane=':302_0_0', gap=-1.00, time=3.00, stage=laneChange.\n")
            with gzip.open(trial / "fcd.xml.gz", "wt") as f:
                f.write("<fcd-export>")
                for i in range(12):
                    f.write(f'<timestep time="{i * .5}">')
                    for vid in ("abc" if i < 6 else "bc"):
                        f.write(f'<vehicle id="{vid}" lane=":302_0_0" x="1" y="2" '
                                'speed="0" acceleration="0"/>')
                    f.write("</timestep>")
                f.write("</fcd-export>")
            rows = variants.incident_frames([(trial, "va", 3, "warning")])
            self.assertEqual(Counter(r["vehicle"] for r in rows), {"a": 4, "b": 9})
            self.assertEqual({r["stage"] for r in rows}, {"laneChange"})
            self.assertTrue(all(r["junction"] == "302" and abs(r["relative_time_s"]) <= 2 for r in rows))

    def test_incorrect_guard_or_network_not_published(self):
        with patch("arebic.variants.paired.analyze", return_value=(
                {"rows": [dict(policy="improved", guard67="warning")]}, [])):
            with self.assertRaises(ValueError):
                variants.compare(dict(baseline=1, off=2))
        with TemporaryDirectory() as folder:
            summary = dict(network="district", seed=1, policy="arebic", demand_sha256="d",
                           network_sha256="a", rear_30m=0)
            row = dict(summary, variant="baseline", j67_rear_end_30m=0, collisions=0)
            audited = [("baseline", (summary, []))]
            for invalid in (dict(network_sha256="b"), dict(collisions=1), dict(j67_rear_end_30m=1)):
                with self.assertRaises(ValueError):
                    variants.export(Path(folder), [dict(row, **invalid)], audited, [])
            with self.assertRaises(ValueError):
                variants.export(Path(folder), [row], [], [])
            self.assertFalse(list(Path(folder).iterdir()))
            variants.export(Path(folder), [row], audited, [])
            self.assertEqual(len(list(Path(folder).glob("*.csv"))), 4)

    def test_all_published_seeds_and_exposure_denominators(self):
        def read(name):
            file = Path(__file__).parents[1] / "docs" / name
            with file.open(encoding="utf8", newline="") as f:
                return list(csv.DictReader(f))

        def key(row):
            return row["network"], row["seed"], row["variant"]

        rows = read("67-variants.csv")
        self.assertEqual(len(rows), 32)
        groups = {key(row): row for row in rows}
        self.assertEqual(len(groups), len(rows))
        rear = Counter(map(key, read("67-rear.csv")))
        crash = Counter(map(key, read("67-variant-collisions.csv")))
        lanes = {key(row): row for row in read("67-lanes.csv")}
        self.assertEqual(len(lanes), 24)
        public = hourly.manifest(Path(__file__).parents[1] / "docs",
                                 "67-variants.js", "AREBIC_VARIANTS")
        display = {(row["network"], str(row["seed"]), row["variant"]): row for row in public}
        self.assertEqual(len(public), len(groups))
        self.assertEqual(display.keys(), groups.keys())
        for network in ("va", "district"):
            for seed in ("1", "2", "3", "pooled"):
                subset = [groups[network, seed, v] for v in ("baseline", "off", "lanes", "warning")]
                for field in ("demand_sha256", "network_sha256", "requested", "duration", "step"):
                    self.assertEqual(len({row[field] for row in subset}), 1, field)
                for row in subset:
                    k = key(row)
                    visible = display[k]
                    for field, value in row.items():
                        self.assertEqual(value, "" if visible[field] is None else str(visible[field]), field)
                    observations = [lanes[network, s, row["variant"]] for s in
                                    (("1", "2", "3") if seed == "pooled" else (seed,))]
                    self.assertEqual(visible["changes"], sum(
                        int(obs[field]) for obs in observations
                        for field in ("incoming_30m", "internal_30m", "outgoing_30m")))
                    for field in ("j299_major_passed", "j299_minor_passed",
                                  "j299_major_stopped_s", "j299_minor_stopped_s"):
                        self.assertEqual(visible[field], sum(float(obs[field]) for obs in observations))
                    count = int(row["j67_rear_end_30m"])
                    self.assertAlmostEqual(count * 1000 / int(row["j67_entries"]),
                                           float(row["j67_rear_end_30m_per_1000_entries"]))
                    if seed != "pooled":
                        self.assertEqual(int(lanes[k]["rear_30m"]), count)
                        self.assertEqual(lanes[k]["network_sha256"], row["network_sha256"])
                        self.assertEqual(lanes[k]["demand_sha256"], row["demand_sha256"])
                        self.assertEqual(count, rear[k])
                        self.assertEqual(int(row["collisions"]), crash[k])
                    else:
                        for field in ("j67_rear_end_30m", "j67_entries", "j299_crossing", "collisions"):
                            self.assertEqual(int(row[field]), sum(
                                int(groups[network, s, row["variant"]][field]) for s in ("1", "2", "3")))
        for row in read("paired.csv"):
            variant = "baseline" if row["policy"] == "arebic" else "warning"
            self.assertEqual(dict(row, variant=variant), groups[row["network"], row["seed"], variant])
