"""Run a SUMO experiment, replicate independent seeds or compare signal plans."""

import argparse
import json
import os
from pathlib import Path

from .batch import run_batch
from .comparison import evaluate_region, repeat_comparison
from .optimize import optimize
from .scenario import DEFAULT_GREENS
from .simulation import Experiment, run
from .transyt import CLEARANCE, PHASES, load_transyt


def _integers(value):
    try:
        return tuple(int(part) for part in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a comma-separated list of integers") from exc


def _parser():
    parser = argparse.ArgumentParser(prog="python -m arebic", description=__doc__)
    parser.add_argument("--network", choices=("single", "va", "district"), default="single")
    parser.add_argument("--duration", type=int, default=120, help="simulation seconds (default 120)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--scale", type=float, default=1, help="multiplier on original OD counts")
    parser.add_argument("--penetration", type=float, default=1, help="equipped vehicle fraction (0..1)")
    parser.add_argument("--mode", choices=("arebic", "fixed"),
                        help="default arebic, or fixed for regions and signal timing options")
    parser.add_argument("--improved", action="store_true",
                        help="use cooperative regional AReBIC with rolling platoon reservations (CPU)")
    parser.add_argument("--orchestrate", action="store_true",
                        help="request-order AReBIC using measured acceleration on all networks (CPU)")
    parser.add_argument("--hybrid", action="store_true",
                        help="combine upstream vehicle requests with regional cooperative windows (CPU)")
    parser.add_argument("--guard67", choices=("off", "lanes", "warning", "queue"), default="",
                        help="67 safety study under --improved: off, lanes only, or lanes and "
                             "headway alerts. The default queue also meters v76 with signal 102")
    parser.add_argument("--step", type=float, choices=(0.1, 0.2, 0.5, 1.0), default=0.5)
    parser.add_argument("--threads", type=int, default=1, help="experimental SUMO threads per run")
    action = parser.add_mutually_exclusive_group()
    parser.add_argument("--replications", type=int, help="consecutive seeds starting at --seed")
    action.add_argument("--compare", action="store_true",
                        help="match fixed, optimized and AReBIC on one VA demand sample with SSM")
    action.add_argument("--optimize", action="store_true",
                        help="select fixed timings on the chosen network with SSM enabled")
    parser.add_argument("--workers", type=int,
                        help="concurrent runs (alone, also sets the number of replications)")
    device = parser.add_mutually_exclusive_group()
    device.add_argument("--backend", choices=("cpu", "metal"), default="cpu",
                        help="AReBIC reservation scheduler (default cpu)")
    device.add_argument("--gpu", dest="backend", action="store_const", const="metal",
                        help="use Apple Metal to schedule live reservations")
    parser.add_argument("--safety", action="store_true", help="record SUMO SSM encounters")
    analysis = parser.add_mutually_exclusive_group()
    analysis.add_argument("--ssam", action="store_true", help="also export TRJ and run USDOT SSAM")
    analysis.add_argument("--ssam-only", action="store_true",
                          help="regional runs: analyze all trajectories with USDOT SSAM, omit SUMO SSM")
    parser.add_argument("--gui", action="store_true", help="show the live SUMO GUI")
    parser.add_argument("--replay", action="store_true", help="save browser replay.json")
    parser.add_argument("--output", type=Path, help="use a fresh directory per batch or search")
    timing = parser.add_argument_group("single-junction fixed signals")
    source = timing.add_mutually_exclusive_group()
    source.add_argument("--greens", type=_integers, metavar="G1,G2,G3,G4",
                        help="green seconds by stage (default 18,6,18,16)")
    source.add_argument("--transyt", type=Path, metavar="PATH",
                        help="import timings from a TRANSYT-7F .TIN, .TOF or ZIP")
    timing.add_argument("--node", type=int, help="TRANSYT intersection number (default 1)")
    timing.add_argument("--phase-order", type=_integers, metavar="P1,P2,P3,P4",
                        help="TRANSYT phase numbers in SUMO stage order (default 1,2,3,4)")
    timing.add_argument("--cycles", type=_integers, metavar="C1,C2,...",
                        help="cycle seconds for --optimize (default imported cycles or 68,78,88)")
    return parser


def _execute(args):
    if args.hybrid and (args.optimize or args.compare):
        raise ValueError("Run --hybrid separately from the fixed-plan comparison")
    if args.orchestrate and (args.optimize or args.compare):
        raise ValueError("Run --orchestrate separately from historical plan comparisons")
    if args.improved and (args.optimize or args.compare or args.mode == "fixed"):
        raise ValueError("Use --improved with regional AReBIC, or python -m arebic.upgrade to compare")
    if args.optimize and args.replications is not None:
        raise ValueError("Use --compare to repeat paired VA signal searches")
    if args.compare and (args.network == "single" or args.mode is not None):
        raise ValueError("--compare runs all policies on --network va or district, omit --mode")
    if args.network != "single" and args.cycles is not None:
        raise ValueError("--cycles is only used by the single-junction optimizer")
    custom = args.greens is not None or args.transyt is not None
    if args.network != "single" and custom:
        raise ValueError("--greens and --transyt require --network single")
    fixed = custom or args.optimize or args.network != "single"
    if (custom or args.optimize) and args.mode == "arebic":
        raise ValueError("Timing options require --mode fixed")
    if args.transyt is None and (args.node is not None or args.phase_order is not None):
        raise ValueError("--node and --phase-order require --transyt")
    if args.cycles is not None and not args.optimize:
        raise ValueError("--cycles requires --optimize")
    batch = not (args.optimize or args.compare) and (args.replications is not None or args.workers is not None)
    if args.gui and (batch or args.optimize or args.compare):
        raise ValueError("--gui requires a single simulation")
    if args.workers is not None and args.workers < 1:
        raise ValueError("--workers must be a positive integer")

    timing = None
    greens, minimum = args.greens or DEFAULT_GREENS, (5,) * 4
    if args.transyt is not None:
        node = 1 if args.node is None else args.node
        try:
            timing = load_transyt(args.transyt, node, args.phase_order or PHASES)
        except OSError as error:
            raise ValueError(f"Cannot read --transyt input ({error.strerror})") from error
        greens = timing.greens
        minimum = tuple(max(5, split - CLEARANCE) for split in timing.minimum_splits)
    mode = args.mode or ("fixed" if fixed and not (args.compare or args.improved or args.orchestrate or args.hybrid)
                         else "arebic")
    experiment = Experiment(duration=args.duration, seed=args.seed, scale=args.scale,
                            penetration=args.penetration, mode=mode, step=args.step, improved=args.improved,
                            guard67=args.guard67, orchestrate=args.orchestrate, hybrid=args.hybrid,
                            threads=args.threads, backend=args.backend, network=args.network,
                            greens=greens, min_greens=minimum, ssam=args.ssam or args.ssam_only,
                            ssam_only=args.ssam_only, safety=args.safety or args.ssam or
                            ((args.optimize or args.compare) and not args.ssam_only))
    experiment.validate()
    name = mode if args.network == "single" else args.network
    if args.compare:
        name += "-compare"
    elif args.optimize:
        name = "optimize" if args.network == "single" else name + "-optimize"
    elif args.network != "single" and mode == "arebic":
        name += "-improved" if args.improved else "-arebic"
    if args.orchestrate:
        name += "-orchestrate"
    if args.hybrid:
        name += "-hybrid"
    if batch:
        name += "-batch"

    directory = args.output or Path("runs") / name
    if args.compare and args.replications is not None:
        report = repeat_comparison(experiment, directory, replications=args.replications,
                                   workers=args.workers or 1, replay=args.replay)
        result = {k: v for k, v in report.items() if k != "results"}
    elif args.compare or (args.optimize and args.network != "single"):
        report = evaluate_region(experiment, directory, compare=args.compare,
                                 workers=args.workers or 1, replay=args.replay)
        keys = ("policy", "requested", "not_departed", "in_network", "arrived", "total_delay_s",
                "delay_per_request_s", "vehicle_km", "collisions", "teleports", "ssm_conflicts",
                "ssm_geometry_warning", "ssam_conflicts", "ssam_per_1000_vehicle_km")
        result = dict(report, results=[{k: row[k] for k in keys if k in row}
                                       for row in report["results"]])
    elif args.optimize:
        cycles = args.cycles or (timing.cycles if timing else (68, 78, 88))
        report = optimize(experiment, directory, cycles=cycles, workers=args.workers or 1,
                          replay=args.replay)
        keys = ("candidate", "cycle_s", "greens", "system_time_s", "arrived",
                "collisions", "teleports", "ssm_conflicts", "ssam_conflicts")
        result = dict(candidates=len(report["results"]), best_directory=report["best_directory"],
                      best={k: report["best"][k] for k in keys if k in report["best"]})
        if "pareto_candidates" in report:
            result["pareto_candidates"] = report["pareto_candidates"]
    elif batch:
        count = args.replications if args.replications is not None else args.workers
        workers = args.workers or max(1, (os.cpu_count() or 1) // experiment.threads)
        result = run_batch(experiment, directory, replications=count, workers=workers,
                           replay=args.replay)
    else:
        result = run(experiment, directory, gui=args.gui, replay=args.replay)
    if timing:
        result = dict(transyt=dict(source=timing.source, node=timing.node,
                                   phase_order=timing.order, splits=timing.splits,
                                   greens=greens, min_greens=minimum, cycles=timing.cycles),
                      **result)
    return result, directory


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        result, directory = _execute(args)
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    print(f"Output {directory}")


if __name__ == "__main__":
    main()
