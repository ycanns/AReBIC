"""Run the paired VA controller study and optionally publish both improved replays."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

from . import hourly, paired, stops
from .examples import version_assets
from .simulation import Experiment, run


def _run(job):
    directory, network, seed, policy = job
    experiment = Experiment(network=network, seed=seed, duration=3600, scale=1.,
                            penetration=.5, step=.5, mode="arebic", improved=policy == "improved",
                            ssam=True, ssam_only=True)
    run(experiment, directory)


def simulate(before, after, workers, *, run_baseline=False):
    """Never overwrite an existing trial, including a partially written one."""
    jobs = []
    for network in paired.NETWORKS:
        for seed in paired.SEEDS:
            for root, policy in ((before, "arebic"), (after, "improved")):
                path = root / network / f"seed-{seed}" / policy
                if policy == "arebic" and not run_baseline:
                    if not (path / "summary.json").is_file():
                        raise ValueError(f"Missing baseline {path}. Use --run-baseline for fresh trials.")
                    continue
                if path.exists():
                    raise ValueError(f"Choose a new output location or use --analyze-only: {path}")
                jobs.append((path, network, seed, policy))
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        list(pool.map(_run, jobs))


def _check_baseline(network, docs, report, index, directory):
    """The viewer's three existing policies and the new pair must share a baseline."""
    if hourly.geometry(directory) != index["maps"][network]:
        raise ValueError(f"Mismatched replay geometry for {network}")
    with (docs / f"{network}-trials.csv").open(newline="", encoding="utf8") as f:
        old = {int(r["seed"]): r for r in csv.DictReader(f) if r["policy"] == "arebic"}
    first = index["records"][network + "_arebic"]["summary"]
    for row in report["rows"]:
        if row["network"] != network or row["policy"] != "arebic" or row["seed"] == "pooled":
            continue
        seed = row["seed"]
        for key in ("demand_sha256", "arrived", "total_delay_s", "vehicle_km",
                    "collisions", "teleports", "ssam_conflicts"):
            if old[seed][key] != str(row[key]) or (seed == 1 and row[key] != first[key]):
                raise ValueError(f"Rebuild the baseline site before publishing {network}/{seed}/{key}")


def publish(after, report, visits, docs=Path("docs")):
    """Stage the pair in isolation, preserving all original replay minutes."""
    index = hourly.manifest(docs, "hour.js", "AREBIC_HOUR")
    base = hourly.track_names(index)
    records, events = {}, []
    with TemporaryDirectory(dir=after) as tmp:
        stage = Path(tmp)
        paired.publish(report, visits, stage)
        for network in paired.NETWORKS:
            paths = [after / network / f"seed-{seed}" / "improved" for seed in paired.SEEDS]
            first = paths[0]
            _check_baseline(network, docs, report, index, first)
            pooled = next(r.copy() for r in report["rows"] if r["network"] == network and
                          r["policy"] == "improved" and r["seed"] == "pooled")
            summaries = [json.loads((d / "summary.json").read_text()) for d in paths]
            for key in ("ssam_min_ttc_s", "ssam_min_pet_s"):
                pooled[key] = min((s[key] for s in summaries if s.get(key) is not None), default=None)
            for d, s in zip(paths, summaries):
                events.extend(dict(e, network=network, seed=s["seed"], policy="improved")
                              for e in hourly.incidents(d))
            observed = {r["junction"]: {k: r[k] for k in stops.FIELDS}
                        for r in visits if r["network"] == network and r["policy"] == "improved"
                        and r["seed"] == 1}
            packed = hourly.pack(first, stage / "tracks")
            records[network + "_improved"] = dict(hourly.record(first, packed),
                                                  pooled=pooled, stops=observed)
        hourly._table(stage / "improved-collisions.csv",
                      ("network", "seed", "policy", "time", "type", "lane", "first", "second",
                       "first_m_s", "second_m_s", "x", "y"), events)
        data = dict(records=records)
        (stage / "improved.js").write_text("window.AREBIC_IMPROVED=" + hourly._json(data) + ";\n",
                                           encoding="utf8")
        keep = base | hourly.track_names(data)
        for track in (stage / "tracks").iterdir():
            track.replace(docs / "tracks" / track.name)
        for path in stage.iterdir():
            if path.is_file():
                path.replace(docs / path.name)
        version_assets()
        for path in (docs / "tracks").glob("*.js"):
            if path.name not in keep and len(path.stem) == 20 and all(c in "0123456789abcdef" for c in path.stem):
                path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, type=Path, help="baseline trial root")
    parser.add_argument("--after", required=True, type=Path, help="improved trial root")
    parser.add_argument("--workers", type=int, default=3)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run-baseline", action="store_true", help="also simulate a fresh baseline")
    action.add_argument("--analyze-only", action="store_true", help="use both sets of existing runs")
    parser.add_argument("--cached-stops", action="store_true", help="use previously audited stops.csv files")
    parser.add_argument("--publish", action="store_true", help="update docs for the matching baseline")
    args = parser.parse_args()
    if args.workers < 1 or (args.cached_stops and not args.analyze_only):
        parser.error("Use positive workers and --cached-stops only with --analyze-only")
    if not args.analyze_only:
        simulate(args.before, args.after, args.workers, run_baseline=args.run_baseline)
    report, visits = paired.analyze(args.before, args.after, cached_stops=args.cached_stops)
    paired.publish(report, visits, args.after, write_json=True)
    if args.publish:
        publish(args.after, report, visits)
    print(json.dumps([r for r in report["rows"] if r["seed"] == "pooled"], indent=2))


if __name__ == "__main__":
    main()
