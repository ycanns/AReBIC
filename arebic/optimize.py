"""Paired SUMO search for the four fixed-time stages of the single junction.

First compare the base plan and proportional splits at the requested cycles.
Then try transferring up to three seconds of green between each ordered pair
of stages at the best feasible cycle. This is a finite local search. The
ranking applies to the selected demand sample, seed and observation horizon.
"""

from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
import csv
from dataclasses import replace
import json
from math import fsum
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from .simulation import Experiment, run
from .transyt import CLEARANCE


LOST_TIME = 4 * CLEARANCE  # 3 s yellow and 2 s all-red after each green
OBJECTIVE = (
    "Minimize vehicle-seconds from requested departure to arrival or horizon, "
    "including vehicles still waiting for insertion. Exclude plans with collisions "
    "or teleports. Break ties by more arrivals, fewer SSM conflicts if enabled, "
    "then candidate number."
)
PARETO_OBJECTIVE = (
    " The separate Pareto list minimizes system_time_s and the raw SSAM conflict "
    "count. A feasible plan is included if no other feasible plan improves one "
    "measure without worsening the other. SSAM counts do not change the ranking."
)


def _proportional(base, minimum, cycle):
    """Allocate whole seconds by constrained proportional shares and largest remainders."""
    budget = cycle - LOST_TIME
    if budget < sum(minimum):
        raise ValueError(f"Cycle must be at least {sum(minimum) + LOST_TIME} seconds")
    greens = list(minimum)
    active = list(range(4))
    while active:
        total = sum(base[i] for i in active)
        bounded = [i for i in active if base[i] * budget < minimum[i] * total]
        if not bounded:
            for i in active:
                greens[i] = base[i] * budget // total
            leftover = budget - sum(greens[i] for i in active)
            order = sorted(active, key=lambda i: -(base[i] * budget % total))
            for i in order[:leftover]:
                greens[i] += 1
            break
        for i in bounded:
            budget -= minimum[i]
            active.remove(i)
    return tuple(greens)


def _transfers(greens, minimum):
    for donor in range(4):
        delta = min(3, greens[donor] - minimum[donor])
        if delta > 0:
            for recipient in range(4):
                if recipient != donor:
                    plan = list(greens)
                    plan[donor] -= delta
                    plan[recipient] += delta
                    yield tuple(plan)


def _system_time(directory: Path, horizon: int) -> float:
    """Count unfinished trips and insertion delay, retaining millisecond demand times."""
    arrivals = {trip.attrib["id"]: float(trip.attrib["arrival"])
                for trip in ET.parse(directory / "tripinfo.xml").findall("tripinfo")}
    vehicles = ET.parse(directory / "demand.rou.xml").findall("vehicle")
    durations = (arrivals.get(v.attrib["id"], horizon) - float(v.attrib["depart"])
                 for v in vehicles)
    return round(fsum(durations), 3)


def _evaluate(experiment, directory, replay=False):
    stats = run(experiment, directory, replay=replay)
    return dict(stats, directory=directory.name, greens=list(experiment.greens),
                min_greens=list(experiment.min_greens), cycle_s=sum(experiment.greens) + LOST_TIME,
                system_time_s=_system_time(directory, experiment.duration),
                feasible=not (stats["collisions"] or stats["teleports"]))


def _rank(row):
    return (not row["feasible"], row["system_time_s"], -row["arrived"],
            row.get("ssm_conflicts", 0), row["candidate"])


def _pareto_candidates(rows):
    """Keep distinct IDs with identical nondominated scores in the original rank order."""
    points = {r["candidate"]: (r["system_time_s"], r["ssam_conflicts"])
              for r in rows if r["feasible"]}
    return [candidate for candidate, (time, conflicts) in points.items()
            if not any(t <= time and c <= conflicts and (t < time or c < conflicts)
                       for t, c in points.values())]


