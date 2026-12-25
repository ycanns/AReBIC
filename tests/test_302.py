"""VA 302 geometry, priority and actual crossing order under SUMO."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic.regional import build_region
from arebic.simulation import Experiment, binary


class Crossing302Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.directories = [Path(temp.name) / name for name in ("va", "district")]
        for folder in cls.directories:
            exp = Experiment(network=folder.name, mode="fixed", duration=45, step=.5, seed=3)
            build_region(folder, exp, binary("netconvert"))

    def test_original_turns_and_priority(self):
        for folder in self.directories:
            with self.subTest(network=folder.name):
                net = ET.parse(folder / "network.net.xml")
                node = net.find("junction[@id='302']")
                self.assertEqual(node.get("type"), "priority")
                self.assertIsNone(net.find("tlLogic[@id='302']"))
                self.assertEqual(node.get("incLanes").split(), ["v349_0", "v349_1", "v344_0"])
                turns = {(c.get("from"), c.get("to"), int(c.get("fromLane")), int(c.get("toLane"))): c
                         for c in net.findall("connection") if c.get("from") in ("v344", "v349")}
                self.assertEqual(set(turns), {
                    ("v349", "v345", 1, 0),  # 15211
                    ("v344", "v347", 0, 0),  # 15212
                    ("v344", "v348", 0, 1),  # 15214
                    ("v349", "v348", 0, 0), ("v349", "v348", 1, 1),  # 15215
                })
                self.assertEqual([r.get("response") for r in node.findall("request")],
                                 ["00000", "00000", "01000", "00011", "00111"])
                self.assertEqual([r.get("cont") for r in node.findall("request")],
                                 ["0", "0", "1", "0", "0"])
                for (source, _, _, _), turn in turns.items():
                    self.assertEqual(float(turn.get("visibility")), 100)
                    if source == "v344":
                        self.assertEqual(float(turn.get("contPos")), 0)
                plain = ET.parse(folder / "network.con.xml")
                for c in plain.findall("connection"):
                    if c.get("from") in ("v344", "v349"):
                        self.assertEqual(c.get("keepClear"), "true")

    def test_internal_locks_and_reciprocal_conflicts(self):
        for folder in self.directories:
            with self.subTest(network=folder.name):
                net = ET.parse(folder / "network.net.xml")
                rules = set()
                for link in net.findall("connection"):
                    if link.get("from") not in ("v344", "v349"):
                        continue
                    via = net.find(f"edge/lane[@id='{link.get('via')}']")
                    for conflict in link.findall("conflict"):
                        self.assertEqual(float(conflict.get("startPos")), 7.26)
                        self.assertAlmostEqual(float(conflict.get("endPos")) + 7.26,
                                               float(via.get("length")))
                        rules.add((via.get("id"), conflict.get("from"), conflict.get("to"),
                                   conflict.get("fromLane"), conflict.get("toLane")))
                self.assertEqual(rules, {
                    (":302_3_0", "v349", "v348", "0", "0"),
                    (":302_3_0", "v349", "v348", "1", "1"),
                    (":302_0_0", "v344", "v347", "0", "0"),
                    (":302_0_1", "v344", "v347", "0", "0"),
                })
                limits = {(lane.get("id"), key): lane.get(key) for lane in net.findall("edge/lane")
                          if lane.get("id").startswith((":302_", "v349_", "v348_", "v344_", "v347_"))
                          for key in ("changeRight", "changeLeft") if key in lane.attrib}
                self.assertEqual(limits, {(":302_0_0", "changeLeft"): "emergency",
                                          (":302_0_1", "changeRight"): "emergency"})

    def crossing_times(self, folder, lanes, lag):
        routes = ET.Element("routes")
        ET.SubElement(routes, "vType", id="car", length="4.76", width="1.5", minGap="2.5",
                      maxSpeed="15.278", vClass="passenger", speedDev="0", sigma="0")
        vehicles = [(5 + lag, "minor", "v344 v347", 0, 5, 4)]
        vehicles.extend((5, f"main{i}", "v349 v348", i, 82, 8) for i in lanes)
        for depart, name, route, lane, pos, speed in sorted(vehicles):
            v = ET.SubElement(routes, "vehicle", id=name, type="car", depart=str(depart),
                              departLane=str(lane), departPos=str(pos), departSpeed=str(speed))
            ET.SubElement(v, "route", edges=route)
        ET.ElementTree(routes).write(folder / "probe.rou.xml")
        subprocess.run([binary("sumo"), "-c", "scenario.sumocfg", "-r", "probe.rou.xml",
                        "--statistics-output", "stats.xml", "--tripinfo-output", "trips.xml",
                        "--fcd-output", "tracks.xml", "--no-step-log"], check=True, cwd=folder)
        stats = ET.parse(folder / "stats.xml")
        self.assertEqual(stats.find("safety").get("collisions"), "0")
        self.assertEqual(stats.find("teleports").get("total"), "0")
        trips = ET.parse(folder / "trips.xml").findall("tripinfo")
        self.assertCountEqual([v.get("id") for v in trips], [v[1] for v in vehicles])
        self.assertTrue(all(float(v.get("departDelay")) == 0 for v in trips))

        # 'contPos=0' removes an internal waiting junction. A yielding car
        # can still nose onto its connector before reaching the conflict.
        # Compare actual FCD bumper positions within the conflict bounds.
        first, cleared = {}, {}
        for step in ET.parse(folder / "tracks.xml").findall("timestep"):
            t = float(step.get("time"))
            for v in step:
                name, lane, pos = v.get("id"), v.get("lane"), float(v.get("pos"))
                minor = name == "minor"
                length = 29.17 if minor else 28.38
                if lane.startswith(":302_"):
                    self.assertEqual(lane, ":302_3_0" if minor else f":302_0_{name[-1]}")
                elif lane.startswith(("v347_", "v348_")):
                    pos += length
                else:
                    continue
                if pos >= 7.26:
                    first.setdefault(name, t)
                if pos - 4.76 > length - 7.26:
                    cleared.setdefault(name, t)
        self.assertEqual(set(first), {v[1] for v in vehicles})
        self.assertEqual(set(cleared), set(first))
        return first, cleared

    def test_yields_to_either_lane_and_both_staggered(self):
        for folder in self.directories:
            for lanes, lag in [((0,), 0), ((1,), 0), ((0, 1), -1), ((0, 1), 0), ((0, 1), 1)]:
                with self.subTest(network=folder.name, lanes=lanes, lag=lag):
                    first, cleared = self.crossing_times(folder, lanes, lag)
                    for i in lanes:
                        self.assertEqual((first[f"main{i}"], cleared[f"main{i}"]), (7.5, 9.0))
                        self.assertLess(cleared[f"main{i}"], first["minor"])
                    expected = {-1: (10, 12.5), 0: (10.5, 13), 1: (10, 12)}
                    self.assertEqual((first["minor"], cleared["minor"]), expected[lag])

    def test_minor_can_clear_when_priority_traffic_is_distant(self):
        for folder in self.directories:
            with self.subTest(network=folder.name):
                first, cleared = self.crossing_times(folder, (0, 1), -4)
                self.assertEqual((first["minor"], cleared["minor"]), (3.5, 5.0))
                for i in (0, 1):
                    self.assertEqual((first[f"main{i}"], cleared[f"main{i}"]), (7.5, 9.0))
                    self.assertLess(cleared["minor"], first[f"main{i}"])
