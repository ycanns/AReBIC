"""Run one AReBIC / SUMO experiment from the command line."""

import argparse
import json
from pathlib import Path

from .simulation import Experiment, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=int, default=120, help="simulation seconds (default 120)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--scale", type=float, default=1, help="multiplier on original OD counts")
    parser.add_argument("--penetration", type=float, default=1, help="equipped vehicle fraction (0..1)")
    parser.add_argument("--mode", choices=("arebic", "fixed"), default="arebic")
    parser.add_argument("--step", type=float, choices=(0.1, 0.2, 0.5, 1.0), default=0.5)
    parser.add_argument("--gui", action="store_true", help="show the live SUMO GUI")
    parser.add_argument("--replay", action="store_true", help="save browser replay.json")
    parser.add_argument("--output", type=Path, help="output directory (default runs/MODE)")
    args = parser.parse_args()
    experiment = Experiment(args.duration, args.seed, args.scale, args.penetration,
                            args.mode, args.step)
    directory = args.output or Path("runs") / args.mode
    try:
        result = run(experiment, directory, gui=args.gui, replay=args.replay)
    except (ValueError, FileNotFoundError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    print(f"Output: {directory.resolve()}")


if __name__ == "__main__":
    main()
