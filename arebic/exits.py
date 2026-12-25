"""Compare the baseline, previous and metered AReBIC on the same 302 network."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import json
import math
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from . import exit_audit, hourly, paired, stops, variants
from .examples import version_assets

MODES = {"baseline": None, "previous": "warning", "improved": "queue"}
RADIUS_M = 30
TOTALS = ("v76_queue_s", "v76_slow_vehicle_s", "v76_entries", "v76_passed", "v76_pending", "v76_interrupted", "v76_passage_s",
          "v76_stopped_visits", "v76_stopped_s", "v76_blocked_s", "v76_both_blocked_s",
          "v76_spillback_s", "v76_rear_end", "v76_rear_end_30m", "v76_both_rear_end",
          "v76_both_rear_end_30m", "j302_major_passed", "j302_major_stopped_s",
          "j302_minor_passed", "j302_minor_stopped_s", "j302_crossing", "j302_collisions")
PEAKS = ("v76_max_queue_vehicles", "v76_max_queue_m", "v76_max_stopped_vehicles")


def site302(directory):
    """Measure both conflict and collision coordinates in this network's frame."""
    node = ET.parse(directory / "network.net.xml").find("junction[@id='302']")
    if node is None or node.get("type") != "priority":
        raise ValueError("Missing VA 302 priority junction")
    center = float(node.get("x")), float(node.get("y"))
    collisions = sum(paired._distance(center, e["x"], e["y"]) <= RADIUS_M
                     for e in hourly.incidents(directory))
    conflicts = 0
    report = directory / "ssam.csv"
    if report.exists():
        with report.open(encoding="utf-8-sig", newline="") as stream:
            next(line for line in stream if line.startswith("Conflict Listing,"))
            for row in csv.DictReader(stream, skipinitialspace=True):
                if row["ConflictType"] == "crossing":
                    conflicts += paired._distance(center, row["X (min PET)"],
                                                  row["Y (min PET)"]) <= RADIUS_M
    return dict(j302_crossing=conflicts, j302_collisions=collisions)


def _validate(row, audit, history, slow):
    for key in ("network", "policy", "guard67", "seed", "step", "duration", "demand_sha256",
                "network_sha256", "j67_rear_end_30m"):
        if row[key] != audit[key]:
            raise ValueError(f"Unmatched v76 observation for {key}")
    if (any(not math.isfinite(audit[k]) or audit[k] < 0 for k in TOTALS + PEAKS)
            or audit["v76_entries"] != sum(audit[k] for k in
                                           ("v76_passed", "v76_pending", "v76_interrupted"))
            or audit["v76_stopped_visits"] > audit["v76_entries"]
            or audit["v76_rear_end_30m"] > min(row["j67_rear_end_30m"], audit["v76_rear_end"])
            or audit["j302_collisions"] > row["collisions"]
            or audit["j302_crossing"] > row["crossing"]
            or not audit["v76_spillback_s"] <= audit["v76_blocked_s"] <= row["duration"]):
        raise ValueError("Inconsistent exit observations")
    if row["seed"] == 1:
        if (not history or len(history) * row["step"] != row["duration"]
                or any(len(q) != 2 or any(type(x) is not int or x < 0 for x in q) for q in history)
                or max(map(sum, history)) != audit["v76_max_stopped_vehicles"]
                or sum(map(sum, history)) * row["step"] != audit["v76_stopped_s"]):
            raise ValueError("Exit history disagrees with measured stops")
        if (not slow or len(slow) != len(history)
                or any(len(q) != 2 or any(type(x) is not int or x < 0 for x in q) for q in slow)
                or max(map(max, slow)) != audit["v76_max_queue_vehicles"]
                or sum(max(q) >= 2 for q in slow) * row["step"] != audit["v76_queue_s"]):
            raise ValueError("Queue history disagrees with observed slow vehicles")


def _combine(row, observations):
    """Sum durations and counts, take maxima and weight means by completed visits."""
    values = {k: sum(obs[k] for obs in observations) for k in TOTALS}
    values.update({k: max(obs[k] for obs in observations) for k in PEAKS})
    passed, visits = values["v76_passed"], values["v76_entries"]
    values.update(v76_mean_passage_s=values["v76_passage_s"] / passed if passed else None,
                  v76_stop_pct=100 * values["v76_stopped_visits"] / visits if visits else None,
                  v76_rear_per_1000_visits=1000 * values["v76_rear_end"] / visits if visits else None,
                  j302_radius_m=RADIUS_M)
    return dict(row, **values)


