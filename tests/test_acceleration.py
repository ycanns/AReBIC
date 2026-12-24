"""CPU reference checks for the optional Apple Metal reservation backend."""

from dataclasses import replace
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest

from arebic.controller import Approach, schedule
from arebic.metal import MetalScheduler, _slots
from arebic.network import Movement
from arebic.paths import path_for
from arebic.simulation import Experiment, run


def _movement(detector, turn, length=25.0, speed=10.0):
    return Movement((detector - 1) * 3 + "TLR".index(turn), detector, turn,
                    path_for(detector, turn, length), speed, frozenset())


class MetalPackingTests(unittest.TestCase):
    """These checks run even when Metal is unavailable."""

    def test_first_and_last_visit_share_one_slot(self):
        move = _movement(4, "R")
        visits = [d for cell, d in move.cells if cell == 82]
        self.assertEqual(len(visits), 2)
        self.assertEqual([slot for slot in _slots(move) if slot[0] == 82],
                         [(82, min(visits), max(visits))])

    def test_reserved_lane_slot_and_cell_bounds(self):
        move = _movement(12, "L")
        full = tuple((cell, float(cell)) for cell in range(166, 197))
        self.assertEqual(len(_slots(replace(move, cells=full))), 31)
        for bad in (replace(move, cells=full + ((10, 200.0),)),
                    replace(move, detector=13), replace(move, detector=0),
                    replace(move, cells=((197, 10.0),)), replace(move, cells=((0, 10.0),))):
            with self.assertRaises(ValueError):
                _slots(bad)


@unittest.skipUnless(sys.platform == "darwin", "Metal requires macOS")
class MetalParityTests(unittest.TestCase):
    def setUp(self):
        try:
            self.gpu = MetalScheduler()
        except RuntimeError as exc:
            if "No accessible Metal device" in str(exc) or "requires a 32-thread" in str(exc):
                self.skipTest(str(exc))
            raise
        self.addCleanup(self.gpu.close)

    def compare_plans(self, now, cars, priority):
        cpu = schedule(now, cars, priority)
        gpu = self.gpu(now, cars, priority)
        self.assertEqual(list(cpu), list(gpu))
        for vid, expected in cpu.items():
            actual = gpu[vid]
            self.assertAlmostEqual(actual.arrival, expected.arrival, delta=1e-8)
            self.assertAlmostEqual(actual.delay, expected.delay, delta=1e-8)
            if expected.speed_cap is None:
                self.assertIsNone(actual.speed_cap)
            else:
                self.assertAlmostEqual(actual.speed_cap, expected.speed_cap, delta=1e-8)

    def test_repeated_cell_constrains_both_entry_and_clearance(self):
        single = ((82, 1.0),)
        moves = [replace(_movement(1, "T"), cells=single),
                 _movement(4, "R"), replace(_movement(12, "T"), cells=single)]
        cars = [Approach(str(i), move, i, 60, 10, 10, 8, True)
                for i, move in enumerate(moves)]
        plans = schedule(0, cars)
        self.assertGreater(plans["1"].delay, 0)
        self.assertGreater(plans["2"].delay, plans["1"].delay)
        self.compare_plans(0, cars, {})

    def test_seeded_requests_at_different_buffer_sizes_and_clocks(self):
        rng = random.Random(171)
        sizes = (0, 1, 32, 137, 4, 12, 64, 2, 96, 36)
        for batch, count in enumerate(sizes):
            now = (45.0, 3610.0, 25200.5)[batch % 3]
            cars, priority = [], {}
            for i in range(count):
                move = _movement(i % 12 + 1, "TLR"[i // 12 % 3],
                                 rng.uniform(10, 45), rng.uniform(4, 13))
                car = Approach(str(i), move, now - rng.randrange(15),
                               rng.uniform(0, 91.44), 0 if i % 7 == 0 else rng.uniform(1, 13),
                               rng.uniform(10, 15), rng.uniform(4, 13), i % 4 != 0)
                if i % 3 == 0:
                    priority[car.vehicle] = rng.randrange(2)
                cars.append(car)
            rng.shuffle(cars)
            with self.subTest(batch=batch, count=count):
                self.compare_plans(now, cars, priority)
        self.assertEqual(self.gpu.dispatches, len(sizes) - 1)
        self.assertEqual(self.gpu.requests, sum(sizes))

    def test_sumo_issues_same_commands(self):
        experiment = Experiment(duration=80, penetration=0.6)
        with TemporaryDirectory() as temp:
            cpu_dir, gpu_dir = Path(temp) / "cpu", Path(temp) / "gpu"
            cpu = run(experiment, cpu_dir)
            gpu = run(replace(experiment, backend="metal"), gpu_dir)
            self.assertGreater(gpu["gpu_dispatches"], 0)
            self.assertGreater(gpu["gpu_requests"], 0)
            self.assertGreater(cpu["speed_commands"], 0)
            for key in ("grants", "speed_commands", "arrived", "total_time_loss_s",
                        "collisions", "teleports"):
                self.assertEqual(cpu[key], gpu[key])
            self.assertEqual((cpu_dir / "events.csv").read_bytes(),
                             (gpu_dir / "events.csv").read_bytes())
