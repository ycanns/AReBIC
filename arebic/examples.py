"""Regenerate single-junction examples. See arebic.hourly for the VA replays."""

import argparse
from dataclasses import replace
import hashlib
import re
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


def version_assets():
    """Keep prior GitHub Pages caches from mixing files across releases."""
    _version_page("index.html", (
        "lang.js", "style.css", "viewer.js", "demo.js", "comparison.js", "stream.js", "hour.js",
        "prior.js", "improved.js", "paired.js", "exits.js", "requests.js", "turns.js", "indicators.js",
        "rse.js", "traffic.js", "traffic-data.js", "vehicle-events.js", "vehicle-data.js",
        "vehicle-profile.js", "od-data.js", "od.js", "od-map.js",
    ))
    _version_page("fourway.html", ("lang.js", "fourway.css", "fourway.js", "fourway-view.js"))


def _version_page(page, names):
    index = Path(__file__).resolve().parents[1] / "docs" / page
    html = index.read_text(encoding="utf8")
    for name in names:
        version = hashlib.sha256((index.parent / name).read_bytes()).hexdigest()[:12]
        pattern = '"' + re.escape(name) + r'(?:\?v=[0-9a-f]+)?"'
        html, count = re.subn(pattern, f'"{name}?v={version}"', html)
        if count != 1:
            raise ValueError(f"Expected exactly one {name} reference")
    index.write_text(html, encoding="utf8")


def requests(root):
    """Separate short request-order and hybrid runs. Never pool with archived trials."""
    examples = {}
    specs = [Experiment(network=n, orchestrate=True, safety=True, ssam=True)
             for n in ("single", "va", "district")]
    specs.extend(Experiment(network=n, hybrid=True, penetration=.5, safety=True, ssam=True)
                 for n in ("va", "district"))
    for experiment in specs:
        study = "hybrid" if experiment.hybrid else "requests"
        key = experiment.network + "_" + study
        directory = root / key
        s = run(experiment, directory, replay=True)
        if s["collisions"] or s["teleports"]:
            saved = Path(mkdtemp(prefix="check-", dir="runs")) / key
            copytree(directory, saved)
            raise RuntimeError(f"Inspect collisions or teleports in {saved}")
        record = json.loads((directory / "replay.json").read_text(encoding="utf8"))
        record["study"] = study
        examples[key] = record
    payload = json.dumps(examples, separators=(",", ":"), allow_nan=False)
    return "window.AREBIC_REQUESTS=" + payload + ";\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets-only", action="store_true",
                        help="refresh browser cache keys without re-running SUMO")
    if parser.parse_args().assets_only:
        version_assets()
        return
    check_ssam()
    examples = {}
    base = Experiment(safety=True, ssam=True)
    fixed = replace(base, mode="fixed")
    Path("runs").mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="examples-", dir="runs") as temp:
        for name, experiment in (
            ("demo", base),
            ("half", replace(base, penetration=0.5)),
            ("unequipped", replace(base, penetration=0.0)),
            ("fixed", fixed),
            ("optimized", fixed),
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
        traces = Path(temp) / "requests.js"
        traces.write_text(requests(Path(temp) / "requests"), encoding="utf8")
        traces.replace("docs/requests.js")
        output.replace("docs/demo.js")
        table.replace("docs/comparison.js")
    version_assets()


if __name__ == "__main__":
    main()
