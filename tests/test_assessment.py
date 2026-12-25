import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic.assessment import (_read_conflicts, check_ssam, replay_conflicts,
                               ssam_options, summarize_ssam)
from arebic.scenario import build_scenario


def _binary(name):
    return shutil.which(name, path=str(Path(sys.executable).parent)) or shutil.which(name)


LISTING = """Summary Statistics
Stats,TTC,PET,ConflictType,
Min,0,0,0,

Conflict Listing,3
Time (min TTC), ConflictType, FristVID,SecondVID,TTC,PET
0.5,rear end,2,4,1.1,3.5
5.0,crossing,6,7,1.3,2.0
6.5,rear end,7,4,0.6,4.0
"""


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.report = self.directory / "ssam.csv"

    def test_replay_joins_vehicle_ids_and_uses_end_of_step(self):
        self.assertEqual(replay_conflicts(self.directory, .5), [])
        self.report.write_text(
            "Conflict Listing,1\nTime (min TTC),X (min PET), Y (min PET), ConflictType, "
            "FristVID,SecondVID,TTC,PET\n63.5,279.94,312.47,rear end,17,35,1.4,4.0\n")
        (self.directory / "vehicles.ids.json").write_text(
            json.dumps({"vehicles": {"17": "v16", "35": "v34"}}))
        self.assertEqual(replay_conflicts(self.directory, .5),
                         [dict(time=64, x=279.94, y=312.47, type="rear end", ttc=1.4,
                               pet=4.0, first="v16", second="v34")])

    def test_console_configuration(self):
        with patch.dict(os.environ, SSAM_BIN=sys.executable):
            self.assertEqual(check_ssam(), Path(sys.executable).resolve())
        invalid = self.directory / "not-executable"
        with patch.dict(os.environ, SSAM_BIN=str(invalid)):
            for exists in (False, True):
                if exists:
                    invalid.touch()
                with self.assertRaisesRegex(RuntimeError, "python -m arebic.build_ssam"):
                    check_ssam()

    def test_reject_ambiguous_fcd(self):
        for compressed in (True, False):
            with self.subTest(compressed=compressed):
                stale = self.directory / ("fcd.xml" if compressed else "fcd.xml.gz")
                stale.touch()
                with self.assertRaisesRegex(ValueError, "stale"):
                    ssam_options(self.directory, compressed=compressed)
                stale.unlink()

    def test_event_minima_and_type_counts(self):
        self.report.write_text(LISTING, encoding="utf-8")
        metrics = _read_conflicts(self.report)
        self.assertEqual(metrics, {"ssam_conflicts": 3, "ssam_min_ttc_s": 0.6,
                                   "ssam_min_pet_s": 2.0,
                                   "ssam_by_type": {"rear end": 2, "crossing": 1}})
        for content in ("", LISTING.replace("Listing,3", "Listing,4"),
                        LISTING.replace("1.3", "NaN"), LISTING.replace("0.6,4.0", "0.6")):
            with self.subTest(content=content), self.assertRaises(ValueError):
                self.report.write_text(content, encoding="utf-8")
                _read_conflicts(self.report)

    @patch("arebic.assessment.check_ssam", return_value=Path("console"))
    @patch("arebic.assessment.subprocess.run")
    def test_empty_output_requires_confirmation_and_removes_stale_csv(self, run, check):
        (self.directory / "network.net.xml").write_text(
            '<net><location convBoundary="0,0,10,10"/></net>', encoding="utf-8")
        (self.directory / "fcd.xml").write_text(
            '<fcd-export><timestep time="0"/></fcd-export>', encoding="utf-8")
        for message in ("Analysis error.  Aborting analysis.\n", "Analysis complete.\n",
                        "No conflicts to export to a .csv file.\n"):
            self.report.write_text(LISTING, encoding="utf-8")
            run.return_value = subprocess.CompletedProcess([], 0, message)
            with self.assertRaises(RuntimeError):
                summarize_ssam(self.directory)
            self.assertFalse(self.report.exists())
        run.return_value = subprocess.CompletedProcess(
            [], 0, "Analysis complete.\nNo conflicts to export to a .csv file.\n")
        result = summarize_ssam(self.directory)
        self.assertEqual(result["ssam_conflicts"], 0)
        self.assertEqual(result["ssam_by_type"], {})
        self.assertIsNone(result["ssam_min_ttc_s"])
        self.assertIsNone(result["ssam_min_pet_s"])
        self.assertEqual(run.call_args.args[0][1:], ["trjfiles=vehicles.trj", "csvfile=ssam.csv",
                                                    "ttc=1.5", "pet=5.0"])
        self.assertEqual(run.call_args.kwargs["cwd"], self.directory.resolve())
        json.dumps(result, allow_nan=False)

    @unittest.skipUnless(_binary("netconvert") and _binary("sumo"), "SUMO tools unavailable")
    def test_compact_fcd_produces_identical_ssam_events(self):
        try:
            check_ssam()
        except RuntimeError as error:
            self.skipTest(str(error))
        results = []
        for compact in (False, True):
            folder = self.directory / ("compact" if compact else "plain")
            config = build_scenario(folder, 120, 1, 1., netconvert=_binary("netconvert"))
            subprocess.run([_binary("sumo"), "-c", str(config), "--no-step-log",
                            *ssam_options(folder, compressed=compact)], check=True, timeout=30)
            stats = summarize_ssam(folder, retain_trajectory=not compact)
            self.assertEqual((folder / "vehicles.trj").exists(), not compact)
            self.assertEqual((folder / "fcd.xml.gz").exists(), compact)
            results.append((stats, replay_conflicts(folder, .5),
                            (folder / "vehicles.ids.json").read_bytes()))
        self.assertEqual(results[0], results[1])

    @unittest.skipUnless(_binary("netconvert") and _binary("sumo"), "SUMO tools unavailable")
    def test_fixed_sumo_run_and_official_ssam(self):
        try:
            check_ssam()
        except RuntimeError as error:
            self.skipTest(str(error))
        for scale in (1.0, 0.0):
            config = build_scenario(self.directory, 120, 1, scale, netconvert=_binary("netconvert"))
            subprocess.run([_binary("sumo"), "-c", str(config), "--no-step-log",
                            *ssam_options(self.directory)], check=True, timeout=30)
            result = summarize_ssam(self.directory)
            self.assertEqual(result["ssam_trajectory"]["timesteps"], 240)
            self.assertEqual(sum(result["ssam_by_type"].values()), result["ssam_conflicts"])
            if scale:
                self.assertGreater(result["ssam_conflicts"], 0)
                self.assertLessEqual(result["ssam_min_ttc_s"], 1.5)
                self.assertLessEqual(result["ssam_min_pet_s"], 5.0)
                self.assertTrue(self.report.is_file())
            else:
                self.assertEqual(result["ssam_conflicts"], 0)
                self.assertIsNone(result["ssam_min_ttc_s"])
                self.assertIsNone(result["ssam_min_pet_s"])
                self.assertFalse(self.report.exists())
