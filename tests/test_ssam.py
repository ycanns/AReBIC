import csv
import gzip
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from arebic.ssam import export_trj


CONSOLE = Path(__file__).resolve().parents[1] / "build" / "arebic-ssam"
NETWORK = """<net>
  <location convBoundary="-0.2,0.0,100.2,200.0"/>
  <edge id="E_in"><lane id="E_in_2" index="2"/></edge>
  <edge id=":J_4" function="internal"><lane id=":J_4_0" index="0"/></edge>
</net>"""
FCD = """<fcd-export>
  <timestep time="0"/>
  <timestep time="0.5">
    <vehicle id="car.5" lane="E_in_2" x="40" y="30" angle="270" speed="10" acceleration="-0.25"/>
  </timestep>
  <timestep time="1.0">
    <vehicle id="car.5" lane=":J_4_0" x="35" y="30" angle="270" speed="9"/>
    <vehicle id="v0" lane="E_in_2" x="80" y="50" angle="0" speed="12"/>
  </timestep>
  <timestep time="1.5">
    <vehicle id="car.5" lane=":J_4_0" x="31" y="30" angle="270" speed="8" acceleration="-1.8"/>
  </timestep>
</fcd-export>"""


class SSAMExportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        folder = Path(directory.name)
        self.network = folder / "network.net.xml"
        self.network.write_text(NETWORK, encoding="utf-8")
        self.fcd = folder / "fcd.xml"
        self.fcd.write_text(FCD, encoding="utf-8")
        self.trj = folder / "test.trj"

    def test_ssam_3_records_and_reversible_ids(self):
        result = export_trj(self.fcd, self.network, self.trj)
        self.assertEqual(result, {"timesteps": 4, "vehicles": 2, "records": 4, "links": 2})
        lookup = json.loads(self.trj.with_suffix(".ids.json").read_text(encoding="utf-8"))
        self.assertEqual(lookup, {"vehicles": {"1": "car.5", "2": "v0"},
                                  "links": {"1": "E_in", "2": ":J_4"}})
        data = self.trj.read_bytes()
        self.assertEqual(len(data), 29 + 4 * 5 + 4 * 50)
        self.assertEqual(data[:7], b"\x00L\x00\x00\x40\x40\x01")
        self.assertEqual(struct.unpack_from("<BBf4i", data, 7), (1, 1, 1, -24, -23, 124, 223))
        self.assertEqual(struct.unpack_from("<BfBf", data, 29), (2, 0, 2, 0.5))
        for offset, expected in (
            (39, (3, 1, 1, 2, 40, 30, 44.76, 30, 4.76, 1.5, 10, -0.25, 0, 0)),
            (94, (3, 1, 2, 0, 35, 30, 39.76, 30, 4.76, 1.5, 9, -2, 0, 0)),
            (144, (3, 2, 1, 2, 80, 50, 80, 45.24, 4.76, 1.5, 12, 0, 0, 0)),
            (199, (3, 1, 2, 0, 31, 30, 35.76, 30, 4.76, 1.5, 8, -1.8, 0, 0)),
        ):
            actual = struct.unpack_from("<BiiB10f", data, offset)
            for value, target in zip(actual, expected):
                self.assertAlmostEqual(value, target, places=5)

    def test_gzipped_fcd_matches_reference_with_or_without_accelerator(self):
        # Include an unaffected ID after a gap and a non-cardinal heading.
        fcd = FCD.replace('angle="270"', 'angle="123.45"').replace(
            '<timestep time="0"/>',
            '<timestep time="0"><vehicle id="v0" lane="E_in_2" x="8" y="13" '
            'angle="11.2" speed="0.35"/></timestep>')
        self.fcd.write_text(fcd, encoding="utf8")
        compressed = self.fcd.with_suffix(".xml.gz")
        compressed.write_bytes(gzip.compress(self.fcd.read_bytes()))
        reference = export_trj(self.fcd, self.network, self.trj)
        def compare():
            output = self.trj.with_name("compressed.trj")
            self.assertEqual(export_trj(compressed, self.network, output), reference)
            self.assertEqual(output.read_bytes(), self.trj.read_bytes())
            self.assertEqual(output.with_suffix(".ids.json").read_bytes(),
                             self.trj.with_suffix(".ids.json").read_bytes())
        compare()
        with patch("arebic.ssam._CONVERTER", self.trj.parent / "missing"):
            compare()

    def test_invalid_compressed_input_preserves_export(self):
        path = self.fcd.with_suffix(".xml.gz")
        self.trj.write_bytes(b"previous")
        for content in (gzip.compress(FCD.encode())[:-3],
                        gzip.compress(FCD.replace('id="v0"', 'id="car.5"').encode()),
                        gzip.compress(FCD.replace('x="80"', 'x="nan"').encode())):
            path.write_bytes(content)
            with self.assertRaises((ValueError, EOFError, gzip.BadGzipFile)):
                export_trj(path, self.network, self.trj)
            self.assertEqual(self.trj.read_bytes(), b"previous")

    def test_offset_lanes_and_projected_vehicle_footprints(self):
        net = NETWORK.replace("<location ", '<location netOffset="4000,8000" ')
        net = net.replace('index="2"', 'index="2" width="5" shape="-12,-18,0 116,215,0"')
        self.network.write_text(net, encoding="utf-8")
        fcd = FCD.replace('x="80" y="50"', 'x="116" y="215"')
        self.fcd.write_text(fcd, encoding="utf-8")
        export_trj(self.fcd, self.network, self.trj)
        # 2.5 m half-lane + 4.82 m to the rear corner + 1.5 s at 12 m/s.
        bounds = struct.unpack_from("<4i", self.trj.read_bytes(), 13)
        self.assertEqual(bounds, (-38, -44, 142, 241))

    def test_region_exceeding_native_zone_limit(self):
        net = NETWORK.replace("100.2,200.0", "50000,50000")
        self.network.write_text(net, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "5,575,680 zones"):
            export_trj(self.fcd, self.network, self.trj)
        self.assertFalse(self.trj.exists())

    def test_invalid_input_does_not_replace_a_previous_export(self):
        self.trj.write_bytes(b"previous")
        for invalid in (
            "<fcd-export/>",
            FCD.replace('time="1.5"', 'time="1.0"'),
            FCD.replace('id="v0"', 'id="car.5"'),
            FCD.replace('x="80"', 'x="nan"'),
            FCD.replace('x="80"', 'x="200"'),
            FCD.replace("E_in_2", "missing"),
        ):
            with self.subTest(invalid=invalid):
                self.fcd.write_text(invalid, encoding="utf-8")
                with self.assertRaises(ValueError):
                    export_trj(self.fcd, self.network, self.trj)
                self.assertEqual(self.trj.read_bytes(), b"previous")
                self.assertFalse(self.trj.with_suffix(".ids.json").exists())

    @unittest.skipUnless(CONSOLE.is_file(), "Build the optional USDOT SSAM console first")
    def test_official_console_reads_coordinates_and_acceleration(self):
        export_trj(self.fcd, self.network, self.trj)
        subprocess.run([str(CONSOLE), "trjfiles=test.trj", "csvfile=events.csv", "-dat"],
                       cwd=self.trj.parent, capture_output=True, check=True, timeout=30)
        with (self.trj.parent / "test_dat.csv").open(encoding="utf-8") as stream:
            rows = [row for row in csv.reader(stream) if len(row) == 15 and row[0] != "Timestep"]
        self.assertEqual(len(rows), 4)
        self.assertEqual(list(map(float, rows[1][:-1])),
                         [1, 1, 2, 0, 35, 30, 39.76, 30, 4.76, 1.5, 9, -2, 0, 0])
        self.assertEqual(float(rows[3][11]), -1.8)
