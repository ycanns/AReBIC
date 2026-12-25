"""Regression checks for per-signal AReBIC geometry on both VA extents."""

from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic.regional import build_region
from arebic.simulation import Experiment, binary
from arebic.va_geometry import _cells, _overlap, load_junctions


def _indexed(junction):
    return {move.index: move for group in junction.movements.values() for move in group}


class RegionalGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        cls.nodes = {}
        for network in ("va", "district"):
            directory = cls.base / network
            build_region(directory, Experiment(network=network, mode="fixed", duration=1),
                         binary("netconvert"))
            cls.nodes[network] = load_junctions(directory / "network.net.xml")

    def test_all_signals_and_lane_parts_are_resolved(self):
        for key, count, links, detectors, internal, maximum in (
                ("va", 51, 756, 367, 992, 16), ("district", 11, 133, 63, 167, 8)):
            with self.subTest(network=key):
                nodes = self.nodes[key]
                self.assertEqual(len(nodes), count)
                self.assertEqual(sum(node.size for node in nodes.values()), links)
                self.assertEqual(sum(len(node.incoming) for node in nodes.values()), detectors)
                self.assertEqual(max(len(node.incoming) for node in nodes.values()), maximum)
                self.assertEqual(sum(len(node.internal) for node in nodes.values()), internal)
                for jid, node in nodes.items():
                    self.assertEqual(jid, node.id)
                    self.assertEqual(set(node.internal.values()), set(range(node.size)))
                    self.assertEqual(len(node.movements), node.size)
                    by_lane = defaultdict(set)
                    for (lane, dest), group in node.movements.items():
                        self.assertEqual(len(group), 1)
                        self.assertGreater(node.incoming[lane], 0)
                        self.assertTrue(any(out.rsplit("_", 1)[0] == dest for out in node.outgoing))
                        by_lane[lane].add(group[0].detector)
                    self.assertEqual(set(by_lane), set(node.incoming))
                    self.assertTrue(all(len(ids) == 1 for ids in by_lane.values()))
                    self.assertEqual(set.union(*by_lane.values()), set(range(1, len(by_lane) + 1)))

    def test_grid_paths_have_full_length_and_minimum_speed(self):
        for name, nodes in self.nodes.items():
            root = ET.parse(self.base / name / "network.net.xml")
            lanes = {l.attrib["id"]: l.attrib for l in root.iter("lane")}
            for node in nodes.values():
                moves = _indexed(node)
                self.assertEqual(set(moves), set(range(node.size)))
                for i, m in moves.items():
                    parts = [lanes[k] for k, link in node.internal.items() if link == i]
                    cells, offsets = zip(*m.cells)
                    self.assertTrue(all(1 <= cell <= 196 for cell in cells))
                    self.assertLessEqual(len(cells), 31)
                    self.assertEqual(offsets[0], 0)
                    self.assertEqual(tuple(sorted(offsets)), offsets)
                    self.assertAlmostEqual(offsets[-1], sum(float(l["length"]) for l in parts))
                    self.assertEqual(m.speed_limit, min(float(l["speed"]) for l in parts))
                    self.assertNotIn(i, m.foes)
                    self.assertTrue(all(i in moves[other].foes for other in m.foes))

    def test_extra_conflicts_and_split_turn(self):
        for nodes in self.nodes.values():
            j = nodes["46"]
            left, = j.movements["v32_0", "v196"]
            self.assertEqual((left.index, left.turn), (9, "L"))
            self.assertEqual(j.internal[":46_9_0"], 9)
            self.assertEqual(j.internal[":46_26_0"], 9)
            self.assertIn(10, left.foes)  # Same approach, adjacent lane continuing straight.
        # At the oblique VA junction 132 these paths physically intersect.
        self.assertIn(10, _indexed(self.nodes["va"]["132"])[0].foes)

    def test_district_translation_preserves_movements(self):
        # netconvert applies a different Cartesian origin to each extent.
        for jid, district in self.nodes["district"].items():
            regional = self.nodes["va"][jid]
            self.assertEqual(set(regional.movements), set(district.movements))
            for key, (move,) in district.movements.items():
                other, = regional.movements[key]
                self.assertEqual(move.foes, other.foes)
                self.assertEqual([cell for cell, _ in move.cells],
                                 [cell for cell, _ in other.cells])
                for (_, d), (_, other_d) in zip(move.cells, other.cells):
                    self.assertAlmostEqual(d, other_d)

    def test_request_indices_are_independent_of_signals(self):
        # The request for signal 2 conflicts with signal 0 in one direction
        # only. Three parallel paths are separated by 5 m and never converge.
        root = ET.Element("net")
        program = ET.SubElement(root, "tlLogic", id="X")
        ET.SubElement(program, "phase", state="rrr")
        node = ET.SubElement(root, "junction", id="X", intLanes=":X_2_0 :X_0_0 :X_1_0")
        for i, mask in enumerate(("010", "000", "000")):
            ET.SubElement(node, "request", index=str(i), foes=mask)
            for edge in (f"src_{i}", f":X_{i}", f"dest_{i}"):
                ET.SubElement(root, "lane", id=edge + "_0", length="8", speed="10",
                              shape=f"0,{5 * i} 8,{5 * i}")
            attrs = dict(to=f"dest_{i}", fromLane="0", toLane="0", dir="s")
            ET.SubElement(root, "connection", {"from": f"src_{i}"}, **attrs,
                          via=f":X_{i}_0", tl="X", linkIndex=str(i))
            ET.SubElement(root, "connection", {"from": f":X_{i}"}, **attrs)
        path = self.base / "shuffled.net.xml"
        ET.ElementTree(root).write(path)
        m = _indexed(load_junctions(path)["X"])
        self.assertEqual((m[0].foes, m[1].foes, m[2].foes), ({2}, set(), {0}))
        root.find("connection[@tl]").set("linkIndex", "2")
        ET.ElementTree(root).write(path)
        with self.assertRaisesRegex(ValueError, "Shared signal index"):
            load_junctions(path)


class PolylineTests(unittest.TestCase):
    def test_clockwise_corner_and_long_segment(self):
        cells = _cells([(0, 0, 0), (14, 14, 28), (14, 13, 29)], (0, 0, 1))
        self.assertEqual(cells[:-1], tuple((1 + 15 * i, 2 * i) for i in range(14)))
        self.assertEqual(cells[-1], (196, 29))

    def test_crossing_parallel_and_close_bypass(self):
        horizontal = [(0, 0, 0), (10, 0, 10)]
        self.assertTrue(_overlap(horizontal, [(5, -5, 0), (5, 5, 10)]))
        self.assertTrue(_overlap(horizontal, [(4, 1.5, 0), (9, 1.5, 5)]))
        self.assertFalse(_overlap(horizontal, [(0, 3.5, 0), (10, 3.5, 10)]))
