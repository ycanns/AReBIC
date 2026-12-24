import unittest

from arebic.paths import path_for


class PathTests(unittest.TestCase):
    def test_original_through_conflict(self):
        # Using the original total arc length should recover its offsets in SI.
        foot = 0.3048
        length = 168.14 * foot
        south = dict(path_for(1, "T", length))
        east = dict(path_for(4, "T", length))
        north = dict(path_for(7, "T", length))
        self.assertEqual(tuple(south), tuple(range(190, 7, -14)))
        self.assertEqual(tuple(east), tuple(range(98, 84, -1)))
        self.assertEqual(south.keys() & east.keys(), {92})
        self.assertAlmostEqual(south[92], 96.08 * foot)
        self.assertAlmostEqual(east[92], 84.07 * foot)
        self.assertTrue(south.keys().isdisjoint(north))

    def test_turn_offsets_scale_to_sumo_length(self):
        left = path_for(1, "L", 27.0)
        self.assertEqual(left[-1], (85, 27.0))
        self.assertEqual([cell for cell, _ in left[5:7]], [120, 119])
        self.assertEqual(left[5][1], left[6][1])
        self.assertAlmostEqual(left[5][1], 27.0 * 78.9153 / 183.5512)
        right = path_for(3, "R", 12.0)
        self.assertEqual(right[-1], (140, 12.0))
        self.assertAlmostEqual(right[4][1], 12.0 * 61.7506 / 111.4912)

    def test_source_irregularities_are_preserved(self):
        self.assertEqual(path_for(8, "T", 20.0)[9][0], 137)
        visits = [d for cell, d in path_for(4, "R", 25.0) if cell == 82]
        self.assertEqual(len(visits), 2)
        self.assertLess(visits[0], visits[1])

    def test_complete_grid(self):
        counts = {"T": (14, 14, 14), "L": (18, 19, 21), "R": (15, 13, 9)}
        for turn, lane_counts in counts.items():
            for detector in range(1, 13):
                with self.subTest(detector=detector, turn=turn):
                    path = path_for(detector, turn, 31.7)
                    self.assertEqual(len(path), lane_counts[(detector - 1) % 3])
                    self.assertTrue(all(1 <= cell <= 196 for cell, _ in path))
                    distances = [d for _, d in path]
                    self.assertGreater(distances[0], 0)
                    self.assertEqual(distances, sorted(distances))
                    self.assertEqual(distances[-1], 31.7)

    def test_invalid_path(self):
        for detector in (0, 13, -1, 1.5):
            with self.assertRaises(ValueError):
                path_for(detector, "L", 30.0)
        with self.assertRaises(ValueError):
            path_for(1, "U", 30.0)
        for length in (0.0, -1.0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                path_for(1, "T", length)
