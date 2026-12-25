"""Independent grants for separated left and right turns on the single map."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic.controller import Admission, Approach
from arebic.network import Network
from arebic.orchestration import RequestGate
from arebic.scenario import build_scenario
from arebic.simulation import Experiment, binary, run
from arebic.turns import separated


class TurnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        build_scenario(directory, 120, 1, netconvert=binary("netconvert"))
        path = directory / "network.net.xml"
        cls.moves = Network.load(path).movements
        with patch("arebic.network.separated", return_value=False):
            cls.original = Network.load(path).movements

    def test_only_twelve_disjoint_pairs_lose_their_lock(self):
        exemptions = set()
        for a, first in self.moves.items():
            for b, second in self.moves.items():
                self.assertEqual(second.index in first.foes, first.index in second.foes)
                if second.index in self.original[a].foes and second.index not in first.foes:
                    if first.turn == "L":
                        exemptions.add((a, b))
                    self.assertEqual({first.turn, second.turn}, {"L", "R"})
                    self.assertTrue(set(dict(first.cells)).isdisjoint(dict(second.cells)))
        self.assertEqual(exemptions, {
            ((f"{left}_in_{i}", dest + "_out"), (f"{right}_in_{j}", dest + "_out"))
            for left, right, dest in ("WEN", "EWS", "NSE", "SNW")
            for i, j in ((2, 0), (2, 1), (1, 0))})

    def test_swept_body_and_gaps_on_split_turns(self):
        first = [(0., 0.), (1., 0.), (1., 0.), (5., 0.)]
        second = [(0., 3.), (5., 3.)]
        self.assertTrue(separated(first, second))
        self.assertTrue(separated(second, first))
        self.assertFalse(separated(first, [(0., 2.), (5., 2.)]))
        self.assertFalse(separated(first, [(0., 4.), (2., -1.), (5., 4.)]))
        # Front alone stays > 2 m away. The rear overhang of this short
        # segment reaches across the dividing line.
        self.assertFalse(separated(first, [(4., 3.), (5., 5.)]))
        self.assertFalse(separated(first, [(5., 3.)] * 2))
        self.assertFalse(separated(first, first))

    def test_links_35_and_9_can_coexist_but_merges_and_crossings_wait(self):
        left = self.moves["W_in_2", "N_out"]
        right = self.moves["E_in_0", "N_out"]
        self.assertEqual((left.index, right.index), (35, 9))
        self.assertIn(9, self.original["W_in_2", "N_out"].foes)
        for gate in (Admission(), RequestGate(.5)):
            gate.active = {"v28": left}
            for lane in (2, 1, 0):
                turn = self.moves[f"E_in_{lane}", "N_out"]
                car = Approach("v37", turn, 52.5, 1., 0., 13.89, 4.76, True)
                granted, _ = gate.update(89., [car], {"v28"})
                self.assertEqual(granted, set() if lane == 2 else {"v37"})
        # A left turn from the outer lane crosses a right turn into the inner one.
        self.assertIn(self.moves["E_in_2", "N_out"].index, self.moves["W_in_0", "N_out"].foes)

    def test_live_single_request_replay(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            summary = run(Experiment(orchestrate=True), directory, replay=True)
            self.assertEqual((summary["collisions"], summary["teleports"]), (0, 0))
            with (directory / "events.csv").open() as events:
                grants = {e["vehicle"]: float(e["time_s"]) for e in csv.DictReader(events)
                          if e["event"] == "grant"}
            frames = json.loads((directory / "replay.json").read_text())["frames"]
            self.assertEqual(grants["v28"], grants["v37"])
            self.assertTrue(any({v[0]: v[8] for v in vehicles if v[0] in {"v28", "v37"} and v[6]}
                                == {"v28": ":J_35_0", "v37": ":J_9_0"} for _, _, vehicles in frames))
