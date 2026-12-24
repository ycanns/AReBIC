"""Regenerate the browser examples using real SUMO and USDOT SSAM runs."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from shutil import copytree

from .assessment import check_ssam
from .optimize import optimize
from .simulation import Experiment, run


def _comparison(report):
    fields = ("candidate", "cycle_s", "greens", "system_time_s", "arrived",
              "ssam_conflicts", "feasible")
    rows = [{key: row[key] for key in fields} for row in report["results"]]
    result = dict(rows=rows, pareto_candidates=report["pareto_candidates"],
                  best=report["best"]["candidate"])
    return "window.AREBIC_COMPARISON=" + json.dumps(result, allow_nan=False, indent=2) + ";\n"


def main():
    check_ssam()
    examples = {}
    base = Experiment(safety=True, ssam=True)
    fixed = replace(base, mode="fixed")
    region = replace(fixed, duration=300, penetration=0.5)
    Path("runs").mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="examples-", dir="runs") as temp:
        for name, experiment in (
            ("demo", base),
            ("half", replace(base, penetration=0.5)),
            ("unequipped", replace(base, penetration=0.0)),
            ("fixed", fixed),
            ("optimized", fixed),
            ("va", replace(region, network="va", scale=0.25)),
            ("district", replace(region, network="district", scale=0.50)),
        ):
            directory = Path(temp) / name
            if name == "optimized":
                report = optimize(fixed, directory, cycles=(68, 78, 88), workers=4, replay=True)
                directory /= report["best_directory"]
            else:
                run(experiment, directory, replay=True)
            record = json.loads((directory / "replay.json").read_text(encoding="utf8"))
            s = record["summary"]
            if s["collisions"] or s["teleports"]:
                saved = Path(mkdtemp(prefix="check-", dir="runs")) / name
                copytree(directory, saved)
                raise RuntimeError(f"Inspect collisions or teleports in {saved}")
            if experiment.network != "single":
                # Sample once per second for the website. SSM and SSAM use every step.
                record["frames"] = record["frames"][1::2]
                record["replay_step"] = 2 * experiment.step
            print(name, s["arrived"], s["ssm_conflicts"], s["ssam_conflicts"], s["greens"])
            examples[name] = record
        payload = json.dumps(examples, separators=(",", ":"), allow_nan=False)
        output = Path(temp) / "demo.js"
        output.write_text("window.AREBIC_DEMOS=" + payload + ";\n", encoding="utf8")
        # Reuse the four green times imported from the 170 s McT7F9 TOF.
        # Regeneration therefore does not depend on access to third-party files.
        imported = replace(fixed, greens=(25, 35, 55, 35), duration=600)
        comparison = optimize(imported, Path(temp) / "comparison", cycles=(120, 150, 170),
                              workers=4)
        table = Path(temp) / "comparison.js"
        table.write_text(_comparison(comparison), encoding="utf8")
        output.replace("docs/demo.js")
        table.replace("docs/comparison.js")


if __name__ == "__main__":
    main()
