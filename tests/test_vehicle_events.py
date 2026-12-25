"""Verify archived, per-vehicle signal markers against independent entry data."""

import base64
from collections import Counter
import gzip
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from arebic.hourly import manifest
from arebic.vehicle_events import _check, _controller_events, _pack, _signal_entries


class VehicleEventTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_logged_detection_regrants_revisits_and_open_approach(self):
        events = self.root / "events.csv"
        events.write_text("""time_s,vehicle,event,detector,junction
0.5,v12,checkpoint,101,67
0.5,v12,checkpoint,6001,67
0.5,v12,checkpoint,7001,67
0.5,v12,grant,,67
1.0,v12,grant,,67
1.0,v2,checkpoint,102,67
1.5,v12,checkpoint,8001,67
2.0,v12,checkpoint,103,67
2.0,v12,grant,,67
2.5,v12,checkpoint,8003,67
""")
        summary = dict(mode="arebic", requested=20, grants=3, grants_by_signal={"67": 3})
        (self.root / "summary.json").write_text(json.dumps(summary))
        frames = [[(i + 1) / 2] for i in range(5)]
        record = dict(summary=summary, frames=frames, stops={"67": {"entries": 2}})
        traffic = {"junctions": {"67": [2, 4]}}
        raw = base64.b64decode(_pack(self.root, record, traffic), validate=True)
        self.assertEqual(list(struct.iter_unpack("<HHHH", raw)), [
            (2, 1, 67, 0), (12, 0, 67, 0), (12, 0, 67, 1), (12, 1, 67, 1),
            (12, 2, 67, 2), (12, 3, 67, 0), (12, 3, 67, 1), (12, 4, 67, 2)])
        # Equal totals with a different crossing frame must fail.
        traffic["junctions"]["67"][0] = 1
        with self.assertRaisesRegex(ValueError, "differ from FCD"):
            _pack(self.root, record, traffic)
        with self.assertRaisesRegex(ValueError, "time grid"):
            list(_controller_events(events, frames[:-1]))

    def test_signal_only_lane_events_without_reservations(self):
        (self.root / "network.net.xml").write_text("""<net>
          <edge id="a" to="67"><lane id="a_0" length="200"/></edge>
          <edge id=":67_0" function="internal"><lane id=":67_0_0"/></edge>
          <edge id=":67_1" function="internal"><lane id=":67_1_0"/></edge>
          <edge id="b" from="67" to="32"><lane id="b_0" length="100"/></edge>
          <edge id="c" from="32"><lane id="c_0" length="200"/></edge>
        </net>""")
        lanes = [("a_0", "a_0", "a_0"), (":67_0_0", "b_0", None),
                 (":67_1_0", "b_0", "b_0"), ("b_0", "c_0", "c_0")]
        frames = []
        with gzip.open(self.root / "fcd.xml.gz", "wt") as file:
            file.write("<fcd-export>")
            for tick, cars in enumerate(lanes):
                rows = [f'<vehicle id="v{i}" lane="{lane}"/>' for i, lane in enumerate(cars) if lane]
                frames.append([(tick + 1) / 2, 0, None, None, len(rows)])
                file.write(f'<timestep time="{tick / 2}">{"".join(rows)}</timestep>')
            file.write("</fcd-export>")
        # Split and skipped internal lanes, but no crossing on a gap or at
        # the downstream priority junction outside the requested signals.
        self.assertEqual(list(_signal_entries(self.root, frames, {"67"})),
                         [(0, 1, 67, 2), (1, 1, 67, 2)])

    def test_public_events_match_all_ten_replays(self):
        docs = Path(__file__).parents[1] / "docs"
        traffic = manifest(docs, "traffic-data.js", "AREBIC_TRAFFIC_DATA")
        events = manifest(docs, "vehicle-events.js", "AREBIC_VEHICLE_EVENTS")
        keys, counts = set(), Counter()
        for stem in ("hour", "improved"):
            data = manifest(docs, stem + ".js", "AREBIC_" + stem.upper())
            for record in data["records"].values():
                key = ".".join(record["chunks"])
                keys.add(key)
                raw = base64.b64decode(events[key], validate=True)
                rows = list(struct.iter_unpack("<HHHH", raw))
                self.assertEqual(rows, sorted(rows))
                _check(rows, record, traffic[key])
                counts.update(event[3] for event in rows)
        self.assertEqual(len(keys), 10)
        self.assertEqual(keys, set(events))
        self.assertEqual(counts, {0: 159271, 1: 156492, 2: 227110})
