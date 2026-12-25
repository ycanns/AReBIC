"""Round-trip tiny SUMO tracks through the same wire format used by stream.js."""

import base64
import gzip
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from arebic.hourly import geometry, pack, record
from arebic.ssam import export_trj


NETWORK = """<net>
  <location convBoundary="0,0,100,80"/>
  <edge id="E">
    <lane id="E_0" index="0" width="3.5" shape="0,10 3,10 10,10"/>
    <lane id="E_1" index="1" width="4" length="10" shape="0,14,1 10,14,1"/>
  </edge>
  <edge id=":7" function="internal">
    <lane id=":7_0" index="0" shape="10,10 15,11"/>
    <lane id=":7_1" index="1" shape="10,14 15,14"/>
  </edge>
  <junction id="7" x="12" y="13"/>
  <junction id="8" x="22" y="23"/>
  <tlLogic id="7"/>
  <connection from="E" fromLane="1" tl="7"/>
</net>"""


def car(vid, x, speed, angle=90):
    return (f'<vehicle id="{vid}" lane="E_0" x="{x}" y="10" angle="{angle}" '
            f'speed="{speed}" acceleration="0"/>')


class HourlyTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "tracks"
        self.net = self.root / "network.net.xml"
        self.net.write_text(NETWORK)
        # Demand order, SSAM first-seen IDs and SUMO vehicle IDs all differ.
        (self.root / "demand.rou.xml").write_text(
            '<routes><vehicle id="v0" type="human"/><vehicle id="v9" type="cv"/></routes>')
        (self.root / "tripinfo.xml").write_text(
            '<tripinfos><tripinfo id="v0" arrival="1.50"/></tripinfos>')
        (self.root / "grants.csv").write_text("\nv9\nv0,v9\n\n\nv9\n\n")
        self.rows = ["", car("v9", 10, 10), car("v9", 14, 8, 0) + car("v0", 9, 2, 270),
                     "", car("v9", 15, 0), car("v9", 30, 3), car("v9", 28.5, 3, 270)]

    def prepare(self, rows, **overrides):
        fcd = self.root / "fcd.xml.gz"
        records = "".join(f'<timestep time="{i / 2}">{row}</timestep>'
                          for i, row in enumerate(rows))
        fcd.write_bytes(gzip.compress(f"<fcd-export>{records}</fcd-export>".encode()))
        stats = export_trj(fcd, self.net, self.root / "vehicles.trj")
        summary = dict(mode="arebic", step=.5, duration=len(rows) / 2, arrived=1,
                       ssam_trajectory=stats, ssam_conflicts=0)
        summary.update(overrides)
        (self.root / "summary.json").write_text(json.dumps(summary))
        return summary

    def decode(self, key):
        # Decode the public browser representation independently of the packer.
        script = (self.output / f"{key}.js").read_text()
        self.assertTrue(script.startswith("window.AREBIC_STREAM.accept("))
        self.assertTrue(script.endswith(");\n"))
        actual, payload = json.loads("[" + script.split("(", 1)[1][:-3] + "]")
        compressed = base64.b64decode(payload, validate=True)
        self.assertEqual(actual, key)
        self.assertEqual(sha256(compressed).hexdigest()[:20], key)
        data = gzip.decompress(compressed)
        tracks = []
        pos = 0
        while pos < len(data):
            vid, first, size, x, y = struct.unpack_from("<HBBii", data, pos)
            pos += 12
            samples = []
            for i in range(size):
                if i:
                    dx, dy = struct.unpack_from("<bb", data, pos)
                    x, y = x + dx, y + dy
                    pos += 2
                state, speed = struct.unpack_from("<HB", data, pos)
                pos += 3
                samples.append((x / 10, y / 10, (state & 32767) / 10, speed / 10, bool(state & 32768)))
            tracks.append((vid & 32767, bool(vid & 32768), first, samples))
        self.assertEqual(pos, len(data))
        return tracks

    def test_delayed_departure_grants_arrivals_and_track_breaks(self):
        self.prepare(self.rows)
        result = pack(self.root, self.output)
        self.assertEqual(result["frames"], [
            [.5, 0, None, None, 0], [1., 0, None, 36., 1], [1.5, 0, None, 18., 2],
            [2., 1, None, None, 0], [2.5, 1, None, 0., 1], [3., 1, None, 10.8, 1],
            [3.5, 1, None, 10.8, 1]])
        # Missing ticks and displacements over 12.7 m must start fresh tracks.
        self.assertEqual(self.decode(result["chunks"][0]), [
            (9, True, 1, [(10, 10, 90, 10, True), (14, 10, 0, 8, True)]),
            (0, False, 2, [(9, 10, 270, 2, True)]),
            (9, True, 4, [(15, 10, 90, 0, False)]),
            (9, True, 5, [(30, 10, 90, 3, True), (28.5, 10, 270, 3, False)])])

    def test_minute_boundary_is_independently_seekable(self):
        (self.root / "tripinfo.xml").write_text("<tripinfos/>")
        self.prepare([""] * 119 + [car("v9", 8, 2), car("v9", 9, 2)], mode="fixed", arrived=0)
        result = pack(self.root, self.output)
        self.assertEqual(result["block"], 120)
        first, second = result["chunks"]
        self.assertEqual(self.decode(first), [(9, True, 119, [(8, 10, 90, 2, False)])])
        self.assertEqual(self.decode(second), [(9, True, 0, [(9, 10, 90, 2, False)])])
        self.assertEqual(result["frames"][120], [60.5, 0, None, 7.2, 1])

    def test_missing_trj_rebuild_checks_vehicle_identity(self):
        self.prepare(self.rows)
        expected = pack(self.root, self.output)
        path = self.root / "vehicles.trj"
        path.unlink()
        self.assertEqual(pack(self.root, self.output), expected)
        self.assertFalse(path.exists())
        ids = self.root / "vehicles.ids.json"
        ids.write_text(ids.read_text().replace("v9", "v8"))
        with self.assertRaisesRegex(ValueError, "Rebuilt TRJ"):
            pack(self.root, self.output)

    def test_summary_and_grant_validation(self):
        summary = self.prepare(self.rows)
        for changed in (dict(duration=100), dict(arrived=2), dict(step=1),
                        dict(ssam_trajectory=dict(summary["ssam_trajectory"], records=0))):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                (self.root / "summary.json").write_text(json.dumps({**summary, **changed}))
                pack(self.root, self.output)
        (self.root / "summary.json").write_text(json.dumps(summary))
        (self.root / "grants.csv").write_text("v9\n")
        with self.assertRaisesRegex(ValueError, "grants"):
            pack(self.root, self.output)

    def test_geometry_uses_signalized_stops_and_distance_along_lanes(self):
        data = geometry(self.root)
        self.assertEqual(data["center"], [50, 40])
        self.assertEqual(data["junctions"], [dict(id="7", x=12, y=13)])
        self.assertEqual(len(data["lanes"]), 4)
        self.assertEqual(data["markings"]["dividers"], [[[0, 12], [3, 12], [10, 12]]])
        self.assertEqual(data["markings"]["stops"], [[[10, 16], [10, 12]]])
        self.assertEqual(data["coverage"]["lanes"][0]["length"], 10.)

    def test_collision_is_separate_from_ssam_events(self):
        self.prepare(self.rows)
        (self.root / "collisions.xml").write_text(
            '<collisions><collision colliderFront="12.5,11,0" time="1" lane="E_0" '
            'type="junction" collider="v9" victim="v0" colliderSpeed="8" victimSpeed="2"/>'
            '</collisions>')
        result = record(self.root, pack(self.root, self.output))
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(len(result["incidents"]), 1)
        event = result["incidents"][0]
        self.assertEqual((event["first"], event["second"], event["x"], event["y"]),
                         ("v9", "v0", 12.5, 11))
