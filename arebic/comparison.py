"""Matched VA signal and AReBIC trials at one common observation horizon."""

from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import replace
from hashlib import sha256
import json
import shutil
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

from .simulation import Experiment, run
from .va_plans import search

POLICIES = ("fixed", "optimized", "arebic")
COLUMNS = (
    "policy", "network", "seed", "duration", "step", "scale", "penetration", "regional_plan",
    "requested", "not_departed", "departed", "in_network", "arrived", "total_delay_s",
    "delay_per_request_s", "system_time_s", "mean_duration_s", "mean_waiting_s", "vehicle_km",
    "collisions", "teleports", "ssm_geometry_warning", "ssm_conflicts", "ssm_per_1000_vehicle_km",
    "ssm_min_ttc_s", "ssm_min_pet_s", "ssm_max_drac_m_s2", "ssam_conflicts",
    "ssam_per_1000_vehicle_km", "ssam_min_ttc_s", "ssam_min_pet_s", "grants", "speed_commands",
    "backend", "demand_sha256",
)


def _publish(directory, report):
    with TemporaryDirectory(dir=directory) as temp:
        csv_path = Path(temp) / "comparison.csv"
        json_path = Path(temp) / "comparison.json"
        with csv_path.open("w", newline="", encoding="utf8") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(report["results"])
        json_path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8")
        csv_path.replace(directory / csv_path.name)
        json_path.replace(directory / json_path.name)


def _bundle(directory, policies):
    """Stream full-resolution local runs into a single browser comparison."""
    with TemporaryDirectory(dir=directory) as temp:
        combined = Path(temp) / "comparison.replay.json"
        with combined.open("wb") as stream:
            stream.write(b'{"format":"arebic-comparison-v1","records":[')
            for i, policy in enumerate(policies):
                if i:
                    stream.write(b",")
                with (directory / policy / "replay.json").open("rb") as source:
                    shutil.copyfileobj(source, stream)
            stream.write(b"]}\n")
        combined.replace(directory / combined.name)


def _final(experiment, directory, replay):
    return run(experiment, directory, replay=replay)


def evaluate_region(experiment: Experiment, directory: Path, *, compare=True,
                    workers=1, replay=False) -> dict:
    """Search once, then replay the chosen plan alone or all three policies.

    Screening does not enable safety devices. Verify both the demand and
    mobility results against the instrumented runs before publishing.
    """
    experiment.validate()
    if experiment.network == "single":
        raise ValueError("Regional comparison requires --network va or district")
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")
    if experiment.ssam:
        from .assessment import check_ssam
        check_ssam()
    directory = Path(directory).resolve()
    if directory.exists() and any(directory.iterdir()):
        raise ValueError(f"Use an empty --output directory for regional comparison: {directory}")
    base = replace(experiment, mode="fixed", backend="cpu", regional_plan="fixed",
                   safety=not experiment.ssam_only)
    selection = search(base, directory / "search", workers=workers)
    chosen = selection["best_plan"]
    policies = POLICIES if compare else ("optimized",)
    trials = {
        "fixed": base,
        "optimized": replace(base, regional_plan=chosen, selected_plan=True),
        "arebic": replace(base, mode="arebic", backend=experiment.backend),
    }
    args = [(trials[name], directory / name, replay) for name in policies]
    if workers > 1 and len(args) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(args)),
                                 mp_context=get_context("spawn")) as pool:
            rows = list(pool.map(_final, *zip(*args)))
    else:
        rows = [_final(*job) for job in args]

    report = verify_region(directory, directory / "search", selection, policies, rows)
    if compare and replay:
        _bundle(directory, policies)
    _publish(directory, report)
    return report


