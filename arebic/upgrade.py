"""Run the paired VA controller study and publish each baseline with its own improved replay."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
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


def _replay(root, network, policy, report, visits, tracks, events):
    """Bind a controller to its own seed-1 map, observations and audited event list."""
    rows = {r["seed"]: r for r in report["rows"] if r["network"] == network and r["policy"] == policy}
    pooled = rows["pooled"].copy()
    summaries = []
    for seed in paired.SEEDS:
        directory = root / network / f"seed-{seed}" / policy
        summary = json.loads((directory / "summary.json").read_text())
        digest = sha256((directory / "network.net.xml").read_bytes()).hexdigest()
        if (digest != pooled["network_sha256"] or digest != rows[seed]["network_sha256"] or
                any(rows[seed][k] != summary[k] for k in
                    ("network", "seed", "policy", "demand_sha256", *paired.METRICS))):
            raise ValueError(f"Replay does not match the paired study in {directory}")
        summaries.append(summary)
        events.extend(dict(e, network=network, seed=seed, policy=policy)
                      for e in hourly.incidents(directory))
    for key in ("ssam_min_ttc_s", "ssam_min_pet_s"):
        pooled[key] = min((s[key] for s in summaries if s.get(key) is not None), default=None)
    observed = {r["junction"]: {k: r[k] for k in stops.FIELDS}
                for r in visits if r["network"] == network and r["policy"] == policy and r["seed"] == 1}
    first = root / network / "seed-1" / policy
    return dict(hourly.record(first, hourly.pack(first, tracks)), pooled=pooled, stops=observed)


def publish(before, after, report, visits, docs=Path("docs")):
    """Keep the three archived trials and the restored two-controller study separate."""
    index = hourly.manifest(docs, "hour.js", "AREBIC_HOUR")
    base = hourly.track_names(index)
    maps, records, events = {}, {}, []
    with TemporaryDirectory(dir=after) as tmp:
        stage = Path(tmp)
        paired.publish(report, visits, stage)
        for network in paired.NETWORKS:
            maps[network] = hourly.geometry(before / network / "seed-1" / "arebic")
            if not any(j["id"] == "299" for j in maps[network]["priority"]):
                raise ValueError(f"Expected the restored 299/300 conflict area in {network}")
            for root, policy in zip((before, after), paired.POLICIES):
                records[network + "_" + policy] = _replay(
                    root, network, policy, report, visits, stage / "tracks", events)
        fields = ("network", "seed", "policy", "time", "type", "lane", "first", "second",
                  "first_m_s", "second_m_s", "x", "y")
        hourly._table(stage / "paired-collisions.csv", fields, events)
        # Preserve the original improved-only download address.
        hourly._table(stage / "improved-collisions.csv",
                      fields, (e for e in events if e["policy"] == "improved"))
        data = dict(maps=maps, records=records)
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
    parser.add_argument("--publish", action="store_true", help="publish both controllers on the restored network")
    args = parser.parse_args()
    if args.workers < 1 or (args.cached_stops and not args.analyze_only):
        parser.error("Use positive workers and --cached-stops only with --analyze-only")
    if not args.analyze_only:
        simulate(args.before, args.after, args.workers, run_baseline=args.run_baseline)
    report, visits = paired.analyze(args.before, args.after, cached_stops=args.cached_stops)
    paired.publish(report, visits, args.after, write_json=True)
    if args.publish:
        publish(args.before, args.after, report, visits)
    print(json.dumps([r for r in report["rows"] if r["seed"] == "pooled"], indent=2))


if __name__ == "__main__":
    main()
