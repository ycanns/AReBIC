"""Synthetic TRANSYT records and reports for the single-junction timing adapter."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from arebic.transyt import load_transyt


REPORT = """ System Cycle Length = 95 Seconds
 Intersection    1   Pretimed - Splits are fixed
 Intersection    2   Pretimed - Splits Optimized
 Phase Start (No.):      1         2         3         4
 Splits      (sec):     12        33        20        30
 Intersection    3   Pretimed - Splits Optimized
 Phase Start (No.):      1         2
 Splits      (sec):     35        60
"""


def _card(*fields):
    return "".join(f"{value:5d}" for value in fields)


def _input():
    return "\r\n".join([
        "--- Run Control ---",
        _card(-1, 80, 100, 5),
        "--- Timing Data ---",
        _card(14, 2, 7, 1, 7, 3, 2, 28, 3, 2, 15, 3, 2, 25, 3, 0),
        _card(18, 2, 2),
        _card(21, 2, 1, 1, 2, 3, 10, 1001, -1002),
        _card(22, 2, 4, 4, 5, 6, 18),
        _card(23, 2, 7, 7, 8, 9, 15),
        _card(24, 2, 10, 10, 11, 12, 12),
    ])


class TransytTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def _write(self, name, content):
        target = self.root / name
        target.write_bytes(content.encode("ascii"))
        return target

    def test_tof_select_and_map_to_sumo_stages(self):
        path = self._write("demo.ToF", REPORT)
        timing = load_transyt(path, node=2, order=(4, 2, 1, 3))
        self.assertEqual((timing.source, timing.node), ("TOF", 2))
        self.assertEqual(timing.order, (4, 2, 1, 3))
        self.assertEqual(timing.splits, (30, 33, 12, 20))
        self.assertEqual(timing.minimum_splits, (0, 0, 0, 0))
        self.assertEqual(timing.greens, (25, 28, 7, 15))
        self.assertEqual(timing.cycles, (95,))
        self.assertEqual(timing.cycle, sum(timing.greens) + 4 * (3 + 2))

    def test_interval_continuation_and_cycle_search(self):
        path = self._write("cards.tin", _input())
        timing = load_transyt(path, node=2, order=(2, 3, 4, 1))
        self.assertEqual(timing.source, "TIN")
        self.assertEqual(timing.cycles, (80, 85, 90, 95, 100))
        self.assertEqual(timing.cycle, 95)
        self.assertEqual(timing.greens, (28, 15, 25, 7))
        self.assertEqual(timing.minimum_splits, (18, 15, 12, 10))

    def test_split_includes_fixed_green_and_preserves_total_without_red(self):
        cards = [_card(1, 90, 90, 0), _card(14, 1, 0, 1, 10, 3, 17, 3, 22, 3, 20, 9, 3)]
        for i in range(4):
            start = 1 + 2 * i
            cards.append(_card(21 + i, 1, start, start, start + 1 + (i == 3), 0, 10))
        timing = load_transyt(self._write("demo.tin", "\n".join(cards)))
        self.assertEqual(timing.splits, (13, 20, 25, 32))
        self.assertEqual(timing.greens, (8, 15, 20, 27))
        self.assertEqual(timing.cycles, (90,))

    def test_no_implicit_fallback_to_a_different_node_or_phase_count(self):
        path = self._write("demo.TOF", REPORT)
        for node in (0, 1, 3, 4):
            with self.subTest(node=node), self.assertRaises(ValueError):
                load_transyt(path, node)
        for order in ((1, 1, 3, 4), (1, 2, 3), (0, 1, 2, 3)):
            with self.subTest(order=order), self.assertRaises(ValueError):
                load_transyt(path, 2, order)

    def test_reject_ambiguous_or_unsupported_reports(self):
        for report in (REPORT * 2, REPORT.replace("Pretimed", "Actuated"),
                       REPORT.replace("95", "100"), REPORT.replace("12", "5").replace("33", "40")):
            with self.subTest(report=report), self.assertRaises(ValueError):
                load_transyt(self._write("invalid.tof", report), 2)

    def test_reject_malformed_or_incomplete_input(self):
        for old, new in (
            (_card(18, 2, 2), ""),  # lost last interval
            (_card(18, 2, 2), _card(18, 2, 2, 1)),  # unused interval
            (_card(-1, 80, 100, 5), _card(1, 80, 100, 0)),
            (_card(22, 2, 4), _card(22, 2, 3)),  # overlapping phases
            (_card(22, 2, 4, 4, 5, 6, 18), _card(22, 2, 4, 4, 5, 6, 34)),
        ):
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                load_transyt(self._write("invalid.tin", _input().replace(old, new)), 2)

    def test_zip_prefers_report_and_never_extracts_members(self):
        path = self.root / "demo.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("sub/demo.tin", _input())
        self.assertEqual(load_transyt(path, 2).source, "TIN")
        with ZipFile(path, "a") as archive:
            archive.writestr("sub/demo.TOF", REPORT)
        self.assertEqual(load_transyt(path, 2).source, "TOF")
        self.assertEqual(list(self.root.iterdir()), [path])
        with ZipFile(path, "a") as archive:
            archive.writestr("sub/another.tof", REPORT)
        with self.assertRaisesRegex(ValueError, "Multiple"):
            load_transyt(path, 2)