def verify_region(directory, search_directory, selection, policies, rows):
    """Apply the same checks to staged jobs and sequential comparison runs."""
    if len(rows) != len(policies) or not selection["best_plan"]:
        raise ValueError("Expected all policies and a feasible timing plan")
    reference = (search_directory / "fixed/demand.rou.xml").read_bytes()
    if sha256(reference).hexdigest() != selection["demand_sha256"]:
        raise RuntimeError("Demand fingerprint does not match the screened input")
    for candidate in selection["results"]:
        trial = search_directory / candidate["plan"]
        if (trial / "demand.rou.xml").read_bytes() != reference:
            raise RuntimeError(f"Demand changed in {trial}")
    for name, row in zip(policies, rows):
        dest = directory / name
        if (row["policy"] != name or row["demand_sha256"] != selection["demand_sha256"]
                or (dest / "demand.rou.xml").read_bytes() != reference):
            raise RuntimeError(f"Mismatch in paired demand or policy at {dest}")
        for key in ("seed", "network", "duration", "step", "scale", "penetration", "sumo_version"):
            if row[key] != selection["best"][key]:
                raise RuntimeError(f"Mismatched {key} at {dest}")
        plan = row["regional_plan"]
        if plan != (selection["best_plan"] if name == "optimized" else "fixed"):
            raise RuntimeError(f"Wrong signal plan for {name} at {dest}")
        expected = search_directory / plan / "network.net.xml"
        if (dest / "network.net.xml").read_bytes() != expected.read_bytes():
            raise RuntimeError(f"Network changed during reproduction of {name}")
        if name != "arebic":
            screen = next(r for r in selection["results"] if r["plan"] == plan)
            for key in ("arrived", "departed", "teleports", "collisions",
                        "total_delay_s", "system_time_s", "vehicle_km"):
                if row[key] != screen[key]:
                    raise RuntimeError(f"Reproducing {name} changed {key}. Inspect {dest}")

    return dict(network=rows[0]["network"], demand_sha256=selection["demand_sha256"],
                best_plan=selection["best_plan"], objective=selection["objective"], results=rows)


def repeat_comparison(experiment: Experiment, directory: Path, *, replications: int,
                      workers: int = 1, replay: bool = False) -> dict:
    """Pair each seed separately and pool counts over their actual exposure."""
    if type(replications) is not int or replications < 1:
        raise ValueError("replications must be a positive integer")
    experiment.validate()
    replace(experiment, seed=experiment.seed + replications - 1).validate()
    directory = Path(directory).resolve()
    if directory.exists() and any(directory.iterdir()):
        raise ValueError("Use an empty --output for paired replications")
    rows = []
    # Bound peak SUMO instances to workers, also during the plan search.
    for seed in range(experiment.seed, experiment.seed + replications):
        report = evaluate_region(replace(experiment, seed=seed), directory / f"seed-{seed}",
                                 workers=workers, replay=replay)
        rows.extend(report["results"])
    report = pool_trials(experiment.network, replications, rows)
    _publish(directory, report)
    return report


def pool_trials(network, replications, rows):
    """Use exposure-weighted rates. Missing instruments stay absent."""
    pooled = []
    for name in POLICIES:
        group = [row for row in rows if row["policy"] == name]
        if len(group) != replications:
            raise ValueError(f"Incomplete group for {name}")
        metrics = ("requested", "not_departed", "in_network", "arrived", "total_delay_s",
                   "vehicle_km", "collisions", "teleports")
        for field in ("departed", "system_time_s", "ssam_conflicts", "ssm_conflicts"):
            if any(field in r for r in group):
                metrics += (field,)
        totals = {k: round(sum(r[k] for r in group), 6) for k in metrics}
        totals["policy"] = name
        if "ssm_conflicts" in totals:
            totals["ssm_geometry_warning"] = any(r["ssm_geometry_warning"] for r in group)
        totals["delay_per_request_s"] = (round(totals["total_delay_s"] / totals["requested"], 3)
                                        if totals["requested"] else None)
        for key in ("ssam", "ssm"):
            if key + "_conflicts" in totals:
                for suffix in ("_min_ttc_s", "_min_pet_s"):
                    field = key + suffix
                    totals[field] = min((r[field] for r in group if r.get(field) is not None),
                                        default=None)
                totals[key + "_per_1000_vehicle_km"] = (
                    round(totals[key + "_conflicts"] * 1000 / totals["vehicle_km"], 3)
                    if totals["vehicle_km"] else None)
        pooled.append(totals)
    return dict(network=network, replications=replications, results=rows, pooled=pooled)
