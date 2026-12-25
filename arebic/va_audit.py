"""Compare archived and corrected VA runs without mixing their safety data."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

if __package__:
    from .public_tables import table_path
else:
    from public_tables import table_path


def grants(directory):
    """Summarize first permits after the 100 ft checkpoint, independently of FCD stops."""
    times, waits, last = {}, [], {}
    with (directory / "events.csv").open(newline="") as events:
        for row in csv.reader(events):
            node = row[-1]
            if node not in ("67", "228", "229"):
                continue
            t, vid, event, detector = row[:4]
            if event == "grant":
                last[node] = float(t)
                if node == "67" and vid in times:
                    waits.append(float(t) - times.pop(vid))
            elif node == "67" and event == "checkpoint" and 7000 < int(detector) < 8000:
                times[vid] = float(t)
    return dict(last_grant_228_s=last.get("228"), last_grant_229_s=last.get("229"),
                matched_67=len(waits), immediate_67=waits.count(0.),
                median_wait_67_s=median(waits) if waits else None)


def audit(before, after, geometry=None):
    output = []
    for i in (1, 2, 3):
        seed = f"seed-{i}"
        demand = (before / seed / "arebic" / "demand.rou.xml").read_bytes()
        for stage, directory in [("before", before / seed), ("after", after / seed),
                                 ("geometry_only", geometry if i == 1 else None)]:
            if directory is None:
                continue
            for policy in (("arebic",) if stage == "geometry_only" else ("fixed", "optimized", "arebic")):
                path = directory if stage == "geometry_only" else directory / policy
                s = json.loads((path / "summary.json").read_text())
                if ((path / "demand.rou.xml").read_bytes() != demand or
                        s["demand_sha256"] != sha256(demand).hexdigest() or
                        (s["network"], s["seed"], s["policy"], s["duration"], s["step"],
                         s["penetration"], s["scale"]) != ("va", i, policy, 3600, .5, .5, 1)):
                    raise ValueError(f"Unmatched experiment at {path}")
                if stage == "geometry_only":
                    reference = after / seed / "arebic" / "network.net.xml"
                    if (path / "network.net.xml").read_bytes() != reference.read_bytes():
                        raise ValueError("Geometry-only run uses a different network")
                row = dict(stage=stage, seed=i, policy=policy)
                for field in ("regional_plan", "requested", "arrived", "total_delay_s", "vehicle_km",
                              "collisions", "teleports", "ssam_conflicts"):
                    row[field] = s.get(field)
                by_type = s.get("ssam_by_type", {})
                if stage != "geometry_only" and sum(by_type.values()) != s["ssam_conflicts"]:
                    raise ValueError("Incomplete SSAM classification")
                for category in ("rear end", "crossing", "lane change"):
                    row[category.replace(" ", "_")] = by_type.get(category, 0) if by_type else None
                if policy == "arebic":
                    row.update(grants(path))
                row["demand_sha256"] = s["demand_sha256"]
                output.append(row)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--geometry-only", type=Path)
    parser.add_argument("--output", type=Path, default=Path("docs/va-audit.csv"))
    args = parser.parse_args()
    rows = audit(args.before, args.after, args.geometry_only)
    fields = list(next(r for r in rows if r["policy"] == "arebic"))
    with table_path(args.output).open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
