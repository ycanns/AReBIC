"""The repository's Pages directory contains viewer assets, not audit exports."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic import exits, fourway, lane_audit, paired, public_tables, stops, variants


class PublicTablesTests(unittest.TestCase):
    def test_public_pages_offer_no_standalone_exports(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        for name in ("index.html", "fourway.html", "viewer.js", "fourway-view.js"):
            text = (docs / name).read_text(encoding="utf8")
            self.assertNotRegex(text, r"(?i)\bdownload\b|createObjectURL|\.csv\b|67-variants\.js")
        for name in ("README.md", "README.en.md", "MODEL.md", "AGENTS.md", "VA302.md"):
            text = (docs.parent / name).read_text(encoding="utf8")
            self.assertNotRegex(text, r"(?i)\]\([^)]*\.(?:csv|zip|json)\b")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.docs = self.root / "docs"
        self.tables = self.root / "runs" / "public-tables"
        override = patch.object(public_tables, "ROOT", self.root)
        override.start()
        self.addCleanup(override.stop)

    def test_only_viewer_scripts_reach_pages(self):
        summary = dict(network="district", seed=1, policy="arebic", demand_sha256="d",
                       network_sha256="a", rear_30m=0, j299_minor_passed=1,
                       incoming_30m=0, internal_30m=0, outgoing_30m=0)
        row = dict(summary, variant="baseline", j67_rear_end_30m=0, collisions=0)
        fourway.publish({"runs": [row]}, self.docs)
        paired.publish({"rows": [row]}, [summary], self.docs, write_json=True)
        exits.export(self.docs, [dict(row, seed="pooled")], {}, [])
        variants.export(self.docs, [row], [("baseline", (summary, []))], [])
        self.assertEqual({p.name for p in self.docs.iterdir()},
                         {"fourway.js", "paired.js", "exits.js"})
        for name in ("fourway.csv", "paired.csv", "paired-stops.csv", "paired.json",
                     "exit-collisions.csv", "exits.csv", "67-variants.js", "67-variants.csv"):
            self.assertTrue((self.tables / name).is_file(), name)

    def test_hourly_and_upgraded_staging_leaves_tracks_alone(self):
        self.docs.mkdir()
        stage = self.root / "stage"
        (stage / "tracks").mkdir(parents=True)
        for scripts, table in [(("hour.js",), "va-trials.csv"),
                               (("paired.js", "improved.js"), "paired-collisions.csv")]:
            for name in (*scripts, table):
                (stage / name).write_text(name)
            public_tables.publish_files(stage, self.docs, *scripts)
            for name in scripts:
                self.assertEqual((self.docs / name).read_text(), name)
            self.assertEqual((self.tables / table).read_text(), table)
        self.assertTrue((stage / "tracks").is_dir())
        self.assertFalse(list(self.docs.glob("*.csv")))

    def test_exact_destination_only(self):
        other = self.root / "elsewhere" / "docs"
        fourway.publish({"runs": [{"seed": 1}]}, other)
        self.assertEqual({p.name for p in other.iterdir()}, {"fourway.csv", "fourway.js"})
        self.assertFalse(self.tables.exists())
        self.docs.mkdir()
        alias = self.docs / ".." / "docs"
        stops.save([{"seed": 1}], alias / "stops.csv")
        lane_audit.save([(dict(network="va", seed=1, policy="arebic"), [])], alias)
        self.assertFalse(list(self.docs.iterdir()))
        self.assertEqual({p.name for p in self.tables.iterdir()},
                         {"67-lanes.csv", "67-rear.csv", "stops.csv"})

    def test_aborted_export_leaves_existing_assets_in_place(self):
        self.docs.mkdir()
        script = self.docs / "paired.js"
        script.write_text("existing")
        with self.assertRaises(ValueError):
            with public_tables.staged_export(self.docs, script.name) as stage:
                self.assertEqual(stage.parent, self.tables)
                (stage / script.name).write_text("incomplete")
                (stage / "paired.csv").write_text("incomplete")
                raise ValueError("cancelled")
        self.assertEqual(script.read_text(), "existing")
        self.assertFalse(list(self.tables.iterdir()))
