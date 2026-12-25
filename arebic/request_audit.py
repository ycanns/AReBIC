"""Compare RSE checkpoints, advice and real grants on matched VA experiments."""
import argparse
import csv
from hashlib import sha256
import json
import math
from pathlib import Path

from .controller import CHECKPOINTS
from .cooperative import LOOKAHEAD_M
from .public_tables import table_path
from .va_geometry import load_junctions


PRIORITY_BASES = ("retained", "window", "compatible", "queue", "request")


def v75_detectors(network):
    node = load_junctions(network)["67"]
    detectors = {group[0].detector for (src, _), group in node.movements.items()
                 if src in ("v75_0", "v75_1")}
    if len(detectors) != 2:
        raise ValueError("Expected two v75 approaches to 67")
    return detectors


def audit(folder, detectors, *, details=False):
    result = json.loads((folder / "summary.json").read_text())
    policy = result["policy"]
    measured = policy in ("orchestrate", "hybrid")
    if any(result.get(flag, False) != (policy == flag) for flag in ("orchestrate", "hybrid")):
        raise ValueError(f"Inconsistent control mode in {folder}")
    max_grant = LOOKAHEAD_M if policy in ("improved", "hybrid") else CHECKPOINTS[2][0]
    row = {k: result[k] for k in (
        "network", "seed", "policy", "step", "duration", "scale", "penetration", "sumo_version",
        "requested", "not_departed", "in_network", "arrived", "total_delay_s", "collisions",
        "teleports", "grants", "speed_commands", "demand_sha256")}
    row.update(first_checkpoints=0, non_cv_checkpoints=0, far_advice=0, max_advice_m=0.,
               max_grant_m=0., j67_v75_first=0, j67_v75_far=0, j67_v75_max_m=0.)
    if details:
        row.update(far_first_checkpoints=0, j67_entries=0)
    if (row["requested"] != row["not_departed"] + row["in_network"] + row["arrived"]
            or row["demand_sha256"] != sha256((folder / "demand.rou.xml").read_bytes()).hexdigest()):
        raise ValueError(f"Demand mismatch in {folder}")
    commands = grants = 0
    with (folder / "events.csv").open(encoding="utf8", newline="") as stream:
        for e in csv.DictReader(stream):
            d = float(e["distance_m"])
            if not 0 <= d <= CHECKPOINTS[0][0]:
                raise ValueError(f"Event outside the buffer in {folder}")
            if measured and not (float(e["first_seen_s"]) <= float(e["time_s"])
                                 and math.isfinite(float(e["acceleration_m_s2"]))):
                raise ValueError(f"Invalid request or acceleration in {folder}")
            if policy == "hybrid" and e["arrival_s"] and not (
                    e["priority_basis"] in PRIORITY_BASES and int(e["plan_rank"]) > 0
                    and math.isfinite(float(e["queue_shift_s"]))):
                raise ValueError(f"Invalid hybrid priority record in {folder}")
            if e["event"] == "advice":
                if e["cv"] != "1":
                    raise ValueError(f"Non-CV speed command in {folder}")
                commands += 1
                row["far_advice"] += d > CHECKPOINTS[1][0]
                row["max_advice_m"] = max(row["max_advice_m"], d)
            elif e["event"] == "grant":
                grants += 1
                row["max_grant_m"] = max(row["max_grant_m"], d)
            elif e["event"] == "checkpoint" and 100 < int(e["detector"]) < 6000:
                if not e["arrival_s"]:
                    raise ValueError(f"Missing planned arrival in {folder}")
                row["first_checkpoints"] += 1
                row["non_cv_checkpoints"] += e["cv"] == "0"
                if details:
                    row["far_first_checkpoints"] += d > CHECKPOINTS[1][0]
                if e["junction"] == "67" and int(e["detector"]) - 100 in detectors:
                    row["j67_v75_first"] += 1
                    row["j67_v75_far"] += d > CHECKPOINTS[1][0]
                    row["j67_v75_max_m"] = max(row["j67_v75_max_m"], d)
            elif (details and e["event"] == "checkpoint" and e["junction"] == "67"
                  and int(e["detector"]) > CHECKPOINTS[3][1]):
                # Actual entry into the internal lane, not permission to enter.
                row["j67_entries"] += 1
    if (commands != row["speed_commands"] or grants != row["grants"]
            or row["max_grant_m"] > max_grant):
        raise ValueError(f"Invalid grants or advice in {folder}")
    return row


def compare(baseline, improved, requests):
    for n in ("va", "district"):
        for seed in (1, 2, 3):
            suffix = Path(n) / f"seed-{seed}"
            folders = (baseline / suffix / "arebic", improved / suffix / "improved", requests / suffix)
            for f in ("demand.rou.xml", "network.net.xml", "scenario.sumocfg"):
                if len({(folder / f).read_bytes() for folder in folders}) != 1:
                    raise ValueError(f"Unmatched inputs for {suffix}/{f}")
            detectors = v75_detectors(folders[0] / "network.net.xml")
            rows = [audit(folder, detectors) for folder in folders]
            if [r["policy"] for r in rows] != ["arebic", "improved", "orchestrate"] or any(
                    (r["network"], r["seed"], r["duration"], r["step"], r["scale"], r["penetration"])
                    != (n, seed, 3600, .5, 1., .5) for r in rows):
                raise ValueError(f"Unmatched experiments for {suffix}")
            yield from rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("baseline", "improved", "requests", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    rows = list(compare(args.baseline, args.improved, args.requests))
    with table_path(args.output).open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
