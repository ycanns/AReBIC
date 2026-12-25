"""Replay coverage must match the observed lane range of each RSE."""

import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic.controller import CHECKPOINTS
from arebic.coverage import coverage
from arebic.network import Network
from arebic.regional import build_region
from arebic.scenario import build_scenario
from arebic.simulation import Experiment, binary
from arebic.upstream import Extension, Upstream
from arebic.va_geometry import load_junctions


class CoverageTests(unittest.TestCase):
    def test_lane_stationing_not_direct_distance_or_shape_length(self):
        # The 200 m lane occupies 100 m on the map. Keep 45.72 m of shape,
        # including the final 20 m after the bend. Two turns share one lane.
        net = ET.fromstring("""
            <net>
              <edge><lane id="a_0" width="3.5" length="200" shape="0,0 80,0 80,20"/></edge>
              <connection from="a" fromLane="0" to="b" tl="J"/>
              <connection from="a" fromLane="0" to="c" tl="J"/>
              <connection from="d" fromLane="0" to="a"/>
            </net>""")
        self.assertEqual(coverage(net), dict(range_m=91.44, lanes=[
            dict(junction="J", lane="a_0", target="a_0", offset=0., start=True,
                 width=3.5, length=91.44,
                 points=[[54.28, 0], [80, 0], [80, 20]])]))

    def test_only_explicit_extensions_move_contact_past_the_short_lane(self):
        net = ET.fromstring("""
            <net>
              <edge><lane id="a_0" width="3.5" length="28" shape="72,0 100,0"/></edge>
              <edge><lane id=":p_0_0" width="3.5" length="2" shape="70,0 72,0"/></edge>
              <edge><lane id="b_0" width="3.5" length="70" shape="0,0 70,0"/></edge>
              <edge><lane id="c_0" width="3.5" length="10" shape="-10,0 0,0"/></edge>
              <connection from="a" fromLane="0" to="d" tl="J"/>
            </net>""")
        direct, = coverage(net)["lanes"]
        self.assertTrue(direct["start"])
        self.assertEqual(direct["length"], 28.)
        links = {name: Extension(target="a_0", length=length, offset=offset, route=("a",))
                 for name, length, offset in [("b_0", 70, 30), (":p_0_0", 2, 28), ("c_0", 10, 100)]}
        sections = coverage(net, extensions=links)["lanes"]
        self.assertEqual({s["lane"] for s in sections}, {"a_0", ":p_0_0", "b_0"})
        self.assertEqual({s["junction"] for s in sections}, {"J"})
        self.assertAlmostEqual(sum(s["length"] for s in sections), 91.44)
        entry, = [s for s in sections if s["start"]]
        self.assertEqual(entry["lane"], "b_0")
        self.assertEqual(entry["points"], [[8.56, 0], [70, 0]])
        short = coverage(net, extensions={":p_0_0": links[":p_0_0"]})["lanes"]
        self.assertEqual([s["start"] for s in short], [False, True])
        self.assertEqual(sum(s["length"] for s in short), 30.)
        with self.assertRaises(ValueError):
            coverage(net, extensions={"a_0": links["b_0"]})

    def test_single_inbound_lanes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "network.net.xml"
            build_scenario(path.parent, 1, 1, netconvert=binary("netconvert"))
            network = Network.load(path)
            result = coverage(path)
        self.assertEqual(result["range_m"], CHECKPOINTS[0][0])
        self.assertEqual(len(result["lanes"]), 12)
        self.assertEqual({item["lane"] for item in result["lanes"]},
                         {lane for lane, _ in network.movements})
        for item in result["lanes"]:
            self.assertEqual((item["junction"], item["width"], item["length"]), ("J", 3.66, 91.44))

    def test_va_all_controlled_approaches_end_at_correct_stop_lines(self):
        for network, count, short, remaining in (("va", 367, 103, 70), ("district", 63, 15, 9)):
            with self.subTest(network=network), TemporaryDirectory() as folder:
                path = Path(folder) / "network.net.xml"
                build_region(path.parent, Experiment(network=network, duration=1), binary("netconvert"))
                nodes = load_junctions(path)
                net = ET.parse(path)
                sections = coverage(net)["lanes"]
                self.assertEqual(len(sections), count)
                self.assertEqual(sum(s["length"] < 91.44 for s in sections), short)
                self.assertEqual({(s["junction"], s["lane"]) for s in sections},
                                 {(j, lane) for j, n in nodes.items() for lane in n.incoming})
                self.assertNotIn("302", {s["junction"] for s in sections})
                self.assertEqual(sorted(s["length"] for s in sections if s["junction"] == "67"),
                                 [28.13] * 2 + [91.44] * 4)
                shapes = {lane.get("id"): [list(map(float, p.split(",")[:2]))
                                            for p in lane.get("shape").split()]
                          for lane in net.findall("edge/lane")}
                for item in sections:
                    name, points = item["lane"], item["points"]
                    length = nodes[item["junction"]].incoming[name]
                    self.assertEqual(item["length"], min(91.44, length))
                    shape = shapes[name]
                    self.assertEqual(points[-1], shape[-1])
                    if length <= 91.44:
                        self.assertEqual(points, shape)
                    full = sum(map(math.dist, shape, shape[1:]))
                    shown = sum(map(math.dist, points, points[1:]))
                    self.assertAlmostEqual(shown, full * item["length"] / length, delta=.0001)

                links = Upstream(path, nodes).links
                extended = coverage(net, extensions=links)["lanes"]
                starts = [s for s in extended if s["start"]]
                self.assertEqual(len(extended), count + len(links))
                self.assertEqual(len(starts), count)
                self.assertEqual({s["target"] for s in starts}, {s["lane"] for s in sections})
                self.assertEqual(sum(s["offset"] + s["length"] < 91.44 - 1e-6 for s in starts),
                                 remaining)
                for i in (0, 1):
                    chain = sorted((s for s in extended if s["target"] == f"v75_{i}"),
                                   key=lambda s: s["offset"])
                    self.assertEqual([s["lane"] for s in chain],
                                     [f"v75_{i}", f":100_0_{i}", f"v78_{i}"])
                    self.assertEqual([s["start"] for s in chain], [False, False, True])
                    self.assertAlmostEqual(sum(s["length"] for s in chain), 91.44)
