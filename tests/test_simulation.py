"""End-to-end tests require the SUMO wheel and a local TraCI TCP socket."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arebic.network import Network
from arebic.simulation import Experiment, run


class SimulationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def test_mixed_traffic_and_paired_baseline(self):
        active = self.directory / "controlled"
        fixed = self.directory / "fixed"
        result = run(Experiment(duration=100, penetration=0.5), active, replay=True)
        baseline = run(Experiment(duration=100, penetration=0.5, mode="fixed"), fixed)
        self.assertEqual((active / "demand.rou.xml").read_bytes(),
                         (fixed / "demand.rou.xml").read_bytes())
        for s in (result, baseline):
            self.assertEqual(s["collisions"], 0)
            self.assertEqual(s["teleports"], 0)
            self.assertGreater(s["arrived"], 0)
            self.assertEqual(s["requested"], s["arrived"] + s["in_network"] + s["not_departed"])
        self.assertEqual(baseline["speed_commands"], 0)
        self.assertEqual(baseline["grants"], 0)
        self.assertGreater(result["speed_commands"], 0)
        self.assertGreater(result["releases"], 0)

        with (active / "events.csv").open(newline="") as stream:
            events = list(csv.DictReader(stream))
        self.assertTrue(all(row["cv"] == "1" for row in events if row["event"] == "advice"))
        self.assertEqual({row["cv"] for row in events if row["event"] == "grant"}, {"0", "1"})
        self.assertEqual([row["detector"] for row in events
                          if row["vehicle"] == "v0" and row["event"] == "checkpoint"],
                         ["105", "6005", "7005", "8005"])
        replay = json.loads((active / "replay.json").read_text())
        self.assertEqual(len(replay["frames"]), 200)
        self.assertEqual(replay["summary"], result)
        self.assertEqual(replay["frames"][-1][0:2], [100.0, result["arrived"]])

        net = Network.load(active / "network.net.xml")
        s = net.movements["S_in_2", "N_out"]
        e = net.movements["E_in_2", "W_out"]
        n = net.movements["N_in_2", "S_out"]
        self.assertEqual((s.detector, e.detector, n.detector), (1, 4, 7))
        self.assertIn(e.index, s.foes)
        self.assertIn(s.index, e.foes)
        self.assertNotIn(n.index, s.foes)
        self.assertEqual(net.movements["W_in_0", "S_out"].turn, "R")
        self.assertEqual(net.movements["S_in_0", "W_out"].turn, "L")

    def test_no_equipped_cars(self):
        result = run(Experiment(duration=65, penetration=0.0, seed=7), self.directory)
        self.assertEqual(result["speed_commands"], 0)
        self.assertGreater(result["grants"], 0)
        self.assertEqual(result["collisions"], 0)

    def test_empty_horizon(self):
        result = run(Experiment(duration=2, scale=0.0), self.directory)
        self.assertEqual(result["arrived"], 0)
        self.assertIsNone(result["mean_duration_s"])
        self.assertEqual(result["total_duration_s"], 0)
