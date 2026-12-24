"""Batch validation and reproducibility across independent TraCI processes."""

from concurrent.futures import Future
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic.batch import run_batch
from arebic.simulation import Experiment, run


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "batch results"

    def test_reject_invalid_batch_before_writing(self):
        for workers, count, seed in ((0, 1, 1), (1, -1, 1), (1, 2.5, 1),
                                     (1, 2, 2147483647), (1, 2, -1)):
            with self.subTest(workers=workers, count=count, seed=seed):
                with self.assertRaises(ValueError):
                    run_batch(Experiment(seed=seed), self.directory,
                              workers=workers, replications=count)
                self.assertFalse(self.directory.exists())

    def test_do_not_clobber_previous_outputs(self):
        for name in ("batch.csv", "batch.json", "seed-2"):
            with self.subTest(name=name):
                directory = self.directory / name
                directory.mkdir(parents=True)
                path = directory / name
                if name.startswith("seed-"):
                    path.mkdir()
                else:
                    path.write_text("previous")
                with self.assertRaisesRegex(ValueError, "--output"):
                    run_batch(Experiment(seed=1), directory, workers=2, replications=2)
                self.assertEqual(list(directory.iterdir()), [path])
                if path.is_file():
                    self.assertEqual(path.read_text(), "previous")

    def test_worker_failure_includes_seed_without_aggregate(self):
        failed = Future()
        failed.set_exception(RuntimeError("TraCI connection lost"))
        with patch("arebic.batch.ProcessPoolExecutor") as executor:
            pool = executor.return_value.__enter__.return_value
            pool.submit.return_value = failed
            with self.assertRaisesRegex(RuntimeError, "seed 7 .*TraCI connection lost"):
                run_batch(Experiment(seed=7), self.directory, workers=1, replications=1)
        self.assertFalse((self.directory / "batch.json").exists())
        self.assertFalse((self.directory / "batch.csv").exists())

    def test_parallel_replications_match_standalone(self):
        # Exercise the spawn context, not just a mocked executor. Requires
        # netconvert, SUMO and loopback TCP like tests/test_simulation.py.
        experiment = Experiment(seed=8, duration=70, penetration=0.5)
        batch = run_batch(experiment, self.directory, workers=4, replications=2, replay=True)
        self.assertEqual((batch["workers"], batch["replications"]), (2, 2))
        self.assertGreater(batch["elapsed_s"], 0)
        self.assertEqual(json.loads((self.directory / "batch.json").read_text()), batch)
        self.assertEqual([result["seed"] for result in batch["results"]], [8, 9])
        with (self.directory / "batch.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([row["seed"] for row in rows], ["8", "9"])
        for row, result in zip(rows, batch["results"]):
            directory = self.directory / ("seed-" + row["seed"])
            self.assertEqual(set(row), set(result))
            self.assertEqual(int(row["arrived"]), result["arrived"])
            self.assertEqual(json.loads((directory / "summary.json").read_text()), result)
            self.assertEqual(json.loads((directory / "replay.json").read_text())["summary"], result)
            self.assertEqual((result["collisions"], result["teleports"]), (0, 0))
        baseline_dir = self.directory.parent / "standalone"
        baseline = run(experiment, baseline_dir, replay=True)
        for key in ("requested", "departed", "arrived", "mean_waiting_s", "grants",
                    "speed_commands", "mean_duration_s", "collisions", "teleports"):
            self.assertEqual(batch["results"][0][key], baseline[key])
        for name in ("demand.rou.xml", "events.csv"):
            self.assertEqual((self.directory / "seed-8" / name).read_bytes(),
                             (baseline_dir / name).read_bytes())
