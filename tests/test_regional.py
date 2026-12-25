"""VA first-hour routing checks and short SUMO/TraCI runs for both extents."""

from collections import Counter, defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic.import_va import DATA
from arebic.regional import _paths, _selected
from arebic.simulation import Experiment, run


class RegionalPathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = json.loads(DATA.read_text(encoding="utf8"))

    def test_lane_connections_join_at_the_same_node(self):
        edges = self.graph["edges"]
        self.assertEqual(len(self.graph["movements"]), 1940)
        for a, b, source, target in self.graph["movements"]:
            self.assertEqual(edges[a][1], edges[b][0], (a, b))
            self.assertIn(source, range(edges[a][2]), (a, b))
            self.assertIn(target, range(edges[b][2]), (a, b))

    def test_hourly_demand_and_directed_routes(self):
        graph = self.graph
        va = _selected(graph, "va")
        district = _selected(graph, "district")
        self.assertEqual(va, set(graph["edges"]))
        self.assertTrue(district < va)
        self.assertEqual((len(va), len(district)), (678, 120))
        self.assertEqual(sum(n for _, _, n in graph["demand"]), 17369)
        turns = {(a, b) for a, b, _, _ in graph["movements"]}
        for selected, volume, routes, outside in ((va, 17071, 853, 0), (district, 6494, 54, 10577)):
            with self.subTest(volume=volume):
                demand, excluded = _paths(graph, selected)
                self.assertEqual((sum(demand.values()), len(demand)), (volume, routes))
                self.assertEqual(excluded["intrazonal"], 298)
                self.assertEqual(excluded["outside"], outside)
                self.assertEqual(excluded["unreachable"], 0)
                self.assertEqual(sum(demand.values()) + sum(excluded.values()), 17369)
                for path in demand:
                    self.assertGreaterEqual(len(path), 2)
                    self.assertTrue(set(path) <= selected, path)
                    self.assertTrue(set(zip(path, path[1:])) <= turns, path)
                if selected == va:
                    expected, observed = Counter(), Counter()
                    for origin, target, count in graph["demand"]:
                        if origin != target:
                            expected[origin, target] += count
                    for path, count in demand.items():
                        observed[path[0], path[-1]] += count
                    self.assertEqual(observed, expected)

    def test_district_reentry_keeps_only_longest_contiguous_segment(self):
        graph = {
            "nodes": [(x, 0) for x in (0, 1, 2, 3, 7, 10)],
            "edges": {name: (i, i + 1, 1, []) for i, name in enumerate("abcde")},
            "movements": [(a, b, 0, 0) for a, b in zip("abcd", "bcde")],
            "demand": [("a", "e", 7), ("d", "e", 2), ("e", "a", 3)],
        }
        demand, excluded = _paths(graph, set("abde"))
        self.assertEqual(demand, {("d", "e"): 9})
        self.assertEqual(excluded, {"unreachable": 3})

    def test_regions_accept_distributed_control_and_reject_single_junction_timing(self):
        for network in ("va", "district"):
            with self.subTest(network=network):
                Experiment(network=network, mode="fixed").validate()
                Experiment(network=network, mode="arebic").validate()
                with self.assertRaises(ValueError):
                    Experiment(network=network, mode="fixed", greens=(11, 12, 13, 14)).validate()


class RegionalSimulationTests(unittest.TestCase):
    def assert_lane_stages(self, net):
        lanes = defaultdict(dict)
        for c in net.findall("connection[@tl]"):
            attrs = c.attrib
            lanes[attrs["tl"]][int(attrs["linkIndex"])] = (attrs["from"], attrs["fromLane"])
        for program in net.findall("tlLogic"):
            by_index = lanes[program.attrib["id"]]
            served = Counter()
            for phase in program.findall("phase"):
                green = [i for i, colour in enumerate(phase.attrib["state"]) if colour in "Gg"]
                if green:
                    self.assertEqual(len({by_index[i] for i in green}), 1)
                    served.update(green)
            self.assertEqual(served, Counter(by_index.keys()))

    def test_regional_fixed_runs_and_replays(self):
        for name, requested, hourly in (("va", 284, 17071), ("district", 101, 6494)):
            with self.subTest(network=name), TemporaryDirectory() as temp:
                directory = Path(temp)
                exp = Experiment(network=name, mode="fixed", duration=60, seed=1, penetration=0.5)
                stats = run(exp, directory, replay=True)
                self.assertEqual(stats["requested"], requested)
                self.assertGreater(stats["departed"], 0)
                self.assertEqual(requested, stats["not_departed"] + stats["departed"])
                self.assertEqual(stats["departed"], stats["in_network"] + stats["arrived"])
                self.assertEqual(stats["arrived"],
                                 len(ET.parse(directory / "tripinfo.xml").findall("tripinfo")))
                for field in ("collisions", "teleports", "grants", "speed_commands", "releases"):
                    self.assertEqual(stats[field], 0, field)

                net = ET.parse(directory / "network.net.xml")
                if name == "va":
                    movement = net.find("connection[@from='v546'][@to='v412']")
                    self.assertEqual(movement.get("fromLane"), "1")
                    internal = net.find("connection[@from=':335_1']")
                    self.assertIsNotNone(internal)
                    self.assertIsNone(internal.get("via"))
                info = json.loads((directory / "network.json").read_text(encoding="utf8"))
                self.assertEqual(info["hourly_volume"], hourly)
                self.assertGreater(info["signals"], 0)
                self.assertEqual(info["signals"], len(net.findall("tlLogic")))
                self.assert_lane_stages(net)
                turns = {(c.attrib["from"], c.attrib["to"]) for c in net.iter("connection")}
                demand = ET.parse(directory / "demand.rou.xml")
                self.assertEqual(len(demand.findall("vehicle")), requested)
                self.assertEqual(len(demand.findall("route")), info["routes"])
                for route in demand.findall("route"):
                    edges = route.attrib["edges"].split()
                    self.assertTrue(set(zip(edges, edges[1:])) <= turns, route.attrib["id"])

                replay = json.loads((directory / "replay.json").read_text(encoding="utf8"))
                self.assertEqual((replay["network"], replay["mode"]), (name, "fixed"))
                self.assertEqual(replay["summary"], stats)
                self.assertEqual(len(replay["lanes"]), len(net.findall("edge/lane")))
                self.assertEqual(len(replay["frames"]), 120)
                time, arrived, active = replay["frames"][-1]
                self.assertEqual((time, arrived, len(active)),
                                 (60, stats["arrived"], stats["in_network"]))
                self.assertEqual({vehicle[5] for vehicle in active}, {True, False})
                self.assertFalse(any(vehicle[6] for vehicle in active))
