"""Approach distances, route intent, ambiguous junctions and SUMO via lanes."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import xml.etree.ElementTree as ET

import traci
import traci.constants as tc

from arebic.regional import build_region
from arebic.simulation import Experiment, binary
from arebic.upstream import Upstream
from arebic.va_geometry import load_junctions


def sample(lane, pos, route, at=0):
    return {tc.VAR_LANE_ID: lane, tc.VAR_LANEPOSITION: pos,
            tc.VAR_EDGES: route, tc.VAR_ROUTE_INDEX: at}


def chain(extra="", state="M", signal=""):
    # A split internal lane, then a second short approach without a via.
    net = ET.fromstring(f"""
        <net>
            <lane id="a_0" length="100"/>
            <lane id=":n_0_0" length="2"/>
            <lane id=":n_1_0" length="3"/>
            <lane id="b_0" length="20"/>
            <lane id="stop_0" length="30"/>
            <connection from="a" to="b" fromLane="0" toLane="0" via=":n_0_0"
                        state="{state}" tl="{signal}"/>
            <connection from=":n_0" to="b" fromLane="0" toLane="0" via=":n_1_0"/>
            <connection from=":n_1" to="b" fromLane="0" toLane="0"/>
            <connection from="b" to="stop" fromLane="0" toLane="0"/>
            {extra}
        </net>
    """)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "net.xml"
        ET.ElementTree(net).write(path)
        return Upstream(path, {"J": SimpleNamespace(incoming={"stop_0": 30.})})


class UpstreamTests(unittest.TestCase):
    def test_multiple_edges_and_split_internal_distance(self):
        u = chain()
        self.assertEqual({k: v.offset for k, v in u.links.items()},
                         {"b_0": 30, ":n_1_0": 50, ":n_0_0": 53, "a_0": 55})
        route = ["prior", "a", "b", "stop", "next", "last"]
        for lane, at, pos, expected in (("a_0", 1, 90, 65), (":n_0_0", 1, 1, 54),
                                        (":n_1_0", 1, 2, 51), ("b_0", 2, 12, 38)):
            self.assertEqual(u.resolve(sample(lane, pos, route, at)), ("stop_0", expected, "next"))
        self.assertIsNone(u.resolve(sample("a_0", 63, route, 1)))
        self.assertIsNone(u.resolve(sample("stop_0", 15, route, 3)))
        self.assertIsNone(u.resolve(sample(":n_0_0", 1, route, 2)))

    def test_invalid_routes_and_terminating_trips(self):
        u = chain()
        for route in (("a",), ("a", "b", "stop"), ("a", "x", "stop", "next"),
                      ("m", "b", "stop", "next"), ("a", "b", "other", "next")):
            self.assertIsNone(u.resolve(sample("a_0", 80, route)))
        for at in (-1, 8):
            self.assertIsNone(u.resolve(sample("a_0", 80, ("a", "b", "stop", "next"), at)))

    def test_no_extension_across_branch_merge_yield_or_signal(self):
        for options in (
            dict(extra='<connection from="a" to="other" fromLane="0" toLane="0"/>'),
            dict(extra='<connection from="a" to="b" fromLane="0" toLane="1"/>'),
            dict(extra='<connection from="a" to="b" fromLane="1" toLane="0"/>'),
            dict(extra='<connection from=":n_0" to="b" fromLane="0" toLane="1"/>'),
            dict(state="m"), dict(signal="A"),
        ):
            with self.subTest(options=options):
                self.assertEqual(set(chain(**options).links), {"b_0"})

    def test_va_continuations_include_both_parallel_lanes_at_67(self):
        for name, count, targets in (("va", 60, 33), ("district", 11, 6)):
            with self.subTest(network=name), TemporaryDirectory() as temp:
                path = Path(temp) / "network.net.xml"
                build_region(path.parent, Experiment(network=name, duration=2), binary("netconvert"))
                nodes = load_junctions(path)
                u = Upstream(path, nodes)
                self.assertEqual(len(u.links), count)
                self.assertEqual(len({x.target for x in u.links.values()}), targets)
                self.assertFalse(any(u.links.keys() & node.incoming.keys() for node in nodes.values()))
                self.assertFalse(any(u.links.keys() & node.internal.keys() for node in nodes.values()))
                for i in (0, 1):
                    lane = f"v78_{i}"
                    route = ("v78", "v75", "v72")
                    self.assertEqual(u.resolve(sample(lane, 31.22, route)), (f"v75_{i}", 91.44, "v72"))
                    self.assertIsNone(u.resolve(sample(lane, 31.21, route)))
                if name == "district":
                    self.check_via(path, u)

    def check_via(self, path, u):
        # Cross :100 at 2 m/s to sample its 0.44 m long internal lane.
        traci.start([binary("sumo"), "--net-file", str(path), "--no-step-log",
                     "--duration-log.disable", "--step-length", "0.1"], numRetries=5)
        try:
            traci.route.add("in", ["v78", "v75", "v46"])
            traci.vehicle.add("car", "in", departLane="0", departPos="93", departSpeed="2")
            traci.simulationStep()
            traci.vehicle.subscribe("car", [tc.VAR_LANE_ID, tc.VAR_LANEPOSITION,
                                            tc.VAR_ROUTE_INDEX, tc.VAR_EDGES])
            traci.vehicle.setSpeed("car", 2.)
            seen = set()
            for step in range(1, 11):
                traci.simulationStep()
                data = traci.vehicle.getSubscriptionResults("car")
                lane = data[tc.VAR_LANE_ID]
                seen.add((lane, data[tc.VAR_ROUTE_INDEX]))
                if lane == "v75_0":
                    self.assertIsNone(u.resolve(data))
                    continue
                target, distance, exit_edge = u.resolve(data)
                self.assertEqual((target, exit_edge), ("v75_0", "v46"))
                self.assertAlmostEqual(distance, 29.66 - step * .2)
            self.assertEqual(seen, {("v78_0", 0), (":100_0_0", 0), ("v75_0", 1)})
        finally:
            traci.close()
