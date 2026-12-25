"""Per-vehicle markers must stay aligned with SUMO and the controller log."""

from collections import Counter, defaultdict
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from arebic.simulation import Experiment, _replay_events, run


class ReplayEventTests(unittest.TestCase):
    def replay(self, **options):
        with TemporaryDirectory() as output:
            directory = Path(output)
            summary = run(Experiment(**options), directory, replay=True)
            record = json.loads((directory / "replay.json").read_text())
            with (directory / "events.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            net = ET.parse(directory / "network.net.xml")
        frames = record["frames"]
        self.check_endpoints(record)
        events = record["vehicle_events"]
        markers = [((vid, node, frames[i][0]), kind)
                   for vid, path in events.items() for i, node, kind in path]
        self.assertEqual(sum(k == 1 for _, k in markers), summary["grants"])
        for path in events.values():
            self.assertEqual(path, sorted(path, key=lambda e: (e[0], e[2], e[1])))
        # Signal entries must match the traffic card at every step. Priority
        # junctions have no RSE and must not appear in the signal timeline.
        self.assertCountEqual(
            [(node, i) for path in events.values() for i, node, k in path if k == 2],
            [(tls.get("id"), i) for tls in net.findall("tlLogic")
             for i in record["traffic"]["junctions"][tls.get("id")]])
        if summary["mode"] == "arebic":
            self.assertCountEqual(
                [key for key, k in markers if k == 1],
                [(r["vehicle"], r.get("junction", "J"), float(r["time_s"]))
                 for r in rows if r["event"] == "grant"])
            self.assertCountEqual(
                [key for key, k in markers if k == 2],
                [(r["vehicle"], r.get("junction", "J"), float(r["time_s"]))
                 for r in rows if r["event"] == "checkpoint" and int(r["detector"]) > 8000])
        return frames, markers, rows

    def check_endpoints(self, record):
        """Check actual trip timing against the independent TraCI replay."""
        summary = record["summary"]
        frames = record["frames"]
        origins = record["od"]["origins"]
        destinations = record["od"]["destinations"]
        requested = sorted(i for origin in origins for i in origin["due"])
        self.assertEqual(len(requested), summary["requested"])
        self.assertCountEqual(requested, (i for destination in destinations for i in destination["due"]))
        for group in (origins, destinations):
            self.assertEqual(len({row["id"] for row in group}), len(group))
            for row in group:
                for key in ("due", "actual"):
                    self.assertEqual(row[key], sorted(row[key]))
                    self.assertTrue(all(0 <= i < len(frames) for i in row[key]))
        departures = sorted(i for origin in origins for i in origin["actual"])
        arrivals = Counter(i for destination in destinations for i in destination["actual"])
        self.assertEqual(departures, record["traffic"]["entries"])
        self.assertEqual(len(departures), summary["departed"])
        self.assertEqual(sum(arrivals.values()), summary["arrived"])
        total = 0
        for i, (_, count, _) in enumerate(frames):
            total += arrivals[i]
            self.assertEqual(total, count)

    def test_single_fixed_delayed_departures(self):
        frames, _, _ = self.replay(mode="fixed", duration=75, scale=3.)
        # Vehicles still on the road have not yet produced tripinfo rows.
        self.assertGreater(len(frames[-1][2]), 0)
        self.assertGreater(frames[-1][1], 0)

    def test_mixed_single_signal(self):
        _, markers, rows = self.replay(duration=75, penetration=.5, step=.2)
        first = [r for r in rows if r["event"] == "checkpoint" and 100 < int(r["detector"]) <= 112]
        self.assertEqual({r["cv"] for r in first}, {"0", "1"})
        self.assertCountEqual([key for key, k in markers if k == 0],
                              [(r["vehicle"], "J", float(r["time_s"])) for r in first])

    def test_fixed_only_actual_entries(self):
        _, markers, _ = self.replay(network="district", mode="fixed")
        self.assertEqual({k for _, k in markers}, {2})

    def test_multiple_signals_and_held_requests(self):
        frames, markers, _ = self.replay(network="va", hybrid=True, penetration=.5)
        requests = [(car[0], car[10][0], time, car[10][3])
                    for time, _, cars in frames for car in cars
                    if len(car) > 10 and car[10][2] == time]
        self.assertTrue(any(rank == 0 for _, _, _, rank in requests))
        self.assertGreater(max(Counter(v for v, *_ in requests).values()), 1)
        self.assertCountEqual([key for key, k in markers if k == 0],
                              [(vid, j, t) for vid, j, t, _ in requests])

    def test_regrant_keeps_both_events_and_earlier_request(self):
        log = StringIO("time_s,vehicle,event,detector,junction\n"
                       "2.5,v0,checkpoint,105,67\n"
                       "2.5,v0,grant,,67\n"
                       "4.0,v0,grant,,67\n")
        observed = defaultdict(list, v0=[(0, "67", 0), (10, "67", 2)])
        result = _replay_events(log, observed, Experiment(network="va", orchestrate=True))
        self.assertEqual(result["v0"], [(0, "67", 0), (4, "67", 1), (7, "67", 1), (10, "67", 2)])