def compare(roots, observations, *, cached_stops=False):
    """Compare the same baseline independently to both improved controllers."""
    trials = {}
    rows = []
    for variant in ("previous", "improved"):
        study, visits = paired.analyze(roots["baseline"], roots[variant], cached_stops=cached_stops)
        downstream = {(r["network"], r["policy"], r["seed"]): r
                      for r in visits if r["junction"] == "102"}
        for item in study["rows"]:
            name = variant if item["policy"] == "improved" else "baseline"
            key = name, item["network"], item["seed"]
            if item["guard67"] != MODES[name]:
                raise ValueError(f"Unexpected controller in {key}")
            if key in trials:
                if trials[key] != item:
                    raise ValueError(f"Baseline changed between analyses at {key}")
                continue
            trials[key] = item
            seeds = paired.SEEDS if item["seed"] == "pooled" else (item["seed"],)
            measures = [observations[name, item["network"], s][0] for s in seeds]
            if item["seed"] != "pooled":
                _validate(item, *observations[key])
            observed = [downstream[item["network"], item["policy"], s] for s in seeds]
            counts = {"j102_" + k: sum(r[k] for r in observed) for k in paired.COUNTS}
            entries = counts["j102_entries"]
            counts["j102_stop_pct"] = 100 * counts["j102_stopped"] / entries if entries else None
            rows.append(dict(variant=name, **_combine(item, measures), **counts))
    return rows


def export(output, rows, observations, jobs):
    """Publish the same estimates in CSV and in the interactive viewer."""
    collisions = variants.incidents(jobs)
    counts = Counter((c["variant"], c["network"], c["seed"]) for c in collisions)
    public = []
    for row in rows:
        key = row["variant"], row["network"], row["seed"]
        if row["seed"] != "pooled" and row["collisions"] != counts[key]:
            raise ValueError(f"Unmatched collisions at {key}")
        public.append(dict(row, q76=observations[key][1], slow76=observations[key][2])
                      if row["seed"] == 1 else row)
    output.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        hourly._table(stage / "exits.csv", rows[0].keys(), rows)
        hourly._table(stage / "exit-collisions.csv",
                      ("variant", "network", "seed", "time", "type", "lane", "first",
                       "second", "first_m_s", "second_m_s", "x", "y"), collisions)
        hourly._table(stage / "exit-incident-frames.csv", variants.FRAME_FIELDS,
                      variants.incident_frames(jobs))
        script = json.dumps(dict(rows=public), allow_nan=False, separators=(",", ":"))
        (stage / "exits.js").write_text("window.AREBIC_EXITS=" + script + ";\n", encoding="utf8")
        for path in stage.iterdir():
            path.replace(output / path.name)
    if output.resolve() == Path("docs").resolve():
        version_assets()


def _audit(job):
    directory, _, seed, _ = job
    stops.save(stops.report(directory), directory / "stops.csv")
    history = [] if seed == 1 else None
    slow = [] if seed == 1 else None
    audit = exit_audit.report(directory, history=history, slow_history=slow)
    return dict(audit, **site302(directory)), history, slow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (*MODES, "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--run-previous", action="store_true",
                        help="run the six previous-controller trials on the corrected network")
    args = parser.parse_args()
    roots = {k: getattr(args, k) for k in MODES}
    if args.workers < 1 or len({p.resolve() for p in roots.values()}) != len(roots):
        parser.error("Choose three distinct trial roots and a positive worker count")
    jobs = [job for name, root in roots.items() for job in variants.directories(root, name)]
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=get_context("spawn")) as pool:
        if args.run_previous:
            pending = list(variants.directories(roots["previous"], "warning"))
            if any(d.exists() for d, *_ in pending):
                raise ValueError("Use a new output location for the previous controller")
            list(pool.map(variants._trial, pending))
        audits = list(pool.map(_audit, jobs))
    observations = {(name, n, s): audit for (_, n, s, name), audit in zip(jobs, audits)}
    rows = compare(roots, observations, cached_stops=True)
    export(args.output, rows, observations, jobs)


if __name__ == "__main__":
    main()
