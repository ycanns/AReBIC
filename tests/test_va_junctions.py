"""Regressions for unsignalized VA collisions and conflict areas."""

import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic.import_va import DATA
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

    def check_junction(self, node, expected, net=None):
        net = self.net if net is None else net
        junction = net.find(f"junction[@id='{node}']")
        self.assertEqual(junction.get("type"), "priority")
        # Requests are indexed by the junction's internal lanes. Their bits
        # count from right to left. These sites have no waiting pockets.
        lanes = junction.get("intLanes").split()
        connections = {c.get("via"): c for c in net.findall("connection")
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

    def test_299_source_and_both_networks(self):
        graph = json.loads(DATA.read_text(encoding="utf8"))
        self.assertEqual(graph["conflict_areas"]["15201/15202"], {
            "visibility_m": [100, 100], "state": 1, "stopline": 0, "check_routes": 0,
            "avoid_blocking": 1, "gap_front_s": .5, "gap_back_s": .5, "s_distance": 1.5,
            "speed_area_4984": {"at_m": 5.425, "length_m": 2, "kmh": 25}})
        # Keep distinct source nodes for route costs but a shared SUMO
        # junction for the actual crossed movements.
        self.assertEqual(graph["edges"]["v511"][1], 300)
        self.assertEqual(graph["edges"]["v340"][1], 299)
        district = self.directory / "district"
        build_region(district, Experiment(network="district", mode="fixed", duration=45),
                     binary("netconvert"))
        for directory in (self.directory, district):
            with self.subTest(network=directory.name):
                net = ET.parse(directory / "network.net.xml")
                self.assertIsNone(net.find("junction[@id='300']"))
                self.check_junction(299, [
                    ("v340", 0, "v342", 0, "M", "100", "000"),
                    ("v340", 1, "v342", 1, "M", "100", "000"),
                    ("v511", 0, "v341", 0, "m", "011", "011"),
                ], net)
                for turn in net.findall("connection"):
                    if turn.get("from") in ("v340", "v511"):
                        self.assertEqual(float(turn.get("visibility")), 100)
                minor = net.find("connection[@from='v511']")
                self.assertEqual(float(minor.get("contPos")), 0)
                self.assertAlmostEqual(float(minor.get("speed")), 25 / 3.6, places=2)
                self.check_299_clearance(net)

    def check_299_clearance(self, net):
        # Do not shift the crossing or change the downstream turn options
        # when keeping the car's rear in its lane through the conflict area.
        for index, key in ((0, "changeLeft"), (1, "changeRight")):
            move = net.find(f"connection[@from='v340'][@fromLane='{index}']")
            self.assertEqual(move.get(key), "emergency")
            via = net.find(f"edge/lane[@id='{move.get('via')}']")
            self.assertEqual(via.get(key), "emergency")
            approach = net.find(f"edge/lane[@id='v340_{index}']")
            downstream = net.find(f"edge/lane[@id='v342_{index}']")
            for lane in (approach, downstream):
                self.assertFalse({"changeLeft", "changeRight"} & lane.attrib.keys())
            self.assertAlmostEqual(float(via.get("length")), 12.27 + 4.76 + 2.50)
            self.assertAlmostEqual(float(via.get("length")) + float(downstream.get("length")),
                                   12.27 + 126.20)
            self.assertEqual(via.get("shape").split()[-1], downstream.get("shape").split()[0])
            points = via.get("shape").split()[-2:] + downstream.get("shape").split()[1:]
            start, cut, end = [tuple(map(float, p.split(","))) for p in points]
            self.assertAlmostEqual(math.dist(start, cut), 4.76 + 2.50, places=5)
            self.assertAlmostEqual(math.dist(start, end),
                                   math.dist(start, cut) + math.dist(cut, end), places=5)
            self.assertEqual(net.find(f"connection[@from='v342'][@fromLane='{index}']").get("to"),
                             "v343")

    def test_299_minor_yields_until_both_lanes_clear(self):
        routes = ET.Element("routes")
        ET.SubElement(routes, "vType", id="car", length="4.76", width="1.5",
                      maxSpeed="15.278", vClass="passenger", speedDev="0", sigma="0")
        for name, edges, lane, position, speed in [
            ("turn", "v511 v341", "0", "100", "6"),
            ("right", "v340 v342", "0", "5", "13"),
            ("left", "v340 v342", "1", "5", "13"),
        ]:
            car = ET.SubElement(routes, "vehicle", id=name, type="car", depart="5",
                                departLane=lane, departSpeed=speed, departPos=position)
            ET.SubElement(car, "route", edges=edges)
        ET.ElementTree(routes).write(self.directory / "crossing.rou.xml")
        subprocess.run([binary("sumo"), "-c", "scenario.sumocfg", "-r", "crossing.rou.xml",
                        "--tripinfo-output", "crossing.xml", "--statistics-output", "safety.xml",
                        "--fcd-output", "crossing.fcd.xml", "--no-step-log"],
                       cwd=self.directory, check=True)
        stats = ET.parse(self.directory / "safety.xml")
        self.assertEqual(stats.find("safety").get("collisions"), "0")
        self.assertEqual(stats.find("teleports").get("total"), "0")
        trips = ET.parse(self.directory / "crossing.xml").findall("tripinfo")
        self.assertCountEqual([t.get("id") for t in trips], ["turn", "right", "left"])
        tracks = ET.parse(self.directory / "crossing.fcd.xml")
        entry = next(step for step in tracks.findall("timestep") if
                     step.find("vehicle[@id='turn'][@lane=':299_2_0']") is not None)
        through = {v.get("id") for v in entry.findall("vehicle")
                   if v.get("lane").startswith("v342_") and float(v.get("pos")) >= 4.76}
        self.assertEqual(through, {"right", "left"})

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
