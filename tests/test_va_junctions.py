"""Regressions for the three unsignalized VA crash sites in the one-hour runs."""

import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic.regional import build_region
from arebic.simulation import Experiment, binary


class VAJunctionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.directory = Path(temp.name)
        exp = Experiment(network="va", mode="fixed", duration=45, step=.5, seed=1)
        build_region(cls.directory, exp, binary("netconvert"))
        cls.net = ET.parse(cls.directory / "network.net.xml")

    def check_junction(self, node, expected):
        junction = self.net.find(f"junction[@id='{node}']")
        self.assertEqual(junction.get("type"), "priority")
        # Requests are indexed by the junction's internal lanes. Their bits
        # count from right to left. These three sites have no waiting pockets.
        lanes = junction.get("intLanes").split()
        connections = {c.get("via"): c for c in self.net.findall("connection")
                       if c.get("via", "").startswith(f":{node}_")}
        self.assertCountEqual(connections, lanes)
        self.assertEqual(len(junction.findall("request")), len(lanes))
        actual = []
        for i, lane in enumerate(lanes):
            link = connections[lane]
            rule = junction.find(f"request[@index='{i}']")
            self.assertEqual(rule.get("cont"), "0", lane)
            actual.append((link.get("from"), int(link.get("fromLane")),
                           link.get("to"), int(link.get("toLane")),
                           link.get("state"), rule.get("foes"), rule.get("response")))
        self.assertEqual(actual, expected)

    def test_32_parallel_diverge(self):
        self.check_junction(32, [
            ("v22", 0, "c14603", 0, "M", "000", "000"),
            ("v22", 1, "v85.0", 0, "M", "000", "000"),
            ("v22", 2, "v85.0", 1, "M", "000", "000"),
        ])
        # Connector 14603 must stay two lane widths to the right of the
        # shared reference line at both ends, without shortening the branch.
        nodes = ET.parse(self.directory / "network.nod.xml")
        edge = ET.parse(self.directory / "network.edg.xml").find("edge[@id='c14603']")
        ends = [nodes.find(f"node[@id='{edge.get(key)}']") for key in ("from", "to")]
        a, b = [(float(p.get("x")), float(p.get("y"))) for p in ends]
        dx, dy = b[0] - a[0], b[1] - a[1]
        points = [tuple(map(float, p.split(","))) for p in edge.get("shape").split()]
        self.assertEqual(len(points), 2)
        for (x, y), (u, v) in zip(points, (a, b)):
            self.assertAlmostEqual(x - u, 7 * dy / math.dist(a, b), delta=.001)
            self.assertAlmostEqual(y - v, -7 * dx / math.dist(a, b), delta=.001)

    def test_82_only_the_internal_right_change_is_restricted(self):
        self.check_junction(82, [
            ("v57", 0, "v517", 0, "M", "000", "000"),
            ("v57", 0, "v516", 0, "M", "000", "000"),
            ("v57", 1, "v516", 1, "M", "000", "000"),
        ])
        restrictions = {(lane.get("id"), key): lane.get(key)
                        for lane in self.net.findall("edge/lane")
                        if lane.get("id").startswith((":82_", "v57_", "v516_", "v517_"))
                        for key in ("changeRight", "changeLeft") if key in lane.attrib}
        self.assertEqual(restrictions, {(":82_1_1", "changeRight"): "emergency"})

    def test_335_yield_before_entering_both_crossing_paths(self):
        self.check_junction(335, [
            ("v546", 0, "v411", 0, "m", "1010", "1010"),
            ("v546", 1, "v412", 0, "m", "1101", "1100"),
            ("v541", 1, "v412", 0, "M", "0010", "0000"),
            ("v541", 2, "v411", 0, "M", "0011", "0000"),
        ])
        for link in self.net.findall("connection[@from='v546']"):
            self.assertEqual(float(link.get("contPos")), 0)

    def test_parallel_arrivals_clear_32_and_335_without_collisions(self):
        # This deterministic pair at each node collided at 9 s (32) and
        # 10 s (335) on the original SUMO 1.29.0 conversion.
        routes = ET.Element("routes")
        ET.SubElement(routes, "vType", id="car", length="4.76", width="1.5",
                      maxSpeed="15.278", vClass="passenger", speedFactor="1", sigma="0")
        for i, (edges, lane, position) in enumerate([
            ("v22 c14603", "0", "365"), ("v22 v85.0", "1", "365"),
            ("v546 v411", "0", "150"), ("v546 v412", "1", "150"),
        ]):
            car = ET.SubElement(routes, "vehicle", id=f"v{i}", type="car", depart="5",
                                departLane=lane, departSpeed="13", departPos=position)
            ET.SubElement(car, "route", edges=edges)
        ET.ElementTree(routes).write(self.directory / "paired.rou.xml")
        subprocess.run([binary("sumo"), "-c", "scenario.sumocfg", "-r", "paired.rou.xml",
                        "--tripinfo-output", "paired.xml", "--statistics-output", "stats.xml",
                        "--no-step-log"], cwd=self.directory, check=True)
        stats = ET.parse(self.directory / "stats.xml")
        self.assertEqual(stats.find("safety").get("collisions"), "0")
        self.assertEqual(stats.find("teleports").get("total"), "0")
        trips = ET.parse(self.directory / "paired.xml").findall("tripinfo")
        self.assertCountEqual([t.get("id") for t in trips], ["v0", "v1", "v2", "v3"])
        self.assertTrue(all(0 < float(t.get("arrival")) <= 45 for t in trips))
