"""Requested departures, observed insertions and arrivals in the replay clock."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arebic.endpoints import endpoints, _check
from arebic.hourly import manifest


class EndpointTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "network.net.xml").write_text("""<net>
          <edge id="a">
            <lane shape="0,0,1 40,50 90,10"/>
            <lane shape="4,8,2 94,20"/>
          </edge>
          <edge id="b"><lane shape="10,5 99,0 30,50"/></edge>
        </net>""")
        (self.root / "demand.rou.xml").write_text("""<routes>
          <route id="east" edges="a b"/>
          <route id="west" edges="b a"/>
          <vehicle id="v0" route="east" depart="0"/>
          <vehicle id="v1" route="east" depart="0.100"/>
          <vehicle id="v2" route="east" depart="0.101"/>
          <vehicle id="v3" route="west" depart="0.300"/>
          <vehicle id="v4" route="west" depart="0.599"/>
        </routes>""")
        (self.root / "tripinfo.xml").write_text("""<tripinfos>
          <tripinfo id="v1" arrival="0.4"/>
          <tripinfo id="v0" arrival="0.3"/>
          <tripinfo id="v3" arrival="0.5"/>
        </tripinfos>""")
        self.departures = {"v0": 0, "v1": 2, "v2": 2, "v3": 4}

    def test_due_times_include_uninserted_and_unfinished_trips(self):
        local = endpoints(self.root, .1, 6, self.departures)
        self.assertEqual(local, dict(
            origins=[dict(id="a", x=2, y=4, due=[0, 0, 1], actual=[0, 2, 2]),
                     dict(id="b", x=10, y=5, due=[2, 5], actual=[4])],
            destinations=[dict(id="a", x=92, y=15, due=[2, 5], actual=[5]),
                          dict(id="b", x=30, y=50, due=[0, 0, 1], actual=[3, 4])]))
        (self.root / "all_tripinfo.xml").write_text("""<tripinfos>
          <tripinfo id="v1" depart="0.20"/>
          <tripinfo id="v0" depart="0.00"/>
          <tripinfo id="v3" depart="0.40"/>
          <tripinfo id="v2" depart="0.20"/>
          <tripinfo id="v4" depart="-1.00"/>
        </tripinfos>""")
        self.assertEqual(endpoints(self.root, .1, 6), local)

    def test_inconsistent_observations_are_not_shifted_or_clamped(self):
        with self.assertRaisesRegex(ValueError, "Invalid arrival"):
            endpoints(self.root, .1, 6, {})
        with self.assertRaisesRegex(ValueError, "Invalid departure"):
            endpoints(self.root, .1, 6, dict(self.departures, v2=0))
        with self.assertRaisesRegex(ValueError, "outside"):
            endpoints(self.root, .1, 6, dict(self.departures, v9=0))
        (self.root / "tripinfo.xml").write_text('<tripinfos><tripinfo id="v1" arrival=".39"/></tripinfos>')
        with self.assertRaisesRegex(ValueError, "off-grid"):
            endpoints(self.root, .1, 6, self.departures)

    def test_all_public_endpoints_match_trajectories_and_demand(self):
        docs = Path(__file__).parents[1] / "docs"
        traffic = manifest(docs, "traffic-data.js", "AREBIC_TRAFFIC_DATA")
        data = manifest(docs, "od-data.js", "AREBIC_OD")
        keys, requests = set(), {}
        for stem in ("hour", "improved"):
            records = manifest(docs, stem + ".js", "AREBIC_" + stem.upper())["records"]
            for record in records.values():
                key = ".".join(record["chunks"])
                keys.add(key)
                points = data[key]
                _check(points, record, traffic[key])
                network = record["summary"]["network"]
                for side, count in (("origins", 49), ("destinations", 50)):
                    groups = points[side]
                    self.assertEqual(len(groups), count if network == "va" else 10)
                    self.assertEqual(len({group["id"] for group in groups}), len(groups))
                    # Every policy uses the same physical endpoints and due
                    # series. Origin and destination can share an edge ID.
                    due = [(g["id"], g["x"], g["y"], g["due"]) for g in groups]
                    self.assertEqual(due, requests.setdefault((network, side), due))
                    for group in groups:
                        self.assertTrue(group["due"])
                        for field in ("due", "actual"):
                            events = group[field]
                            self.assertEqual(events, sorted(events))
                            self.assertTrue(all(0 <= i < len(record["frames"]) for i in events))
                        self.assertLessEqual(len(group["actual"]), len(group["due"]))
                        self.assertTrue(all(d <= t for d, t in zip(group["due"], group["actual"])))
        self.assertEqual(len(keys), 10)
        self.assertEqual(keys, set(data))
