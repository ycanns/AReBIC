"""A request is upstream of the physical entry decision, even for a follower."""
from collections import defaultdict
import csv
from dataclasses import replace
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arebic.controller import Approach, CHECKPOINTS
from arebic.hourly import manifest
from arebic.network import Movement
from arebic.orchestration import arrival_time, ordered, RequestGate
from arebic.simulation import Experiment, run
from tests.local_tables import table


def vehicle(vid, lane, distance, first, **values):
    move = Movement(lane, lane, "T", ((1, 0.), (2, 5.), (2, 10.)), 10.,
                    frozenset({1, 2, 3} - {lane}))
    return replace(Approach(vid, move, first, distance, 9., 13., 4.76, True), **values)


class RequestOrderTests(unittest.TestCase):
    def test_measured_acceleration_and_braking_change_the_plan(self):
        self.assertAlmostEqual(arrival_time(4.25, 8, 2, 12, .5), .5)
        self.assertAlmostEqual(arrival_time(3.75, 8, -2, 12, .5), .5)
        self.assertAlmostEqual(arrival_time(1, 2, -2, 12, 1), 1)
        self.assertAlmostEqual(arrival_time(10, 10, 2, 10, 1), 1)
        self.assertAlmostEqual(arrival_time(1.25, 1, -2, 10, 1), 2)
        self.assertEqual(arrival_time(0, 0, 0, 10, .5), 0)
        times = []
        for a in (2., 0., -2.):
            car = vehicle("a", 1, 90., 0., acceleration=a)
            grants, plans = RequestGate(.5).update(0., [car], set())
            self.assertFalse(grants)
            times.append(plans["a"].arrival)
        self.assertLess(times[0], times[1])
        self.assertLess(times[1], times[2])

    def test_merge_in_request_order_without_passing_a_lane_leader(self):
        a = vehicle("a", 1, 68, 1)
        b = vehicle("b", 1, 78, 2)
        c = vehicle("c", 2, 65, 3)
        self.assertEqual([(v.vehicle, l and l.vehicle) for v, l in ordered([c, b, a], set())],
                         [("a", None), ("b", "a"), ("c", None)])
        # A lane change has placed the older request behind a new leader.
        b = replace(b, first_seen=0)
        self.assertEqual([v.vehicle for v, _ in ordered([c, b, a], set())], ["a", "b", "c"])
        self.assertEqual([v.vehicle for v, _ in ordered([replace(c, first_seen=1), a], set())],
                         ["a", "c"])
        grants, plans = RequestGate(.5).update(4., [c, b, a], set())
        self.assertFalse(grants)
        self.assertEqual(list(plans), ["a", "b", "c"])
        self.assertGreaterEqual(plans["b"].arrival, plans["a"].arrival + 1.8)
        self.assertGreater(plans["c"].delay, 0)
        self.assertIsNotNone(plans["c"].speed_cap)

    def test_communication_is_not_permission_and_non_cv_gets_no_speed_advice(self):
        a = vehicle("a", 1, 20, 0)
        b = vehicle("b", 2, 21, 1, connected=False)
        gate = RequestGate(.5)
        green, plans = gate.update(2., [replace(a, upstream=True), b], set())
        self.assertFalse(green)
        self.assertEqual(len(plans), 2)
        self.assertIsNone(plans["b"].speed_cap)
        self.assertEqual(gate.update(3., [a, b], set())[0], {"a"})
        self.assertFalse(gate.update(4., [b], {"a"})[0])
        self.assertEqual(gate.update(5., [b], set())[0], {"b"})

    def test_no_incompatible_modes(self):
        for case in (dict(mode="fixed"), dict(backend="metal"), dict(network="va", improved=True)):
            with self.assertRaises(ValueError):
                Experiment(orchestrate=True, **case).validate()

    def test_live_replanning_for_all_single_approaches(self):
        with TemporaryDirectory() as output:
            p = Path(output)
            s = run(Experiment(orchestrate=True, penetration=.5, duration=95), p, replay=True)
            self.assertEqual((s["collisions"], s["teleports"]), (0, 0))
            with (p / "events.csv").open() as f:
                events = list(csv.DictReader(f))
            self.assertEqual({e["cv"] for e in events if e["event"] == "advice"}, {"1"})
            self.assertTrue(any(e["event"] == "advice" and float(e["distance_m"]) > 60.96
                                and abs(float(e["acceleration_m_s2"])) > .01 for e in events))
            self.assertFalse(any(e["event"] == "grant" and float(e["distance_m"]) > 30.48
                                 for e in events))

    def test_public_request_replays(self):
        docs = Path(__file__).parents[1] / "docs"
        records = manifest(docs, "requests.js", "AREBIC_REQUESTS")
        self.assertEqual(set(records), {"single_requests", "va_requests", "district_requests",
                                        "va_hybrid", "district_hybrid"})
        for record in records.values():
            hybrid = record["study"] == "hybrid"
            self.assertEqual(record["hybrid"], hybrid)
            self.assertEqual(record["orchestrate"], not hybrid)
            self.assertEqual(record["penetration"], .5 if hybrid else 1)
            self.assertEqual(record["coverage"]["range_m"], CHECKPOINTS[0][0])
            allowed = {s["lane"]: s for s in record["coverage"]["lanes"]}
            self.assertEqual(len(record["frames"]), 240)
            total, upstream, granted = 0, 0, 0
            for time, _, cars in record["frames"]:
                order = defaultdict(list)
                for v in cars:
                    self.assertIn(v[7], range(8))
                    self.assertTrue(math.isfinite(v[9]))
                    if len(v) == 10:
                        continue
                    j, distance, request, rank, arrival, turn = v[10]
                    self.assertEqual(allowed[v[8]]["junction"], j)
                    self.assertLessEqual(request, time)
                    if rank == 0:
                        self.assertIsNone(arrival)
                        self.assertNotEqual(j, "J")
                        continue
                    self.assertGreaterEqual(arrival, time)
                    self.assertLessEqual(distance, 91.44)
                    self.assertIn(turn, ("L", "T", "R", "U"))
                    if v[6]:
                        self.assertLessEqual(distance, 38. if hybrid else 30.48)
                        self.assertEqual(allowed[v[8]]["offset"], 0.)
                        granted += 1
                    total += 1
                    upstream += distance > 60.96
                    order[j].append(rank)
                for ranks in order.values():
                    self.assertEqual(sorted(ranks), list(range(1, len(ranks) + 1)))
            self.assertGreater(total, granted)
            self.assertGreater(granted, 0)
            self.assertGreater(upstream, 0)

    @staticmethod
    def request_trials():
        report = manifest(Path(__file__).parents[1] / "docs", "fourway.js", "AREBIC_FOURWAY")
        return [row for row in report["runs"] if row["policy"] != "hybrid"]

    def test_local_request_export_matches_full_hour(self):
        exported = table("requests.csv")
        self.assertEqual(len(exported), 18)
        for source, trial in zip(exported, self.request_trials()):
            for field, value in source.items():
                if field == "scale":
                    self.assertEqual(float(value), trial[field])
                else:
                    self.assertEqual(value, str(trial[field]), field)

    def test_matched_audit_of_full_hour_requests(self):
        rows = self.request_trials()
        self.assertEqual(len(rows), 18)
        for n in ("va", "district"):
            for seed in (1, 2, 3):
                group = [r for r in rows if r["network"] == n and r["seed"] == seed]
                self.assertEqual([r["policy"] for r in group], ["arebic", "improved", "orchestrate"])
                self.assertEqual(len({r["demand_sha256"] for r in group}), 1)
                for r in group:
                    self.assertGreater(r["far_advice"], 0)
                    self.assertLessEqual(r["max_advice_m"], 91.44)
                    limit = 38 if r["policy"] == "improved" else 30.48
                    self.assertLessEqual(r["max_grant_m"], limit)
                    self.assertEqual(r["requested"], r["arrived"] + r["in_network"] + r["not_departed"])
                    if r["policy"] == "orchestrate":
                        self.assertGreater(r["j67_v75_far"], 0)
                    else:
                        self.assertEqual(r["j67_v75_far"], 0)
