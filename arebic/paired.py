"""Audit and publish paired one-hour AReBIC trials on the two VA networks.

Each root holds NETWORK/seed-N/POLICY directories. Only the controller
changes. Opting into --cached-stops requires a matching stops.csv in each
directory, previously computed with python -m arebic.stops.

Use the SSAM minimum-PET point within 100 m of signal 67 with nested 30 m
and 50 m counts to show sensitivity to the radius. Separately count crossing
conflicts within 30 m of the retained 299 anchor for the 299/300 conflict area.
Spatial proximity alone does not establish road connectivity or elevation.
"""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from . import stops
from .assessment import _read_conflicts


NETWORKS = {"va": 17071, "district": 6494}
SEEDS = (1, 2, 3)
POLICIES = ("arebic", "improved")
RADIUS_M = 100
J299_RADIUS_M = 30
INDEX_KEYS = ("indices", "indices30", "crossing299")
TYPES = ("rear end", "crossing", "lane change")
SETTINGS = dict(duration=3600, step=.5, scale=1., penetration=.5, threads=1, mode="arebic",
                backend="cpu", regional_plan="fixed", selected_plan=False, ssam=True,
                ssam_only=True, safety=False, sumo_version="SUMO 1.29.0")
METRICS = ("requested", "not_departed", "departed", "in_network", "arrived",
           "total_delay_s", "system_time_s", "total_duration_s", "total_waiting_s",
           "vehicle_km", "collisions", "teleports", "ssam_conflicts", "grants", "speed_commands")
COOPERATION = ("coordinated_links", "queue_messages", "reservation_windows")
SITE_CONTROLS = ("lane_holds_67", "headway_alerts_67")
METER_CONTROLS = ("v76_hold_steps", "v76_drain_steps")
ACTIVE_CONTROLS = {"off": (), "lanes": ("lane_holds_67",), "warning": SITE_CONTROLS,
                   "queue": SITE_CONTROLS + METER_CONTROLS}
COUNTS = ("entries", "stopped", "rolling", "pending", "pending_stopped", "interrupted")


def _distance(center, x, y):
    point = (float(x), float(y))
    if not all(map(math.isfinite, point)):
        raise ValueError("Invalid event coordinates")
    return math.dist(center, point)


def _ssam(directory, summary, center, center299):
    """Use unrounded minimum-PET coordinates in each SUMO map's own metre frame."""
    log = (directory / "ssam.log").read_text().splitlines()
    report = directory / "ssam.csv"
    confirmation = ("Completed exporting to CSV file: ssam.csv" if report.exists()
                    else "No conflicts to export to a .csv file.")
    if not {"arg 3: ttc=1.5", "arg 4: pet=5.0", "Analysis complete.", confirmation} <= set(log):
        raise ValueError(f"Unexpected SSAM settings or incomplete analysis in {directory}")
    data = (_read_conflicts(report) if report.exists() else
            dict(ssam_conflicts=0, ssam_by_type={}, ssam_min_ttc_s=None, ssam_min_pet_s=None))
    if (any(summary[k] != v for k, v in data.items()) or
            set(data["ssam_by_type"]) - set(TYPES)):
        raise ValueError(f"SSAM conflict listing does not match the summary in {directory}")
    local, pairs, events = Counter(), set(), []
    if report.exists():
        with report.open(encoding="utf-8-sig", newline="") as stream:
            next(line for line in stream if line.startswith("Conflict Listing,"))
            for r in csv.DictReader(stream, skipinitialspace=True):
                # Reproduce replay_conflicts' stable sort including non-local events.
                distance = _distance(center, r["X (min PET)"], r["Y (min PET)"])
                near = distance <= RADIUS_M
                kind = r["ConflictType"]
                rear = near and kind == "rear end"
                time = round(float(r["Time (min TTC)"]) + summary["step"], 6)
                if not 0 <= time <= summary["duration"]:
                    raise ValueError("Invalid SSAM event time")
                core = rear and distance <= 30
                crossing299 = (kind == "crossing" and _distance(
                    center299, r["X (min PET)"], r["Y (min PET)"]) <= J299_RADIUS_M)
                events.append((time, rear, core, crossing299))
                if near:
                    local[kind] += 1
                local["j299_crossing"] += crossing299
                if rear:
                    # One pair may have several interactions within the hour.
                    pairs.add(tuple(sorted((r["FristVID"], r["SecondVID"]))))
                    local["30m"] += core
                    local["50m"] += distance <= 50
                    speed, braking = float(r["MaxS"]), float(r["MaxD"])
                    if not (math.isfinite(speed) and math.isfinite(braking) and speed >= 0):
                        raise ValueError("Invalid SSAM speed or deceleration")
                    # Independent diagnostics, not mutually exclusive classes.
                    local["low_speed"] += speed < 4
                    local["hard_braking"] += braking < -4
                    local["short_ttc"] += float(r["TTC"]) < .5
                    local["30m_hard_braking"] += core and braking < -4
                    local["30m_short_ttc"] += core and float(r["TTC"]) < .5
    events.sort(key=lambda item: item[0])
    indices = {key: [i for i, event in enumerate(events) if event[column]]
               for column, key in enumerate(INDEX_KEYS, 1)}
    counts = dict(j67_ssam_conflicts=sum(local[k] for k in TYPES), j67_rear_end_pairs=len(pairs),
                  j299_crossing=local["j299_crossing"])
    for kind in TYPES:
        key = kind.replace(" ", "_")
        counts[key] = data["ssam_by_type"].get(kind, 0)
        counts["j67_" + key] = local[kind]
    for flag in ("30m", "50m", "low_speed", "hard_braking", "short_ttc",
                 "30m_hard_braking", "30m_short_ttc"):
        counts["j67_rear_end_" + flag] = local[flag]
    return counts, indices


