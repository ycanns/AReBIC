"""Regenerate the bundled GitHub Pages examples with the same travel demand."""

import json
from pathlib import Path

from .simulation import Experiment, run


def main():
    examples = []
    for name, experiment in (
        ("demo", Experiment()),
        ("half", Experiment(penetration=0.5)),
        ("unequipped", Experiment(penetration=0.0)),
        ("fixed", Experiment(mode="fixed")),
    ):
        directory = Path("runs") / name
        result = run(experiment, directory, replay=True)
        print(name, result)
        examples.append(json.loads((directory / "replay.json").read_text(encoding="utf8")))
    payload = json.dumps(examples, separators=(",", ":"), allow_nan=False)
    Path("docs/demo.js").write_text("window.AREBIC_DEMOS=" + payload + ";\n", encoding="utf8")


if __name__ == "__main__":
    main()