def _publish(directory: Path, report: dict) -> None:
    rows = report["results"]
    with TemporaryDirectory(dir=directory) as temp:
        table = Path(temp) / "optimization.csv"
        manifest = Path(temp) / "optimization.json"
        with table.open("w", newline="", encoding="utf8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            for row in rows:
                writer.writerow({k: json.dumps(v) if isinstance(v, dict) else v
                                 for k, v in row.items()})
        manifest.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8")
        table.replace(directory / table.name)
        manifest.replace(directory / manifest.name)


def optimize(experiment: Experiment, directory: Path, *, cycles: tuple[int, ...],
             workers: int = 1, replay: bool = False) -> dict:
    """Run a two-pass search with independent SUMO processes and identical demand.

    With SSAM enabled, evaluate every candidate and report the Pareto tradeoff.
    A replay or SSAM request also reruns the winner with a replay to verify it.
    """
    experiment.validate()
    if experiment.mode != "fixed" or experiment.network != "single" or experiment.backend != "cpu":
        raise ValueError("Signal optimization requires fixed mode on the single junction with CPU")
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")
    if not cycles or any(type(c) is not int for c in cycles):
        raise ValueError("Supply one or more whole-second cycles")
    base, minimum = tuple(experiment.greens), tuple(experiment.min_greens)
    cycles = tuple(sorted(set(cycles)))
    initial = [base] + [_proportional(base, minimum, cycle) for cycle in cycles]
    directory = Path(directory).resolve()
    if directory.exists() and any(directory.iterdir()):
        raise ValueError(f"Use an empty --output directory for optimization: {directory}")
    if experiment.ssam:
        from .assessment import check_ssam
        check_ssam()
    directory.mkdir(parents=True, exist_ok=True)
    trial = replace(experiment, safety=experiment.safety or experiment.ssam)
    rows = []
    seen = set()
    demand = None

    with ExitStack() as stack:
        pool = None
        if workers > 1:
            pool = stack.enter_context(ProcessPoolExecutor(
                max_workers=min(workers, max(12, len(initial))), mp_context=get_context("spawn")))

        def evaluate(plans):
            nonlocal demand
            jobs = []
            for plan in plans:
                if plan in seen:
                    continue
                seen.add(plan)
                path = directory / f"candidate-{len(seen):03d}"
                path.mkdir()
                args = (replace(trial, greens=plan), path)
                jobs.append((args, pool.submit(_evaluate, *args) if pool else None))
            for args, job in jobs:
                row = job.result() if job else _evaluate(*args)
                generated = (args[1] / "demand.rou.xml").read_bytes()
                if demand is not None and demand != generated:
                    raise RuntimeError(f"Demand changed in {args[1]}")
                demand = generated
                rows.append(dict(candidate=len(rows) + 1, **row))

        evaluate(initial)
        leader = min(rows, key=_rank)
        if not leader["feasible"]:
            raise RuntimeError("No candidate free of collisions and teleports. Inspect candidate files.")
        evaluate(_transfers(leader["greens"], minimum))

    rows.sort(key=_rank)
    for rank, row in enumerate(rows, 1):
        row["rank"] = rank if row["feasible"] else None
    best = rows[0]
    if replay or experiment.ssam:
        winner = replace(trial, greens=tuple(best["greens"]))
        checked = _evaluate(winner, directory / "winner", replay=True)
        checked.update(candidate=best["candidate"], rank=1)
        if experiment.ssam:
            for measure in ("ssm_conflicts", "ssam_conflicts"):
                if checked[measure] != best[measure]:
                    raise RuntimeError(f"Reproducing the winner changed {measure}")
        if (_rank(checked) != _rank(best)
                or (directory / "winner" / "demand.rou.xml").read_bytes() != demand):
            raise RuntimeError("Reproducing the winner changed its demand or score")
        best = checked
    report = dict(objective=OBJECTIVE, cycles=list(cycles), min_greens=list(minimum),
                  workers=workers, results=rows, best=best, best_directory=best["directory"])
    if experiment.ssam:
        report["pareto_candidates"] = _pareto_candidates(rows)
        report["objective"] += PARETO_OBJECTIVE
    _publish(directory, report)
    return report
