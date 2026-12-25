"""Paired fixed-time signal selection for the VA network and district.

Each plan keeps VA's separate inbound-lane stages and clearance times.
Candidate demand comes from the requested routes of this replication,
so the selected plan's score is an in-sample comparison.
"""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from multiprocessing import get_context
from pathlib import Path
import xml.etree.ElementTree as ET


PLANS = ("fixed", "uniform-8", "uniform-16", "demand-8", "demand-12", "demand-16")
# Only used when all six original timings fail the collision/teleport check.
# Complete the integer demand-weighted grid from 6 through 16 seconds.
EXTRA_PLANS = tuple(f"demand-{g}" for g in (6, 7, 9, 10, 11, 13, 14, 15))
MIN_GREEN = 5
OBJECTIVE = (
    "Minimize insertion delay plus SUMO time loss for all trips through the horizon. "
    "Exclude plans with collisions or teleports. Break ties by lower system time, "
    "more arrivals, then candidate order. Demand-weighted plans use the evaluation "
    "sample's requested routes."
)


def _turn_counts(path):
    """Count planned edge-to-edge movements, including uninserted vehicles."""
    demand = ET.parse(path)
    trips = Counter(v.attrib["route"] for v in demand.findall("vehicle"))
    turns = Counter()
    for route in demand.findall("route"):
        vehicles = trips[route.attrib["id"]]
        if vehicles:
            edges = route.attrib["edges"].split()
            for pair in zip(edges, edges[1:]):
                turns[pair] += vehicles
    return turns


def _allocate(weights, mean):
    """Allocate the residual cycle budget by demand and largest remainders."""
    total = sum(weights)
    if not total:
        return [mean] * len(weights)
    budget = len(weights) * (mean - MIN_GREEN)
    shares = [budget * w / total for w in weights]
    extra = [int(s) for s in shares]
    order = sorted(range(len(shares)), key=lambda i: extra[i] - shares[i])
    for i in order[:budget - sum(extra)]:
        extra[i] += 1
    return [MIN_GREEN + x for x in extra]


def apply_plan(net: ET.ElementTree, demand_path: Path, plan: str) -> None:
    """Adjust green durations in memory after regional._separate_lanes."""
    if plan not in PLANS + EXTRA_PLANS:
        raise ValueError(f"Unknown VA signal plan {plan!r}")
    if plan == "fixed":
        return
    kind, seconds = plan.split("-")
    turns = _turn_counts(demand_path) if kind == "demand" else Counter()
    # Map each signal index to the physical movement served. The same
    # edge pair can have several eligible lanes and multiple connectors.
    pairs = defaultdict(dict)
    for connection in net.findall("connection[@tl]"):
        c = connection.attrib
        pairs[c["tl"]][int(c["linkIndex"])] = (c["from"], c["to"])
    for program in net.findall("tlLogic"):
        indices = pairs[program.attrib["id"]]
        greens = [p for p in program.findall("phase") if "G" in p.attrib["state"]]
        eligible = defaultdict(set)
        for stage, phase in enumerate(greens):
            for i, colour in enumerate(phase.attrib["state"]):
                if colour == "G":
                    eligible[indices[i]].add(stage)
        # The departure lane is chosen by SUMO at runtime. Divide each
        # turn's demand equally among eligible inbound lanes exactly once.
        weights = [Fraction(0)] * len(greens)
        for turn, stages in eligible.items():
            share = Fraction(turns[turn], len(stages))
            for stage in stages:
                weights[stage] += share
        for phase, duration in zip(greens, _allocate(weights, int(seconds))):
            phase.set("duration", str(duration))


def _evaluate(experiment, directory):
    from .optimize import _system_time
    from .simulation import run

    stats = run(experiment, directory)
    return dict(stats, plan=experiment.regional_plan, directory=directory.name,
                network_sha256=sha256((directory / "network.net.xml").read_bytes()).hexdigest(),
                system_time_s=_system_time(directory, experiment.duration),
                feasible=not (stats["collisions"] or stats["teleports"]))


def _rank(row):
    return (not row["feasible"], row["total_delay_s"], row["system_time_s"],
            -row["arrived"], row["candidate"])


def search(experiment, directory: Path, *, workers: int = 1) -> dict:
    """Keep the original six plans whenever at least one qualifies."""
    if experiment.network not in ("district", "va"):
        raise ValueError("VA plan selection requires --network va or district")
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")

    def evaluate(plans):
        trials = [replace(experiment, mode="fixed", backend="cpu", regional_plan=plan,
                          ssam=False, ssam_only=False, safety=False) for plan in plans]
        for trial in trials:
            trial.validate()
        paths = [directory / plan for plan in plans]
        if workers == 1:
            return list(map(_evaluate, trials, paths))
        with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
            return list(pool.map(_evaluate, trials, paths))

    directory = Path(directory).resolve()
    if directory.exists() and any(directory.iterdir()):
        raise ValueError(f"Use an empty --output directory for optimization: {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    workers = min(workers, len(PLANS))
    rows = evaluate(PLANS)
    if not any(row["feasible"] for row in rows):
        rows.extend(evaluate(EXTRA_PLANS))
    return rank_candidates(directory, rows, workers)


def rank_candidates(directory, rows, workers):
    """Check the complete ordered screening set before selecting a timing."""
    from .optimize import _publish

    expected = PLANS if any(r["feasible"] for r in rows[:len(PLANS)]) else PLANS + EXTRA_PLANS
    if tuple(row["plan"] for row in rows) != expected:
        raise ValueError("Unexpected screening candidates or order")
    paths = [directory / plan for plan in expected]
    demand = (paths[0] / "demand.rou.xml").read_bytes()
    digest = sha256(demand).hexdigest()
    for i, (row, path) in enumerate(zip(rows, paths), 1):
        if (path / "demand.rou.xml").read_bytes() != demand:
            raise RuntimeError(f"Demand changed in {path}")
        row.update(candidate=i, demand_sha256=digest)
    rows.sort(key=_rank)
    for rank, row in enumerate(rows, 1):
        row["rank"] = rank if row["feasible"] else None
    best = rows[0] if rows[0]["feasible"] else None
    report = dict(objective=OBJECTIVE, workers=workers, extended=len(rows) > len(PLANS), demand_sha256=digest,
                  results=rows, best=best, best_plan=best["plan"] if best else None)
    _publish(directory, report)
    if not best:
        raise RuntimeError(f"No VA plan free of collisions and teleports. Inspect {directory}")
    return report
