"""Exercise command selection without launching external processes."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arebic.__main__ import main
from arebic.simulation import Experiment
from arebic.transyt import TransytTiming


class CliTests(unittest.TestCase):
    def setUp(self):
        self.single = self.mock("run", {})
        self.batch = self.mock("run_batch", {})
        self.regions = self.mock("evaluate_region", {"results": []})
        self.search = self.mock("optimize", {
            "results": [{}, {}], "best_directory": "candidate-002",
            "best": {"candidate": 2, "cycle_s": 75, "system_time_s": 480.25, "seed": 1},
        })

    def mock(self, name, result):
        stub = patch("arebic.__main__." + name, return_value=result)
        self.addCleanup(stub.stop)
        return stub.start()

    def invoke(self, *args):
        with redirect_stdout(io.StringIO()) as stream:
            main(args)
        return json.JSONDecoder().raw_decode(stream.getvalue())[0]

    def test_default_experiment_and_legacy_flags(self):
        self.invoke()
        self.single.assert_called_once_with(Experiment(), Path("runs/arebic"),
                                            gui=False, replay=False)
        self.invoke("--duration", "400", "--seed", "7", "--penetration", ".4",
                    "--scale", ".7", "--step", ".2", "--threads", "2", "--gpu",
                    "--gui", "--replay", "--safety", "--output", "runs/demo")
        expected = Experiment(duration=400, seed=7, penetration=0.4, scale=0.7,
                              step=0.2, threads=2, backend="metal", safety=True)
        self.single.assert_called_with(expected, Path("runs/demo"), gui=True, replay=True)

    def test_regions_and_batch_workers(self):
        for network in ("va", "district"):
            self.invoke("--network", network, "--ssam")
            exp = Experiment(network=network, mode="fixed", ssam=True, safety=True)
            self.single.assert_called_with(exp, Path("runs") / network, gui=False, replay=False)
        self.invoke("--workers", "2")
        self.batch.assert_called_once_with(Experiment(), Path("runs/arebic-batch"),
                                           workers=2, replications=2, replay=False)
        self.invoke("--network", "va", "--workers", "2", "--replications", "4")
        self.batch.assert_called_with(Experiment(mode="fixed", network="va"), Path("runs/va-batch"),
                                      workers=2, replications=4, replay=False)

    def test_regional_selection_and_comparison(self):
        self.invoke("--network", "va", "--mode", "arebic")
        self.single.assert_called_once_with(Experiment(network="va"), Path("runs/va-arebic"),
                                            gui=False, replay=False)
        self.invoke("--network", "va", "--compare", "--workers", "3", "--gpu", "--ssam", "--replay")
        self.regions.assert_called_once_with(
            Experiment(network="va", backend="metal", ssam=True, safety=True),
            Path("runs/va-compare"), workers=3, compare=True, replay=True)
        self.invoke("--network", "district", "--optimize")
        self.regions.assert_called_with(
            Experiment(network="district", mode="fixed", safety=True),
            Path("runs/district-optimize"), workers=1, compare=False, replay=False)
        self.batch.assert_not_called()

    def test_improved_regional_option(self):
        self.invoke("--network", "va", "--improved")
        self.single.assert_called_once_with(Experiment(network="va", improved=True),
                                            Path("runs/va-improved"), gui=False, replay=False)
        for opts in ([], ["--network", "va", "--mode", "fixed"], ["--network", "va", "--compare"],
                     ["--network", "district", "--gpu"]):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                self.invoke("--improved", *opts)

    def test_hourly_regional_ssam_without_online_ssm(self):
        self.invoke("--network", "va", "--compare", "--duration", "3600",
                    "--penetration", "0.5", "--ssam-only")
        self.regions.assert_called_once_with(
            Experiment(network="va", duration=3600, penetration=.5, ssam=True, ssam_only=True),
            Path("runs/va-compare"), workers=1, compare=True, replay=False)

    def test_fixed_green_plan_and_optimization_workers(self):
        self.invoke("--greens", "20,7,16,17")
        self.single.assert_called_once_with(
            Experiment(mode="fixed", greens=(20, 7, 16, 17)), Path("runs/fixed"),
            gui=False, replay=False)
        result = self.invoke("--optimize", "--workers", "3", "--replay")
        self.search.assert_called_once_with(
            Experiment(mode="fixed", safety=True), Path("runs/optimize"),
            cycles=(68, 78, 88), workers=3, replay=True)
        self.batch.assert_not_called()
        self.assertEqual(result["best_directory"], "candidate-002")
        self.assertEqual(result["best"]["cycle_s"], 75)
        self.assertNotIn("results", result)

    def test_transyt_input_minima_and_cycle_override(self):
        timing = TransytTiming("TIN", 1, (1, 2, 3, 4), (12, 33, 20, 30),
                               (10, 18, 15, 12), (80, 85, 90, 95, 100))
        importer = self.mock("load_transyt", timing)
        args = ("--transyt", "/private/example/timing.tin", "--optimize")
        result = self.invoke(*args)
        importer.assert_called_once_with(Path(args[1]), 1, (1, 2, 3, 4))
        self.assertNotIn("/private", str(result))
        self.assertEqual(result["transyt"]["min_greens"], [5, 13, 10, 7])
        exp = Experiment(mode="fixed", safety=True, greens=(7, 28, 15, 25),
                         min_greens=(5, 13, 10, 7))
        self.search.assert_called_once_with(exp, Path("runs/optimize"), cycles=timing.cycles,
                                            workers=1, replay=False)
        self.invoke(*args, "--cycles", "85,95")
        self.assertEqual(self.search.call_args.kwargs["cycles"], (85, 95))

    def test_import_real_report_syntax_and_reorder(self):
        with TemporaryDirectory() as temp:
            report = Path(temp) / "sample.tof"
            report.write_text("System Cycle Length = 95 Seconds\n"
                              "Intersection 3 Pretimed - Splits Optimized\n"
                              "Phase Start (No.): 1 2 3 4\nSplits (sec): 12 33 20 30\n")
            result = self.invoke("--transyt", str(report), "--node", "3",
                                 "--phase-order", "4,2,1,3")
        self.assertEqual(result["transyt"]["node"], 3)
        self.assertEqual(result["transyt"]["phase_order"], [4, 2, 1, 3])
        self.assertEqual(self.single.call_args.args[0].greens, (25, 28, 7, 15))

    def test_import_error_does_not_expose_source_path(self):
        with TemporaryDirectory() as temp, redirect_stderr(io.StringIO()) as stream:
            with self.assertRaises(SystemExit):
                main(["--transyt", str(Path(temp) / "missing.tin")])
            self.assertIn("Cannot read --transyt", stream.getvalue())
            self.assertNotIn(temp, stream.getvalue())

    def test_reject_incompatible_commands_before_simulation(self):
        invalid = (
            "--ssam-only", "--network va --ssam-only --ssam", "--network va --ssam-only --safety",
            "--network va --mode arebic --compare", "--network district --greens 18,6,18,16",
            "--network va --transyt x.tin", "--network va --optimize --cycles 60", "--compare",
            "--network district --compare --gui", "--network va --compare --replications 0", "--node 1",
            "--phase-order 1,2,3,4", "--greens 18,6,18,16 --transyt x.tin",
            "--mode arebic --greens 18,6,18,16", "--mode arebic --optimize",
            "--optimize --gpu", "--optimize --gui", "--optimize --replications 2",
            "--greens 20,5,4,20", "--greens 10,5,5", "--greens 20,5,,7",
            "--cycles 64,74", "--optimize --workers 0", "--workers 3 --gui",
        )
        for command in invalid:
            with self.subTest(command=command), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(command.split())
                self.assertEqual(error.exception.code, 2)
        self.single.assert_not_called()
        self.batch.assert_not_called()
        self.search.assert_not_called()
