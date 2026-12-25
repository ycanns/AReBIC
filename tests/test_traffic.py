"""Entry timing, independent of viewport, reservation state and signal policy."""
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arebic.hourly import manifest
from arebic.traffic import Traffic, _check, _pack


NET = """<net>
  <tlLogic id="J_7"/>
  <junction id="32" type="priority"/>
  <junction id="82" type="priority"/>
  <edge id="a" from="0" to="J_7">
    <lane id="a_0" length="300" shape="0,0 10,10"/>
    <lane id="a_1" length="300"/>
  </edge>
  <edge id=":J_7_0" function="internal"><lane id=":J_7_0_0" length="7"/></edge>
  <edge id=":J_7_1" function="internal"><lane id=":J_7_1_0" length="16"/></edge>
  <edge id="b" from="J_7" to="32"><lane id="b_0" length="250"/></edge>
  <edge id="c" from="32" to="0"><lane id="c_0" length="200"/></edge>
</net>"""


class TrafficTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.net = self.root / "network.net.xml"
        self.net.write_text(NET)

    def test_live_and_compressed_spans_match(self):
        # Simultaneous first appearances and crossings. The second vehicle
        # skips a short internal connection, the third disappears across it.
        paths = [
            ["a_0", "a_1", ":J_7_0_0", ":J_7_1_0", "b_0", "c_0"],
            ["a_0", "a_0", "b_0", "b_0", "b_0", "c_0"],
            [None, "a_0", None, "b_0", None, "c_0"],
        ]
        traffic = Traffic(self.net)
        frames, xml = [], []
        for tick, lanes in enumerate(zip(*paths)):
            vehicles = []
            for i, lane in enumerate(lanes):
                if lane is not None:
                    traffic.observe(f"v{i}", lane, tick)
                    vehicles.append(f'<vehicle id="v{i}" lane="{lane}"/>')
            frames.append([(tick + 1) / 2, 0, None, None, len(vehicles)])
            xml.append(f'<timestep time="{tick / 2}">{"".join(vehicles)}</timestep>')
        with gzip.open(self.root / "fcd.xml.gz", "wt") as file:
            file.write("<fcd-export>" + "".join(xml) + "</fcd-export>")
        expected = dict(lane_km=1.05, entries=[0, 0, 1],
                        junctions={"J_7": [2, 2], "32": [5, 5], "82": []})
        self.assertEqual(traffic.result(), expected)
        self.assertEqual(_pack(self.root, frames, set(expected["junctions"])), expected)

    def test_new_pass_counts_without_new_network_entry(self):
        traffic = Traffic(self.net, {"J_7"})
        for tick, lane in enumerate(("a_0", "b_0", "c_0", "a_0", "b_0")):
            traffic.observe("v", lane, tick)
        self.assertEqual(traffic.result(), dict(lane_km=1.05, entries=[0], junctions={"J_7": [1, 4]}))

    def test_release_matches_each_signal_audit_and_network(self):
        docs = Path(__file__).parents[1] / "docs"
        metadata = manifest(docs, "traffic-data.js", "AREBIC_TRAFFIC_DATA")
        keys = set()
        for stem, lengths in (("hour", dict(va=787.15431, district=87.87763)),
                              ("improved", dict(va=787.10124, district=87.82456))):
            data = manifest(docs, stem + ".js", "AREBIC_" + stem.upper())
            for record in data["records"].values():
                key = ".".join(record["chunks"])
                keys.add(key)
                stats = metadata[key]
                network = record["summary"]["network"]
                self.assertEqual(stats["lane_km"], lengths[network])
                area = data["maps"][network]
                nodes = {n["id"] for n in area["junctions"] + area["priority"]}
                _check(stats, record, nodes)
                for events in [stats["entries"], *stats["junctions"].values()]:
                    self.assertEqual(events, sorted(events))
                    if events:
                        self.assertGreaterEqual(events[0], 0)
                        self.assertLess(events[-1], len(record["frames"]))
        self.assertEqual(set(metadata), keys)
        self.assertEqual(len(keys), 10)
