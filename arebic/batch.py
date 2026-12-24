"""Run independent TraCI replications in spawned processes, one seed per job."""

from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
from dataclasses import replace
import json
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .simulation import Experiment, run


def _publish(directory: Path, batch: dict) -> None:
    """Write complete files, publishing the JSON manifest last."""
    results = batch["results"]
    fields = list(dict.fromkeys(key for row in results for key in row))
    with TemporaryDirectory(dir=directory) as temp:
        table = Path(temp) / "batch.csv"
        manifest = Path(temp) / "batch.json"
        with table.open("w", newline="", encoding="utf8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for row in results:
                writer.writerow({k: json.dumps(v) if isinstance(v, dict) else v
                                 for k, v in row.items()})
        manifest.write_text(json.dumps(batch, indent=2, allow_nan=False) + "\n", encoding="utf8")
        table.replace(directory / table.name)
        manifest.replace(directory / manifest.name)


def run_batch(experiment: Experiment, directory: Path, *, replications: int,
              workers: int, replay: bool = False) -> dict:
    """Run consecutive seeds, retaining per-seed diagnostics if a job fails.

    The caller must use an importable entry point guarded by __main__.
    Each child owns its SUMO process and TraCI connection. The parent writes
    batch.csv and batch.json in seed order only after every job succeeds.
    """
    for name, value in (("replications", replications), ("workers", workers)):
        if type(value) is not int or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    experiment.validate()
    last_seed = experiment.seed + replications - 1
    replace(experiment, seed=last_seed).validate()
    seeds = range(experiment.seed, last_seed + 1)
    workers = min(workers, replications)
    directory = Path(directory).resolve()
    for name in ("batch.json", "batch.csv"):
        if (directory / name).exists():
            raise ValueError(f"Existing {directory / name}. Use a new --output for each batch.")
    destinations = {seed: directory / f"seed-{seed}" for seed in seeds}
    for path in destinations.values():
        if path.exists():
            raise ValueError(f"Existing {path}. Use a new --output for each batch.")

    directory.mkdir(parents=True, exist_ok=True)
    for path in destinations.values():
        path.mkdir()

    started = perf_counter()
    results = {}
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        jobs = {pool.submit(run, replace(experiment, seed=seed), path, replay=replay): seed
                for seed, path in destinations.items()}
        for job in as_completed(jobs):
            seed = jobs[job]
            try:
                results[seed] = job.result()
            except Exception as error:
                for pending in jobs:
                    pending.cancel()
                raise RuntimeError(f"Simulation failed for seed {seed} in "
                                   f"{destinations[seed]}: {error}") from error

    batch = {"replications": replications, "workers": workers,
             "elapsed_s": round(perf_counter() - started, 6),
             "results": [results[seed] for seed in seeds]}
    _publish(directory, batch)
    return batch
