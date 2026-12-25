"""Vehicle visits, same-lane queues, and raw-clock SSAM joins on v76."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from arebic import exit_audit


class ExitAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        (self.path / "network.net.xml").write_text('''<net>
          <junction id="67" x="100" y="200"/>
          <edge id="v76" from="67" to="101">
            <lane id="v76_0" index="0" length="30" shape="100,200 130,200"/>
            <lane id="v76_1" index="1" length="30" shape="100,203.5 130,203.5"/>
          </edge>
          <connection tl="67" to="v76" via=":67_4_0" toLane="0"/>
          <connection tl="67" to="v76" via=":67_4_1" toLane="1"/>
          <junction id="302" type="priority"/>
          <connection from="v349" to="v348" via=":302_0_0"/>
          <connection from="v349" to="v348" via=":302_0_1"/>
          <connection from="v344" to="v347" via=":302_3_0"/>
          <connection from="v344" to="v348" via=":302_4_0"/>
          </net>''')
        demand = b'<routes><vType id="cv" length="4.76"/></routes>'
        (self.path / "demand.rou.xml").write_bytes(demand)
        self.settings = dict(network="va", seed=1, policy="improved", guard67="warning",
                             step=.5, demand_sha256=sha256(demand).hexdigest())
        (self.path / "vehicles.ids.json").write_text('{"vehicles":{"8":"p","3":"q","1":"r"}}')
        (self.path / "ssam.log").write_text("Analysis complete.\nNo conflicts to export to a .csv file.\n")

    def write(self, frames, events=()):
        root = ET.Element("fcd-export")
        for tick, vehicles in enumerate(frames):
            frame = ET.SubElement(root, "timestep", time=str(tick * .5))
            for vid, lane, pos, speed in vehicles:
                ET.SubElement(frame, "vehicle", id=vid, x=str(pos + 100), speed=str(speed),
                              y="203.5" if lane.endswith("_1") else "200", lane=lane)
        with gzip.open(self.path / "fcd.xml.gz", "wb") as stream:
            stream.write(ET.tostring(root))
        self.settings.update(duration=len(frames) * .5, ssam_conflicts=len(events),
                             ssam_trajectory=dict(records=sum(map(len, frames)), timesteps=len(frames)))
        (self.path / "summary.json").write_text(json.dumps(self.settings))
        if events:
            (self.path / "ssam.csv").write_text(
                f"Conflict Listing,{len(events)}\n"
                "Time (min TTC),X (min PET), Y (min PET), ConflictType, FristVID, SecondVID\n" +
                "\n".join(events) + "\n")

    def test_consecutive_visits_pending_interruption_and_same_lane_spillback(self):
        self.write([
            [("p", ":67_4_0", -1, 6)],
            # The right lane is blocked. The stopped feeder serves the left one.
            [("p", "v76_0", 11, .1), ("q", "v76_1", 12.02, 0), ("r", ":67_4_1", -2, 0)],
            [("p", "v76_0", 11.01, 0), ("q", "v76_1", 11.8, 0), ("r", ":67_4_0", -1, .1),
             ("d", "v76_0", 19, .1)],
            # Lane change retains the original entry. Connector skipped by q.
            [("p", "v76_1", 20, 5), ("q", "v77_1", 32, 12)],
            [("p", ":101_0_1", 30.05, 12), ("d", "v76_1", 2, 0)]])
        history = []
        with patch.object(exit_audit, "CHUNK", 13):
            r = exit_audit.report(self.path, history=history)
        self.assertEqual(history, [[0, 0], [1, 1], [2, 1], [0, 0], [0, 1]])
        self.assertEqual((r["v76_entries"], r["v76_passed"], r["v76_pending"],
                          r["v76_interrupted"]), (4, 2, 1, 1))
        self.assertEqual((r["v76_passage_s"], r["v76_mean_passage_s"]), (2.5, 1.25))
        self.assertEqual((r["v76_stopped_visits"], r["v76_stopped_s"]), (4, 3.))
        self.assertEqual((r["v76_blocked_s"], r["v76_both_blocked_s"], r["v76_spillback_s"]),
                         (1.5, .5, .5))
        self.assertEqual((r["v76_max_queue_vehicles"], r["v76_max_queue_m"],
                          r["v76_max_stopped_vehicles"]), (2, 12.75, 3))

    def test_min_ttc_presence_and_min_pet_radius_are_distinct(self):
        self.write([[("p", ":67_4_0", -1, 2), ("q", ":67_4_1", -1, 2)],
                    [("p", "v76_0", 1, 4), ("q", "v76_1", 2, 6)],
                    [("p", "v76_0", 2, 2), ("r", ":67_4_0", -1, 0)]],
                   ["0,130,200,rear end,8,3", ".5,130,200,rear end,8,3",
                    ".5,130.000001,200,rear end,8,3", "1,120,200,rear end,8,1",
                    "1,120,200,crossing,8,1"])
        r = exit_audit.report(self.path)
        self.assertEqual(r["j67_rear_end_30m"], 3)
        self.assertEqual((r["v76_rear_end"], r["v76_rear_end_30m"]), (3, 2))
        self.assertEqual((r["v76_both_rear_end"], r["v76_both_rear_end_30m"]), (2, 1))
        self.assertIsNone(r["v76_mean_passage_s"])
        self.assertEqual(r["v76_pending"], 1)

    def test_queue_clips_to_link_and_breaks_at_motion_or_large_gap(self):
        # A single slow car also forms a one-car queue.
        queue = exit_audit._queue([(1, 1.4), (13.02, 1.4), (18, 1.41), (23, 0)])
        self.assertEqual(queue, (1, False, 2, 13.02))
        self.assertEqual(exit_audit._queue([(5, .1), (17.03, 1.3)])[2], 1)
        self.assertFalse(exit_audit._queue([(12.02, .1)])[1])

    def test_queue_clock_and_slow_vehicle_seconds_count_different_exposures(self):
        self.write([
            [("p", "v76_0", 3, 1.4), ("q", "v76_1", 7, 1.2)],
            [("p", "v76_0", 4, 1.4), ("q", "v76_1", 8, 1.3),
             ("r", "v76_0", 12, .3), ("s", "v76_1", 16, .2)],
            [("p", "v76_0", 5, 1.41), ("r", "v76_0", 13, 1.2)]])
        slow = []
        r = exit_audit.report(self.path, slow_history=slow)
        self.assertEqual(slow, [[1, 1], [2, 2], [1, 0]])
        self.assertEqual(sum(max(pair) >= 2 for pair in slow) * r["step"], r["v76_queue_s"])
        self.assertEqual((r["v76_queue_s"], r["v76_slow_vehicle_s"], r["v76_stopped_s"]),
                         (.5, 3.5, 0))

    def test_302_internal_exposure_counts_only_target_movements_and_actual_exits(self):
        self.write([
            [("p", ":302_0_0", 0, .1), ("q", ":302_0_1", 0, .2),
             ("r", ":302_3_0", 0, 0), ("d", ":302_4_0", 0, 0)],
            [("p", ":302_0_1", 0, 0), ("q", "v348_1", 0, 0),
             ("r", "v347_0", 0, 0), ("d", "v348_1", 0, 0)],
            [("p", "v348_0", 0, 1), ("s", ":302_3_0", 0, 0)],
            [],
            [("s", "v347_0", 0, 5)]])
        r = exit_audit.report(self.path)
        self.assertEqual((r["j302_major_passed"], r["j302_minor_passed"]), (2, 1))
        self.assertEqual((r["j302_major_stopped_s"], r["j302_minor_stopped_s"]), (1., 1.))
        self.assertEqual(r["v76_entries"], 0)

    def test_immediate_teleport_is_not_a_crossing(self):
        self.settings["teleports"] = 1
        self.write([[("p", ":302_3_0", 0, 0)], [("p", "v347_0", 0, 13)]])
        (self.path / "collisions.xml").write_text(
            '<collisions><collision collider="p" time="0.50" lane=":302_3_0"/></collisions>')
        r = exit_audit.report(self.path)
        self.assertEqual((r["j302_minor_passed"], r["j302_minor_stopped_s"]), (0, .5))

    def test_reject_invalid_or_incomplete_observations(self):
        self.write([[]], ["0.25,115,200,rear end,8,1"])
        with self.assertRaisesRegex(ValueError, "off FCD grid"):
            exit_audit.report(self.path)
        self.write([[]], ["0,120,200,rear end,8,1"])
        self.settings["ssam_trajectory"]["records"] = 100
        (self.path / "summary.json").write_text(json.dumps(self.settings))
        with self.assertRaisesRegex(ValueError, "Incomplete FCD"):
            exit_audit.report(self.path)
        (self.path / "demand.rou.xml").write_bytes(b"<routes/>")
        with self.assertRaisesRegex(ValueError, "Mismatched demand"):
            exit_audit.report(self.path)
