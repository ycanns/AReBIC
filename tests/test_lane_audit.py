"""Match raw FCD lanes and SSAM event pairs at junction 67."""
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic import lane_audit


class LaneAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        (self.path / "network.net.xml").write_text('''<net><junction id="67" x="100" y="200"/>
          <edge id="a" to="67"><lane id="a_0"/><lane id="a_1"/></edge>
          <edge id=":67_0" function="internal"><lane id=":67_0_0"/><lane id=":67_0_1"/></edge>
          <edge id="b" from="67"><lane id="b_0"/><lane id="b_1"/></edge>
          <edge id="c" to="68"><lane id="c_0"/><lane id="c_1"/></edge></net>''')
        demand = b'<routes><vehicle id="p" type="cv"/><vehicle id="q" type="human"/></routes>'
        (self.path / "demand.rou.xml").write_bytes(demand)
        (self.path / "vehicles.ids.json").write_text('{"vehicles":{"2":"q","9":"p"}}')
        self.summary = dict(network="va", seed=2, policy="improved", step=.5,
                            demand_sha256=sha256(demand).hexdigest())
        self.header = ("Time (min TTC),X (min PET), Y (min PET), ConflictType, "
                       "FristVID,SecondVID,TTC,PET\n")

    def prepare(self, frames, rows=()):
        root = ET.Element("fcd-export")
        for i, data in enumerate(frames):
            tick = ET.SubElement(root, "timestep", time=str(i * .5))
            for vid, lane, distance in data:
                ET.SubElement(tick, "vehicle", id=vid, lane=lane, x=str(100 + distance), y="200",
                              speed="6.3" if vid == "q" else "0.1", acceleration="-1.2")
        with gzip.open(self.path / "fcd.xml.gz", "wb") as stream:
            stream.write(ET.tostring(root))
        self.summary.update(ssam_conflicts=len(rows), ssam_trajectory=dict(
            timesteps=len(frames), records=sum(map(len, frames))))
        (self.path / "summary.json").write_text(json.dumps(self.summary))
        if rows:
            (self.path / "ssam.csv").write_text(f"Conflict Listing,{len(rows)}\n" +
                                                self.header + "\n".join(rows) + "\n")

    def test_transitions_keep_same_edge_and_consecutive_samples_only(self):
        self.prepare([
            [("p", "a_0", -50), ("q", "c_0", 1)],
            [("p", "a_1", -30), ("q", "c_1", 4)],
            [("p", ":67_0_0", -3)],
            [("p", ":67_0_1", 0)],
            [("p", "b_0", 15)],
            [("p", "b_1", 30.01)],
            [],
            [("p", "b_0", 29)],
            [("p", "b_1", 100.01)]])
        totals, events = lane_audit.report(self.path)
        self.assertEqual(totals["incoming_30m"], 1)
        self.assertEqual(totals["internal_30m"], 1)
        self.assertEqual(totals["outgoing_30m"], 0)
        self.assertEqual(totals["outgoing_30_to_100m"], 1)
        self.assertFalse(events)
        lane_audit.save([(totals, events)], self.path)
        self.assertEqual((self.path / "67-rear.csv").read_text().splitlines(), [
            ",".join(lane_audit.EVENT_FIELDS)])

    def test_unrounded_radius_raw_ssam_times_and_multiple_matches_count_once(self):
        pair = [("p", "a_1", -18), ("q", "a_1", -25)]
        self.prepare([[("p", "a_0", -45), ("q", "a_1", -55)],
                      [("p", "a_1", -35), ("q", "a_1", -47)]] + [pair] * 7 +
                     [[("p", "a_1", -10), ("q", "a_0", -17)]],
                     ["3.5,130,200,rear end,9,2,0.5,1",
                      "3.5,130.0001,200,rear end,9,2,0.5,1",
                      "3.5,115,200,crossing,9,2,0.5,1",
                      "0,120,200,rear end,2,9,0.4,1"])
        totals, events = lane_audit.report(self.path)
        self.assertEqual(totals["rear_30m"], 2)
        self.assertEqual(totals["rear_with_same_incoming_lane"], 1)
        self.assertEqual(totals["rear_with_change_30m"], 1)
        self.assertEqual(totals["rear_with_change_100m"], 2)
        first = events[0]
        self.assertEqual((first["first"], first["second_type"], first["second_speed_m_s"]),
                         ("p", "human", 6.3))
        self.assertEqual((first["nearest_vehicle"], first["nearest_dt_s"]), ("q", 1.))
        self.assertEqual(events[1]["change_30m"], 0)
        lane_audit.save([(totals, events)], self.path)
        with (self.path / "67-rear.csv").open() as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 2)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            lane_audit.save([(totals, events)] * 2, self.path)

    def test_crossing_exposure_uses_actual_exit_and_excludes_interrupted_trips(self):
        path = self.path / "network.net.xml"
        net = ET.parse(path)
        for i, src in enumerate(("v340", "v340", "v511")):
            ET.SubElement(net.getroot(), "connection", {"from": src, "fromLane": str(i % 2),
                                                       "via": f":299_{i}_0"})
        net.write(path)
        self.prepare([[("p", "v511_0", 10), ("q", "v340_1", 12)],
                      [("p", ":299_2_0", 8), ("q", ":299_1_0", 10)],
                      [("p", ":299_2_0", 6)],
                      [("p", "v341_0", 2), ("q", "v342_1", 2)]])
        totals, _ = lane_audit.report(self.path)
        self.assertEqual(totals["j299_minor_passed"], 1)
        self.assertEqual(totals["j299_major_passed"], 0)
        self.assertEqual(totals["j299_minor_stopped_s"], .5)
        self.assertEqual(totals["j299_major_stopped_s"], 0)

    def test_reject_incomplete_or_misaligned_inputs(self):
        self.prepare([[]], ["0,120,200,rear end,2,9,1,1"])
        with self.assertRaisesRegex(ValueError, "Missing FCD sample"):
            lane_audit.report(self.path)
        self.prepare([[]], ["0.25,120,200,rear end,2,9,1,1"])
        with self.assertRaisesRegex(ValueError, "off FCD grid"):
            lane_audit.report(self.path)
        self.prepare([[]], ["0,120,200,rear end,2,9,1,1"])
        self.summary["ssam_trajectory"]["records"] = 5
        (self.path / "summary.json").write_text(json.dumps(self.summary))
        with self.assertRaisesRegex(ValueError, "Incomplete FCD"):
            lane_audit.report(self.path)
        (self.path / "demand.rou.xml").write_bytes(b"<routes/>")
        with self.assertRaisesRegex(ValueError, "Mismatched demand"):
            lane_audit.report(self.path)