def _observations(directory, summary, signals, cached):
    if cached:
        path = directory / "stops.csv"
        if any(path.stat().st_mtime_ns < (directory / name).stat().st_mtime_ns
               for name in ("summary.json", "network.net.xml", "demand.rou.xml", "fcd.xml.gz")):
            raise ValueError(f"Stale stop audit at {path}")
        with path.open(encoding="utf8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        for r in rows:
            for key in ("seed", *stops.FIELDS):
                r[key] = float(r[key]) if key == "last_entry_s" else int(r[key])
    else:
        rows = stops.report(directory)
    if len(rows) != len(signals) or {r["junction"] for r in rows} != signals:
        raise ValueError(f"Incomplete junction list in {directory}")
    for r in rows:
        if (any(r[k] != summary[k] for k in ("network", "seed", "policy", "demand_sha256"))
                or min(r[k] for k in COUNTS) < 0 or r["entries"] != r["rolling"] + r["stopped"]
                or r["pending_stopped"] > r["pending"]
                or not 0 <= r["last_entry_s"] <= summary["duration"]):
            raise ValueError(f"Invalid stop audit in {directory}")
    return rows


def _rates(row):
    def rate(top, bottom, scale=1):
        return row[top] * scale / row[bottom] if row[bottom] else None

    # The baseline has no window or coordination counters. Represent absent
    # measurements as null in the viewer and blank in the CSV.
    for key in COOPERATION + SITE_CONTROLS + METER_CONTROLS:
        row.setdefault(key, None)
    row["guard67"] = None
    if row.get("policy") == "improved":
        row["guard67"] = ("queue" if row["v76_hold_steps"] is not None else
                          "warning" if row["headway_alerts_67"] is not None else
                          "lanes" if row["lane_holds_67"] is not None else "off")
    row.update(delay_per_request_s=rate("total_delay_s", "requested"),
               mean_duration_s=rate("total_duration_s", "arrived"),
               mean_waiting_s=rate("total_waiting_s", "arrived"),
               ssam_per_1000_vehicle_km=rate("ssam_conflicts", "vehicle_km", 1000),
               rear_end_per_1000_vehicle_km=rate("rear_end", "vehicle_km", 1000),
               crossing_per_1000_vehicle_km=rate("crossing", "vehicle_km", 1000),
               lane_change_per_1000_vehicle_km=rate("lane_change", "vehicle_km", 1000),
               stop_pct=rate("stopped", "entries", 100),
               j67_stop_pct=rate("j67_stopped", "j67_entries", 100),
               j67_rear_end_per_1000_entries=rate("j67_rear_end", "j67_entries", 1000),
               j67_rear_end_30m_per_1000_entries=rate("j67_rear_end_30m", "j67_entries", 1000))
    return row


def _trial(directory, settings, network, cached):
    summary = json.loads((directory / "summary.json").read_text())
    expected = dict(settings, **SETTINGS, requested=NETWORKS[settings["network"]])
    for key, value in expected.items():
        if summary.get(key) != value:
            raise ValueError(f"Unmatched {key} in {directory}")
    if (summary.get("improved", False) != (summary["policy"] == "improved")
            or summary.get("ssm_conflicts") is not None):
        raise ValueError(f"Wrong controller or additional safety instrument in {directory}")
    improved = summary["policy"] == "improved"
    if not improved and (summary.get("guard67") or
                         any(summary.get(k) is not None for k in COOPERATION + SITE_CONTROLS + METER_CONTROLS)):
        raise ValueError(f"Unexpected cooperation in baseline {directory}")
    # These are full-demand, 50% CV runs. Both controllers must have issued
    # real grants and speed advice, and the improved one must have coordinated.
    for key in ("grants", "speed_commands") + (COOPERATION if improved else ()):
        if type(summary.get(key)) is not int or summary[key] <= 0:
            raise ValueError(f"Missing controller activity for {key} in {directory}")
    trajectory = summary["ssam_trajectory"]
    if (summary["not_departed"] + summary["departed"] != summary["requested"]
            or summary["arrived"] + summary["in_network"] != summary["departed"]
            or trajectory["vehicles"] != summary["departed"]
            or trajectory["timesteps"] * summary["step"] != summary["duration"]):
        raise ValueError(f"Incomplete trajectory or inconsistent counts in {directory}")
    signals = {node.get("id") for node in network.findall("tlLogic")}
    j = network.find("junction[@id='67']")
    if j is None or "67" not in signals or len(signals) != summary["controlled_signals"]:
        raise ValueError(f"Inconsistent signal inventory in {directory}")
    grants = summary["grants_by_signal"]
    if set(grants) != signals or sum(grants.values()) != summary["grants"]:
        raise ValueError(f"Inconsistent grants in {directory}")
    center = float(j.get("x")), float(j.get("y"))
    node299 = network.find("junction[@id='299']")
    if node299 is None:
        raise ValueError(f"Missing diagnostic junction 299 in {directory}")
    center299 = float(node299.get("x")), float(node299.get("y"))
    events = ET.parse(directory / "collisions.xml").findall("collision")
    if len(events) != summary["collisions"]:
        raise ValueError(f"Incomplete SUMO collision log in {directory}")
    counts = {k: summary[k] for k in METRICS}
    if improved:
        counts.update({k: summary[k] for k in COOPERATION})
        # Early cooperative and lane-only runs predate the explicit mode.
        legacy = "lanes" if "lane_holds_67" in summary else "off"
        guard = summary.get("guard67") or legacy
        if guard not in ACTIVE_CONTROLS:
            raise ValueError(f"Unexpected 67 control in {directory}")
        for key in SITE_CONTROLS + METER_CONTROLS:
            if key in ACTIVE_CONTROLS[guard]:
                if type(summary.get(key)) is not int or summary[key] < 0:
                    raise ValueError(f"Invalid activity for {key} in {directory}")
                counts[key] = summary[key]
            elif summary.get(key, 0) != 0:
                raise ValueError(f"Unexpected activity for {key} in {directory}")
    # SUMO reports the collider's front point. Keep these actual simulator
    # collisions distinct from the SSAM minimum-PET surrogate observations.
    fronts = [event.get("colliderFront").split(",")[:2] for event in events]
    distances = [_distance(center, *point) for point in fronts]
    counts["j67_collisions"] = sum(d <= RADIUS_M for d in distances)
    counts["j67_collisions_30m"] = sum(d <= 30 for d in distances)
    counts["j299_collisions"] = sum(_distance(center299, *point) <= J299_RADIUS_M for point in fronts)
    types, indices = _ssam(directory, summary, center, center299)
    counts.update(types)
    rows = _observations(directory, summary, signals, cached)
    site = next(r for r in rows if r["junction"] == "67")
    for key in COUNTS:
        counts[key] = sum(r[key] for r in rows)
        counts["j67_" + key] = site[key]
    return counts, indices, rows


def _paired_inputs(before, after):
    fingerprints = {}
    for name, key in (("demand.rou.xml", "demand_sha256"), ("network.net.xml", "network_sha256"),
                      ("scenario.sumocfg", None)):
        raw = (before / name).read_bytes()
        if (after / name).read_bytes() != raw:
            raise ValueError(f"Unmatched {name} for {after}")
        if key:
            fingerprints[key] = sha256(raw).hexdigest()
    return fingerprints


def analyze(before, after, *, cached_stops=False):
    """Keep the seed rows and compute pooled ratios from totals, not per-seed rates."""
    rows, observations = [], []
    indices = {key: {network: {} for network in NETWORKS} for key in INDEX_KEYS}
    for network in NETWORKS:
        totals = {policy: Counter() for policy in POLICIES}
        net, digest, links = None, None, None
        for seed in SEEDS:
            paths = [Path(root) / network / f"seed-{seed}" / policy
                     for root, policy in zip((before, after), POLICIES)]
            hashes = _paired_inputs(*paths)
            if net is None:
                digest = hashes["network_sha256"]
                net = ET.parse(paths[0] / "network.net.xml")
            if digest != hashes["network_sha256"]:
                raise ValueError(f"Network changed across seeds for {network}")
            for path, policy in zip(paths, POLICIES):
                settings = dict(network=network, seed=seed, policy=policy,
                                demand_sha256=hashes["demand_sha256"])
                counts, local, visits = _trial(path, settings, net, cached_stops)
                observations.extend(visits)
                if seed == 1:
                    for key in INDEX_KEYS:
                        indices[key][network][policy] = local[key]
                if policy == "improved":
                    if links is not None and counts["coordinated_links"] != links:
                        raise ValueError(f"Coordinated link count changed across seeds for {network}")
                    if links is not None and any((k in counts) != (k in totals[policy])
                                                 for k in SITE_CONTROLS + METER_CONTROLS):
                        raise ValueError(f"Site control measurements changed across seeds for {network}")
                    links = counts["coordinated_links"]
                totals[policy].update(counts)
                rows.append(_rates(dict(settings, network_sha256=digest, **counts)))
        for policy, counts in totals.items():
            counts = {k: round(v, 6) for k, v in counts.items()}
            if policy == "improved":
                # This is a property of the network, not an activity total.
                counts["coordinated_links"] = links
            rows.append(_rates(dict(network=network, seed="pooled", policy=policy,
                                    demand_sha256=None, network_sha256=digest, **counts)))
    # Standalone CSV rows give the duration per run and number of runs.
    context = {k: SETTINGS[k] for k in ("duration", "step", "scale", "penetration", "sumo_version")}
    for row in rows:
        row.update(replications=len(SEEDS) if row["seed"] == "pooled" else 1,
                   radius_m=RADIUS_M, j299_radius_m=J299_RADIUS_M, **context)
    return dict(junction="67", radius_m=RADIUS_M, j299_radius_m=J299_RADIUS_M, settings=SETTINGS, rows=rows,
                **indices), observations


def publish(report, observations, output, *, write_json=False):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    data = json.dumps(report, separators=(",", ":"), allow_nan=False)
    with TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        stops.save(report["rows"], stage / "paired.csv")
        stops.save(observations, stage / "paired-stops.csv")
        (stage / "paired.js").write_text("window.AREBIC_PAIRED=" + data + ";\n", encoding="utf8")
        if write_json:
            (stage / "paired.json").write_text(data + "\n", encoding="utf8")
        for path in stage.iterdir():
            path.replace(output / path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, type=Path)
    parser.add_argument("--after", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cached-stops", action="store_true")
    parser.add_argument("--json", action="store_true", help="also write standalone paired.json")
    args = parser.parse_args()
    report, visits = analyze(args.before, args.after, cached_stops=args.cached_stops)
    publish(report, visits, args.output, write_json=args.json)
    for row in report["rows"]:
        if row["seed"] == "pooled":
            print(row["network"], row["policy"], {k: row[k] for k in (
                "arrived", "delay_per_request_s", "j67_stop_pct", "j67_rear_end",
                "j67_rear_end_per_1000_entries", "rear_end_per_1000_vehicle_km",
                "ssam_per_1000_vehicle_km", "collisions", "teleports")})


if __name__ == "__main__":
    main()
