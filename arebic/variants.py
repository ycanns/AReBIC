"""Reproduce the 67 lane-only and unguarded controls on the paired VA maps."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from multiprocessing import get_context
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from xml.parsers import expat

from . import hourly, lane_audit, paired
from .simulation import Experiment, run

FRAME_FIELDS = ("network", "variant", "junction", "seed", "collision_time_s", "type", "stage",
                "collider", "victim", "relative_time_s", "fcd_time_s", "vehicle", "lane",
                "speed_m_s", "acceleration_m_s2", "x_m", "y_m")


def _trial(job):
    directory, network, seed, variant = job
    run(Experiment(network=network, duration=3600, penetration=.5, seed=seed,
                   improved=True, guard67=variant, ssam=True, ssam_only=True), directory)


def directories(root, variant):
    policy = "arebic" if variant == "baseline" else "improved"
    for network in paired.NETWORKS:
        for seed in paired.SEEDS:
            yield root / network / f"seed-{seed}" / policy, network, seed, variant


def simulate_extra(roots, workers):
    jobs = [job for key in ("off", "lanes") for job in directories(roots[key], key)]
    seen = set()
    for directory, *_ in jobs:
        if directory.exists() or directory.resolve() in seen:
            raise ValueError(f"Choose a new output location: {directory}")
        seen.add(directory.resolve())
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        list(pool.map(_trial, jobs))


def compare(roots, *, cached_stops=False):
    """Match each additional policy to the exact same network, demand and config."""
    rows = []
    for variant in ("off", "lanes", "warning"):
        report, _ = paired.analyze(roots["baseline"], roots[variant], cached_stops=cached_stops)
        for row in report["rows"]:
            if row["policy"] == "arebic":
                if variant == "off":
                    rows.append(dict(variant="baseline", **row))
            else:
                if row["guard67"] != variant:
                    raise ValueError(f"Unexpected 67 control under {roots[variant]}")
                rows.append(dict(variant=variant, **row))
    return rows


def _display(rows, totals):
    """Attach the measured exposure to the matching controller and seed."""
    by_trial = {}
    for obs in totals:
        key = (obs["network"], obs["variant"], int(obs["seed"]))
        by_trial[key] = Counter(changes=sum(int(obs[k + "_30m"]) for k in lane_audit.DIRECTIONS),
                                **{k: float(obs[k]) for k in obs if k.startswith("j299_")})
    for row in rows:
        prefix = row["network"], row["variant"]
        seeds = paired.SEEDS if row["seed"] == "pooled" else (row["seed"],)
        combined = Counter()
        for seed in seeds:
            combined.update(by_trial[(*prefix, seed)])
        yield dict(row, **combined)


def export(output, rows, audits, collisions, frames=None):
    """All four arms use the same radius, observation clock and event denominator."""
    expected = {(r["variant"], r["network"], r["seed"]): r
                for r in rows if r["seed"] != "pooled"}
    totals, events = [], []
    crashed = Counter((r["variant"], r["network"], r["seed"]) for r in collisions)
    if set(crashed) - expected.keys():
        raise ValueError("Unknown collision trial")
    for variant, (summary, cases) in audits:
        key = (variant, summary["network"], int(summary["seed"]))
        row = expected.pop(key, None)
        if (not row or any(str(summary[k]) != str(row[k]) for k in lane_audit.META)
                or int(summary["rear_30m"]) != len(cases) or len(cases) != row["j67_rear_end_30m"]
                or crashed[key] != row["collisions"] or any(
                    any(str(e[k]) != str(row[k]) for k in lane_audit.META) or
                    not 0 <= float(e["radius_m"]) <= lane_audit.RADIUS_M for e in cases)):
            raise ValueError(f"Unmatched lane or collision audit at {key}")
        totals.append(dict(variant=variant, **summary))
        events.extend(dict(variant=variant, **e) for e in cases)
    if expected:
        raise ValueError(f"Missing lane audits: {list(expected)}")
    output.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output) as folder:
        stage = Path(folder)
        hourly._table(stage / "67-variants.csv", rows[0].keys(), rows)
        hourly._table(stage / "67-lanes.csv", totals[0].keys(), totals)
        hourly._table(stage / "67-rear.csv", ("variant", *lane_audit.EVENT_FIELDS), events)
        hourly._table(stage / "67-variant-collisions.csv",
                      ("variant", "network", "seed", "time", "type", "lane", "first",
                       "second", "first_m_s", "second_m_s", "x", "y"), collisions)
        if frames is not None:
            hourly._table(stage / "67-incident-frames.csv", FRAME_FIELDS, frames)
        if all(r.get("j299_minor_passed") is not None for r in totals):
            data = json.dumps(list(_display(rows, totals)), allow_nan=False, separators=(",", ":"))
            (stage / "67-variants.js").write_text("window.AREBIC_VARIANTS=" + data + ";\n",
                                                  encoding="utf8")
        for item in stage.iterdir():
            item.replace(output / item.name)


def incidents(jobs):
    return [dict(variant=variant, network=network, seed=seed, **event)
            for directory, network, seed, variant in jobs for event in hourly.incidents(directory)]


def incident_frames(jobs):
    """Keep actual FCD observations within ±2 s. Teleported cars may be missing."""
    samples = []
    for directory, network, seed, variant in jobs:
        events = hourly.incidents(directory)
        if not events:
            continue
        log = (directory / "sumo.log").read_text(encoding="utf8", errors="replace")
        stages = {(a, b, float(t)): stage for a, b, t, stage in re.findall(
            r"Teleporting vehicle '([^']+)'; .*? collision with vehicle '([^']+)'.*?"
            r"time=([\d.]+), stage=(\w+)", log)}
        wanted = defaultdict(list)
        for event in events:
            a, b, t = event["first"], event["second"], event["time"]
            node = event["lane"].removeprefix(":").split("_")[0]
            base = dict(network=network, variant=variant, seed=seed, junction=node,
                        collision_time_s=t, type=event["type"], stage=stages.get((a, b, t)),
                        collider=a, victim=b)
            for vehicle in (a, b):
                for i in range(-4, 5):  # Paired experiments use half-second steps.
                    wanted[t + i / 2, vehicle].append(base)
        _read_frames(directory, wanted, samples)
    return samples


def _read_frames(directory, wanted, samples):
    times = {t for t, _ in wanted}
    now = None

    def observe(tag, attrs):
        nonlocal now
        if tag == "timestep":
            now = float(attrs["time"])
        elif tag == "vehicle" and now in times:
            for event in wanted.get((now, attrs["id"]), ()):
                samples.append(dict(event, relative_time_s=now - event["collision_time_s"],
                                    fcd_time_s=now, vehicle=attrs["id"], lane=attrs["lane"],
                                    speed_m_s=attrs["speed"], acceleration_m_s2=attrs["acceleration"],
                                    x_m=attrs["x"], y_m=attrs["y"]))

    parser = expat.ParserCreate()
    parser.StartElementHandler = observe
    with gzip.open(directory / "fcd.xml.gz", "rb") as f:
        parser.ParseFile(f)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "off", "lanes", "warning", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--run-extra", action="store_true",
                        help="run off and lanes, reusing the baseline and warning trials")
    args = parser.parse_args()
    roots = {k: getattr(args, k) for k in ("baseline", "off", "lanes", "warning")}
    if args.workers < 1 or len({p.resolve() for p in roots.values()}) != 4:
        parser.error("Choose four distinct roots and a positive worker count")
    if args.run_extra:
        simulate_extra(roots, args.workers)
    jobs = [job for k, path in roots.items() for job in directories(path, k)]
    # Analyze the baseline stops once even though they are used in three pairs.
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=get_context("spawn")) as pool:
        findings = list(pool.map(_audit, [job[0] for job in jobs]))
    audits = [(job[-1], result) for job, result in zip(jobs, findings)]
    export(args.output, compare(roots, cached_stops=True), audits, incidents(jobs), incident_frames(jobs))
    if args.output.resolve() == Path("docs").resolve():
        from .examples import version_assets
        version_assets()


def _audit(directory):
    from . import stops
    stops.save(stops.report(directory), directory / "stops.csv")
    return lane_audit.report(directory)


if __name__ == "__main__":
    main()
