"""Independent approach episodes from SUMO FCD, never inferred from grants."""
from io import BytesIO
import unittest
import xml.etree.ElementTree as ET

from arebic.stops import scan


class StopAuditTests(unittest.TestCase):
    def setUp(self):
        self.net = ET.fromstring('''<net>
          <tlLogic id="7"/><tlLogic id="8"/>
          <edge id="a" to="7"><lane id="a_0" shape="0,0 50,0"/>
             <lane id="a_1" shape="0,3 50,3"/></edge>
          <edge id=":7_1" function="internal"><lane id=":7_1_0"/></edge>
          <edge id="b" from="7" to="8"><lane id="b_0" shape="52,0 62,0"/></edge>
          <edge id="c" from="8"><lane id="c_0"/></edge></net>''')
        self.demand = ET.fromstring('''<routes>
          <route id="leave" edges="a b c"/><route id="end" edges="a b"/>
          <vehicle id="u" route="leave"/><vehicle id="v" route="end"/>
          </routes>''')

    def audit(self, *frames):
        xml = ET.Element("fcd-export")
        for i, frame in enumerate(frames):
            tick = ET.SubElement(xml, "timestep", time=str(i * .5))
            for vid, lane, x, speed in frame:
                ET.SubElement(tick, "vehicle", id=vid, lane=lane, x=str(x), y="0", speed=str(speed))
        return scan(self.net, self.demand, BytesIO(ET.tostring(xml)), .5)

    def test_halt_survives_lane_change_and_short_link_is_a_new_visit(self):
        data, ticks, samples = self.audit(
            [("u", "a_0", 21, .1), ("v", "a_0", 18, 0)],
            [("u", "a_1", 32, 2), ("v", "a_0", 35, .11)],
            [("u", ":7_1_0", 51, 3), ("v", "b_0", 54, 4)],
            [("u", "b_0", 53, 2), ("v", "b_0", 61, 0)],
            [("u", "c_0", 64, 2)])
        self.assertEqual((ticks, samples), (5, 9))
        self.assertEqual((data["7"]["entries"], data["7"]["stopped"], data["7"]["rolling"]), (2, 1, 1))
        self.assertEqual(data["7"]["last_entry_s"], 1.5)
        self.assertEqual((data["8"]["entries"], data["8"]["rolling"], data["8"]["pending"]), (1, 1, 0))

    def test_unfinished_and_teleported_are_not_rolling_entries(self):
        data, _, _ = self.audit([("u", "a_0", 48, 0)], [], [("u", "b_0", 54, 0)],
                                [("u", "b_0", 59, 1), ("v", "a_0", 47, 0)])
        self.assertEqual(data["7"]["interrupted"], 1)
        self.assertEqual(data["7"]["entries"], 0)
        for node in data.values():
            self.assertEqual(node["pending"], 1)
            self.assertEqual(node["pending_stopped"], 1)

    def test_missing_timestep_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "timestamps"):
            scan(self.net, self.demand, BytesIO(b'<fcd-export><timestep time="1"/></fcd-export>'), .5)
