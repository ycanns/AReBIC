"""Extract indicator hints without mistaking junction crossings for lane changes."""
import base64
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arebic import indicators


class IndicatorTests(unittest.TestCase):
    def test_movement_direction_and_internal_continuation(self):
        with TemporaryDirectory() as tmp:
            net = Path(tmp) / "network.net.xml"
            net.write_text("""<net>
              <connection from="a" fromLane="0" to="b" toLane="1" via=":j_0_0" dir="s"/>
              <connection from="a" fromLane="1" to="c" toLane="1" via=":j_1_0" dir="l"/>
              <connection from=":j_1" fromLane="0" to="c" toLane="1" via=":j_2_0" dir="l"/>
              <connection from="a" fromLane="0" to="d" toLane="0" via=":j_3_0" dir="R"/>
            </net>""")
            self.assertEqual(indicators.turn_masks(net), {":j_1_0": 2, ":j_2_0": 2, ":j_3_0": 1})
            internal, direct = indicators._connections(net)
            def events(spans):
                return list(indicators._events(spans, internal, direct))
            self.assertEqual(events([("a_1", 0, 19), (":j_1_0", 20, 25), (":j_2_0", 26, 30),
                                     ("c_1", 31, 45)]), [(6, 25, 2, 14), (26, 30, 2, 0)])
            # A very short link can be traversed entirely between two FCD samples.
            self.assertEqual(events([("a_0", 0, 2), ("d_0", 3, 5)]), [(0, 3, 1, 3)])
            self.assertEqual(events([("a_0", 0, 2), ("b_1", 3, 5)]), [])
            self.assertEqual(events([("a_0", 0, 2), ("d_0", 4, 5)]), [])

    def test_lane_change_precedes_opposite_turn_without_overlap(self):
        spans = [("road_0", 0, 9), ("road_1", 10, 14), (":j_0_0", 15, 20)]
        self.assertEqual(list(indicators._events(spans, {":j_0_0": 1}, {})),
                         [(7, 10, 2, None), (11, 20, 1, 4)])

    def test_fcd_times_and_gaps(self):
        with TemporaryDirectory() as tmp:
            fcd = Path(tmp) / "fcd.xml.gz"
            with gzip.open(fcd, "wt") as out:
                out.write("""<fcd-export>
                    <timestep time="0"><vehicle id="v1" lane="a_0"/></timestep>
                    <timestep time=".5"/>
                    <timestep time="1"><vehicle id="v1" lane="a_1"/></timestep>
                    </fcd-export>""")
            frames = [[(i + 1) / 2, 0, None, 0, count] for i, count in enumerate([1, 0, 1])]
            self.assertEqual(indicators._spans(fcd, frames)["v1"], [["a_0", 0, 0], ["a_1", 2, 2]])
            with self.assertRaises(ValueError):
                indicators._spans(fcd, frames[1:])
            frames[0][4] = 2
            with self.assertRaises(ValueError):
                indicators._spans(fcd, frames)

    def test_packed_intervals_including_long_turn(self):
        # Same fixture is decoded by tests/check_indicators.js.
        intervals = [(7, 10, 2, None), (11, 20, 1, 4), (119, 222, 2, 2)]
        data, count = indicators._encode([("v5", intervals)])
        self.assertEqual(count, 3)
        self.assertEqual(base64.b64decode(data).hex(), "058007200b404577602f6500")
