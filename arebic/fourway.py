"""Audit four AReBIC controllers on matched one-hour VA runs, including SSAM 3."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import math
from multiprocessing import get_context
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from . import exits, paired, request_audit, stops


POLICIES = ("arebic", "improved", "orchestrate", "hybrid")
COOPERATIVE = ("improved", "hybrid")
ACTIVITY = ("queue_messages", "reservation_windows", *paired.SITE_CONTROLS, *paired.METER_CONTROLS)
REASONS = tuple("ahead_" + basis for basis in request_audit.PRIORITY_BASES)
SAMPLES = ("plans", "followers", "extended", "ahead_of_older", *REASONS)
AUDIT = ("first_checkpoints", "non_cv_checkpoints", "far_first_checkpoints", "far_advice",
         "j67_entries", "j67_v75_first", "j67_v75_far")
PEAKS = ("max_advice_m", "max_grant_m", "j67_v75_max_m")
CONFLICTS = ("rear_end", "crossing", "lane_change", "j67_rear_end_30m",
             "j67_rear_end_50m", "j67_rear_end", "j299_crossing")
TOTALS = (*paired.METRICS, *CONFLICTS, "j302_crossing", "j302_collisions",
          "emergency_braking_warnings", *AUDIT)
CONTEXT = {k: paired.SETTINGS[k] for k in ("duration", "step", "scale", "penetration",
                                           "threads", "backend", "sumo_version")}


def _braking(log):
    # SUMO prints the first few warnings and a *total* including those samples.
    warnings = [line for line in log.splitlines() if "performs emergency braking" in line]
    totals = [int(m[1]) for line in warnings
              if (m := re.match(r"Warning: (\d+) total messages of type:", line))]
    if len(totals) > 1 or (totals and totals[0] < len(warnings) - 1):
        raise ValueError("Inconsistent SUMO emergency braking warning total")
    return totals[0] if totals else len(warnings)


def _rates(row):
    row["delay_per_request_s"] = row["total_delay_s"] / row["requested"]
    for key in ("j67_rear_end_30m", "j67_rear_end_50m", "j67_rear_end"):
        row[key + "_per_1000_entries"] = 1000 * row[key] / row["j67_entries"] if row["j67_entries"] else None
    for key in ("duration_s", "waiting_s"):
        row["mean_" + key] = row["total_" + key] / row["arrived"] if row["arrived"] else None
    for key in ("ssam_conflicts", "rear_end", "crossing", "lane_change", "emergency_braking_warnings"):
        name = "ssam" if key == "ssam_conflicts" else key
        row[name + "_per_1000_vehicle_km"] = 1000 * row[key] / row["vehicle_km"] if row["vehicle_km"] else None
    return row


def _planning(summary):
    sample = summary.get("planning_samples")
    if summary["policy"] != "hybrid":
        if sample is not None:
            raise ValueError("Unexpected hybrid counters on another controller")
        return dict.fromkeys(SAMPLES)
    # Counter omits reasons that never occurred. These are sample counts
    # across planning ticks, not distinct vehicles or physical overtakes.
    if (not isinstance(sample, dict) or not all(k in sample for k in ("plans", "followers", "extended"))
            or any(type(n) is not int or not 0 <= n <= sample["plans"] for n in sample.values())
            or sum(sample.get(k, 0) for k in REASONS) != sample.get("ahead_of_older", 0)):
        raise ValueError("Inconsistent hybrid planning samples")
    return {k: sample.get(k, 0) for k in SAMPLES}


def _trial(job):
    directory, identity, signals, centers, detectors = job
    summary = json.loads((directory / "summary.json").read_text())
    policy = identity["policy"]
    cooperative = policy in COOPERATIVE
    expected = dict(**paired.SETTINGS, requested=paired.NETWORKS[identity["network"]],
                    guard67="queue" if cooperative else "", improved=policy == "improved")
    for key in ("network", "seed", "policy", "demand_sha256"):
        expected[key] = identity[key]
    for key, value in expected.items():
        if summary.get(key) != value:
            raise ValueError(f"Unmatched {key} in {directory}")
    if summary.get("ssm_conflicts") is not None:
        raise ValueError(f"Unexpected SUMO SSM instrument in {directory}")
    trajectory = summary["ssam_trajectory"]
    if (summary["requested"] != summary["departed"] + summary["not_departed"]
            or summary["departed"] != summary["in_network"] + summary["arrived"]
            or summary["departed"] != summary["observed_trips"]
            or summary["departed"] != trajectory["vehicles"]
            or trajectory["timesteps"] * summary["step"] != summary["duration"]
            or trajectory["records"] < trajectory["vehicles"]
            or any(not math.isfinite(summary[k]) or summary[k] < 0 for k in paired.METRICS)
            or len(ET.parse(directory / "collisions.xml").findall("collision")) != summary["collisions"]):
        raise ValueError(f"Invalid vehicle, trajectory or collision counts in {directory}")
    grants = summary["grants_by_signal"]
    if (set(grants) != signals or summary["controlled_signals"] != len(signals)
            or sum(grants.values()) != summary["grants"]
            or min(summary["grants"], summary["speed_commands"]) <= 0):
        raise ValueError(f"Invalid grant or signal counts in {directory}")
    for key in ("coordinated_links", *ACTIVITY):
        value = summary.get(key)
        if cooperative:
            if type(value) is not int or value < int(key in paired.COOPERATION):
                raise ValueError(f"Invalid {key} in {directory}")
        elif value is not None:
            raise ValueError(f"Unexpected {key} in {directory}")
    # The SSAM checks include the console arguments, completion message,
    # listing length, per-type totals and the unrounded minimum-PET points.
    safety, _ = paired._ssam(directory, summary, *centers)
    observed = request_audit.audit(directory, detectors, details=True)
    return _rates(dict(identity, replications=1, **CONTEXT,
                       ttc_limit_s=1.5, pet_limit_s=5., guard67=summary["guard67"] or None,
                       **{k: summary[k] for k in paired.METRICS},
                       **{k: safety[k] for k in CONFLICTS}, **exits.site302(directory),
                       emergency_braking_warnings=_braking((directory / "sumo.log").read_text()),
                       **{k: observed[k] for k in AUDIT + PEAKS},
                       **{k: summary.get(k) for k in ("coordinated_links", *ACTIVITY)},
                       **_planning(summary)))


def _jobs(roots):
    for network in paired.NETWORKS:
        digest = None
        for seed in paired.SEEDS:
            paths = [Path(root) / network / f"seed-{seed}" / policy
                     for root, policy in zip(roots, POLICIES)]
            reference = paths[0]
            for candidate in paths[1:]:
                hashes = paired._paired_inputs(reference, candidate)
            hashes["config_sha256"] = sha256((reference / "scenario.sumocfg").read_bytes()).hexdigest()
            if digest is None:
                digest = hashes["network_sha256"]
                path = reference / "network.net.xml"
                net = ET.parse(path)
                signals = {node.attrib["id"] for node in net.findall("tlLogic")}
                centers = [tuple(float(net.find(f"junction[@id='{j}']").attrib[k]) for k in ("x", "y"))
                           for j in ("67", "299")]
                detectors = request_audit.v75_detectors(path)
            if digest != hashes["network_sha256"]:
                raise ValueError(f"Network changed across seeds for {network}")
            for policy, directory in zip(POLICIES, paths):
                key = dict(network=network, seed=seed, policy=policy, **hashes)
                yield directory, key, signals, centers, detectors


def _pool(group):
    if [r["seed"] for r in group] != list(paired.SEEDS):
        raise ValueError("Expected one run per seed")
    if len({r["coordinated_links"] for r in group}) != 1:
        raise ValueError("Coordinated links changed across seeds")
    row = dict(group[0], seed=None, replications=len(group), demand_sha256=None, config_sha256=None)
    # Report counts over the full exposure. Absent controller diagnostics
    # stay null, and maximum distances and link counts are never added.
    keys = TOTALS + (ACTIVITY if row["policy"] in COOPERATIVE else ())
    if row["policy"] == "hybrid":
        keys += SAMPLES
    for key in keys:
        row[key] = round(sum(r[key] for r in group), 6)
    for key in PEAKS:
        row[key] = max(r[key] for r in group)
    return _rates(row)


def analyze(baseline, improved, requests, hybrid, *, workers=1):
    jobs = list(_jobs((baseline, improved, requests, hybrid)))
    if workers == 1:
        runs = list(map(_trial, jobs))
    else:
        with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
            runs = list(pool.map(_trial, jobs))
    pooled = [_pool([r for r in runs if r["network"] == n and r["policy"] == p])
              for n in paired.NETWORKS for p in POLICIES]
    return dict(runs=runs, pooled=pooled)


def publish(report, output):
    output = Path(output)
    output.mkdir(exist_ok=True, parents=True)
    data = json.dumps(report, allow_nan=False, separators=(",", ":"))
    with TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        stops.save(report["runs"], stage / "fourway.csv")
        (stage / "fourway.js").write_text("window.AREBIC_FOURWAY=" + data + ";\n", encoding="utf8")
        for path in stage.iterdir():
            path.replace(output / path.name)


def _simulate(spec):
    from .simulation import Experiment, run

    path, network, seed, policy = spec
    experiment = Experiment(network=network, seed=seed, duration=3600, step=.5, penetration=.5,
                            improved=policy == "improved", orchestrate=policy == "orchestrate",
                            hybrid=policy == "hybrid", ssam=True, ssam_only=True)
    run(experiment, path)
    print(f"Completed {path}", flush=True)


def simulate(roots, *, workers):
    """Preflight the whole batch before a single existing trial can be touched."""
    jobs = [(root / n / f"seed-{seed}" / policy, n, seed, policy)
            for n in paired.NETWORKS for seed in paired.SEEDS
            for root, policy in zip(roots, POLICIES)]
    for path, *_ in jobs:
        if path.exists():
            raise ValueError(f"Existing trial {path}. Choose fresh roots or omit --simulate.")
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        list(pool.map(_simulate, jobs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate", action="store_true",
                        help="generate all 24 trials in fresh directories before analysis")
    parser.add_argument("--baseline", type=Path, default=Path("runs/exit/base"))
    parser.add_argument("--improved", type=Path, default=Path("runs/exit/meter"))
    parser.add_argument("--requests", type=Path, default=Path("runs/four/request"))
    parser.add_argument("--hybrid", type=Path, default=Path("runs/four/hybrid"))
    parser.add_argument("--output", type=Path, default=Path("docs"))
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    roots = args.baseline, args.improved, args.requests, args.hybrid
    if args.simulate:
        simulate(roots, workers=args.workers)
    report = analyze(*roots, workers=args.workers)
    publish(report, args.output)
    for row in report["pooled"]:
        print(row["network"], row["policy"], {k: row[k] for k in (
            "arrived", "delay_per_request_s", "ssam_conflicts", "ssam_per_1000_vehicle_km",
            "collisions", "teleports", "emergency_braking_warnings", "j67_rear_end_30m",
            "j299_crossing", "j302_crossing", "j67_v75_far", "j67_v75_first")})


if __name__ == "__main__":
    main()
