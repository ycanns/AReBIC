import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic.safety import ssm_options, summarize_safety
from arebic.scenario import build_scenario


def _binary(name):
    return shutil.which(name, path=str(Path(sys.executable).parent)) or shutil.which(name)


class SafetyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def rows(self):
        with (self.directory / "ssm.csv").open(newline="", encoding="utf8") as stream:
            return list(csv.DictReader(stream))

    def test_reversed_and_repeated_encounters(self):
        (self.directory / "ssm.xml").write_text("""
        <SSMLog>
            <conflict ego="b" foe="a" begin="10" end="11">
                <PET value="2.2"/>
            </conflict>
            <conflict ego="a" foe="b" begin="3" end="6">
                <minTTC value="1.0"/><PET value="NA"/><maxDRAC value="4.0"/>
            </conflict>
            <conflict ego="b" foe="a" begin="1" end="5">
                <minTTC value="1.2"/><PET value="3.5"/><maxDRAC value="5.0"/>
            </conflict>
            <conflict ego="b" foe="c" begin="1.5" end="6">
                <minTTC value="0"/><maxDRAC value="inf"/>
            </conflict>
            <conflict ego="x" foe="y" begin="1" end="4">
                <minTTC value="NA"/><PET value="NaN"/>
            </conflict>
        </SSMLog>
        """, encoding="utf8")
        result = summarize_safety(self.directory)
        self.assertEqual(result["ssm_conflicts"], 3)
        self.assertEqual(result["ssm_reports"], 4)
        self.assertEqual(result["ssm_min_ttc_s"], 0)
        self.assertEqual(result["ssm_min_pet_s"], 2.2)
        self.assertEqual(result["ssm_max_drac_m_s2"], 5.0)
        first, second, last = self.rows()
        self.assertEqual((first["vehicle_a"], first["vehicle_b"]), ("a", "b"))
        self.assertEqual((first["begin_s"], first["end_s"], first["reports"]),
                         ("1.0", "6.0", "2"))
        self.assertEqual((first["min_ttc_s"], first["min_pet_s"]), ("1.0", "3.5"))
        self.assertEqual(second["max_drac_m_s2"], "")
        self.assertEqual(last["min_ttc_s"], "")
        json.dumps(result, allow_nan=False)

    def test_empty_demand_and_missing_output(self):
        with self.assertRaises(FileNotFoundError):
            summarize_safety(self.directory)
        (self.directory / "demand.rou.xml").write_text("<routes/>", encoding="utf8")
        result = summarize_safety(self.directory)
        self.assertEqual(result["ssm_conflicts"], 0)
        self.assertIsNone(result["ssm_min_ttc_s"])
        self.assertIsNone(result["ssm_min_pet_s"])
        self.assertIsNone(result["ssm_max_drac_m_s2"])
        self.assertEqual(self.rows(), [])

    @unittest.skipUnless(_binary("netconvert") and _binary("sumo"), "SUMO tools unavailable")
    def test_all_vehicles_observed_without_changing_trips(self):
        config = build_scenario(self.directory, 120, 1, netconvert=_binary("netconvert"),
                                penetration=0.0)
        trips = self.directory / "tripinfo.xml"

        def run_fixed(options):
            subprocess.run([_binary("sumo"), "-c", str(config), "--no-step-log",
                            "--tripinfo-output", str(trips), *options],
                           check=True, capture_output=True, text=True, timeout=30)
            return [{k: v for k, v in trip.attrib.items() if k != "devices"}
                    for trip in ET.parse(trips).findall("tripinfo")]

        baseline = run_fixed([])
        self.assertTrue(baseline)
        self.assertEqual(run_fixed(ssm_options(self.directory)), baseline)
        result = summarize_safety(self.directory)
        self.assertGreater(result["ssm_conflicts"], 0)
        self.assertEqual(len(self.rows()), result["ssm_conflicts"])
        self.assertGreater(result["ssm_reports"], result["ssm_conflicts"])
