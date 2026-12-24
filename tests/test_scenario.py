from collections import Counter
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from arebic.scenario import _demand, _speed_factor, build_scenario


def _binary(name):
    return shutil.which(name, path=str(Path(sys.executable).parent)) or shutil.which(name)


class DemandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def trips(self, duration, seed=13, scale=1.0, penetration=1.0):
        _demand(self.directory, duration, seed, scale, penetration)
        routes = ET.parse(self.directory / "demand.rou.xml")
        return [vehicle.attrib for vehicle in routes.findall("vehicle")]

    def test_two_hour_od_matrices(self):
        trips = self.trips(7500)
        times = [float(vehicle["depart"]) for vehicle in trips]
        self.assertEqual(times, sorted(times))
        self.assertTrue(all(0 <= t < 7200 for t in times))
        first = Counter(v["route"] for v in trips if float(v["depart"]) < 3600)
        second = Counter(v["route"] for v in trips if float(v["depart"]) >= 3600)
        self.assertEqual((sum(first.values()), sum(second.values())), (4410, 18400))
        self.assertEqual((first["S_E"], first["N_W"], first["W_N"]), (700, 800, 80))
        self.assertEqual((second["S_E"], second["N_W"], second["W_N"]), (1000, 1800, 1300))
        self.assertEqual(len(self.trips(3600, scale=0.5)), 2205)

    def test_seeded_horizon_and_penetration(self):
        full = self.trips(400)
        short = self.trips(120)
        self.assertEqual(short, [v for v in full if float(v["depart"]) < 120])
        self.assertNotEqual(short, self.trips(120, seed=14))
        self.assertEqual({v["type"] for v in short}, {"cv"})
        for fraction, types in ((0, {"human"}), (0.5, {"human", "cv"})):
            mixed = self.trips(120, penetration=fraction)
            self.assertEqual({v["type"] for v in mixed}, types)
            self.assertEqual([dict(v, type="cv") for v in mixed], short)

    def test_speed_distribution_8(self):
        for probability, kmh in ((0, 45), (0.425, 47.5), (0.85, 50), (1, 55)):
            self.assertAlmostEqual(50 * _speed_factor(probability), kmh)

    def test_invalid_parameters_before_generation(self):
        for options in ({"duration": 0}, {"scale": -1}, {"scale": float("inf")},
                        {"penetration": 1.1}, {"step_length": 0}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                build_scenario(self.directory, **dict({"duration": 90, "seed": 2}, **options))
        self.assertEqual(list(self.directory.iterdir()), [])


@unittest.skipUnless(_binary("netconvert") and _binary("sumo"), "SUMO tools unavailable")
class SumoNetworkTests(unittest.TestCase):
    def test_fixed_cycle_and_portable_scenario(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "scenario with spaces"
            config = build_scenario(directory, 180, seed=1, netconvert=_binary("netconvert"))
            net = ET.parse(directory / "network.net.xml")
            links = net.findall("connection[@tl='J']")
            self.assertEqual({int(c.get("linkIndex")) for c in links}, set(range(36)))
            self.assertEqual(len(links), 36)
            for link in links:
                index = int(link.get("linkIndex"))
                self.assertEqual(link.get("from"), "NESW"[index // 9] + "_in")
                self.assertEqual(link.get("fromLane"), str(index // 3 % 3))
                self.assertEqual(link.get("toLane"), link.get("fromLane"))
                self.assertEqual(link.get("dir"), "rsl"[index % 3])

            phases = net.findall("tlLogic[@id='J']/phase")
            self.assertEqual(sum(float(p.get("duration")) for p in phases), 78)
            requests = net.findall("junction[@id='J']/request")
            for phase in phases:
                state = phase.get("state")
                self.assertEqual(len(state), 36)
                # No pair of conflicting links may both have priority green.
                for request in requests:
                    if state[int(request.get("index"))] == "G":
                        for signal, foe in zip(state, reversed(request.get("foes"))):
                            self.assertFalse(signal == "G" and foe == "1")
            self.assertTrue(all(any(p.get("state")[i] in "Gg" for p in phases)
                                for i in range(36)))

            result = subprocess.run(
                [_binary("sumo"), "-c", str(config), "--no-step-log",
                 "--tripinfo-output", str(directory / "trips.xml")],
                capture_output=True, text=True, check=True, timeout=30,
            )
            self.assertNotIn("collision", result.stderr.lower())
            self.assertNotIn("teleport", result.stderr.lower())
            self.assertTrue(ET.parse(directory / "trips.xml").findall("tripinfo"))
