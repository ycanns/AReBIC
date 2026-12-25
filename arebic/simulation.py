"""TraCI adapter for single junction and regional experiments. All distances are metres."""

import csv
from hashlib import sha256
import json
import math
import shutil
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean

import traci
import traci.constants as tc

from .controller import Admission, Approach, CHECKPOINTS, Scheduler, schedule
from .network import Network
from .scenario import DEFAULT_GREENS, build_scenario
from .safety import ssm_options, summarize_safety

EVENT_COLUMNS = ["time_s", "vehicle", "event", "detector", "turn", "cv",
                 "distance_m", "speed_m_s", "arrival_s", "delay_s", "cap_m_s"]


def binary(name: str) -> str:
    """Prefer the wheel installed alongside this Python interpreter."""
    local = Path(sys.executable).parent / name
    return shutil.which(str(local)) or shutil.which(name) or name


@dataclass(frozen=True)
class Experiment:
    duration: int = 120
    seed: int = 1
    scale: float = 1.0
    penetration: float = 1.0
    mode: str = "arebic"
    step: float = 0.5
    threads: int = 1
    backend: str = "cpu"
    network: str = "single"
    greens: tuple[int, int, int, int] = DEFAULT_GREENS
    min_greens: tuple[int, int, int, int] = (5, 5, 5, 5)
    safety: bool = False
    ssam: bool = False
    regional_plan: str = "fixed"
    selected_plan: bool = False
    ssam_only: bool = False
    improved: bool = False
    guard67: str = ""  # improved default = queue, otherwise disabled
    orchestrate: bool = False
    hybrid: bool = False

    @property
    def upstream_requests(self):
        return self.orchestrate or self.hybrid

    @property
    def policy(self):
        if self.hybrid:
            return "hybrid"
        if self.orchestrate:
            return "orchestrate"
        if self.improved:
            return "improved"
        return "optimized" if self.selected_plan or self.regional_plan != "fixed" else self.mode

    def validate(self) -> None:
        if self.hybrid and (self.orchestrate or self.improved or self.mode != "arebic"
                            or self.network == "single" or self.backend != "cpu"):
            raise ValueError("--hybrid requires regional CPU AReBIC as a standalone policy")
        if self.orchestrate and (self.improved or self.mode != "arebic" or self.backend != "cpu"):
            raise ValueError("--orchestrate is a separate CPU AReBIC policy, not a platoon experiment")
        if self.guard67 and (not self.improved or self.guard67 not in ("off", "lanes", "warning", "queue")):
            raise ValueError("67 safety options require improved regional AReBIC")
        if self.improved and (self.mode != "arebic" or self.network == "single" or self.backend != "cpu"):
            raise ValueError("Improved AReBIC requires regional arebic mode and the CPU scheduler")
        if self.ssam_only and (not self.ssam or self.safety or self.network == "single"):
            raise ValueError("SSAM-only requires a regional SSAM run without SUMO SSM")
        if self.network not in ("single", "district", "va"):
            raise ValueError("Unknown network")
        if self.selected_plan or self.regional_plan != "fixed":
            from .va_plans import PLANS, EXTRA_PLANS
            if self.network == "single" or self.mode != "fixed" or self.regional_plan not in PLANS + EXTRA_PLANS:
                raise ValueError("Regional timing plans require fixed operation on va or district")
        if (len(self.greens) != 4 or len(self.min_greens) != 4
                or any(type(t) is not int for t in (*self.greens, *self.min_greens))
                or any(g < m or m < 5 for g, m in zip(self.greens, self.min_greens))):
            raise ValueError("Supply four green times meeting their minima of at least 5 s")
        if (self.mode != "fixed" or self.network != "single") and self.greens != DEFAULT_GREENS:
            raise ValueError("Custom greens require fixed mode on the single network")
        if self.mode not in ("arebic", "fixed") or self.step not in (0.1, 0.2, 0.5, 1.0):
            raise ValueError("Invalid mode or time step")
        if type(self.duration) is not int or self.duration < 1:
            raise ValueError("Duration must be a positive integer number of seconds")
        if type(self.seed) is not int or not 0 <= self.seed <= 2147483647:
            raise ValueError("Seed must be an integer in [0, 2147483647]")
        if not math.isfinite(self.scale) or self.scale < 0 or not 0 <= self.penetration <= 1:
            raise ValueError("Use a finite nonnegative scale and penetration in [0, 1]")
        if type(self.threads) is not int or self.threads < 1:
            raise ValueError("threads must be a positive integer")
        if self.backend not in ("cpu", "metal"):
            raise ValueError("Unknown scheduler backend")
        if self.mode == "fixed" and self.backend != "cpu":
            raise ValueError("Fixed signals have no AReBIC scheduling work. Use --backend cpu.")


class Controller:
    def __init__(self, network: Network, events, scheduler: Scheduler = schedule, *, request_step=None):
        self.network = network
        self.events = events
        self.gate = Admission(scheduler)
        self.trace = None
        if request_step is not None:
            from .orchestration import RequestGate
            self.gate = RequestGate(request_step)
            self.trace = {}
        self.first = {}
        self.stages = {}
        self.caps = {}
        self.counts = Counter()
        self.signal = "r" * len(network.movements)
        traci.trafficlight.setRedYellowGreenState("J", self.signal)

    def record(self, now, car, event, plan=None, detector=""):
        self.counts[event] += 1
        self.events.writerow([now, car.vehicle, event, detector, car.movement.turn,
                              int(car.connected), round(car.distance, 3), round(car.speed, 3),
                              round(plan.arrival, 3) if plan else "",
                              round(plan.delay, 3) if plan else "",
                              round(plan.speed_cap, 3) if event == "advice" else ""] +
                             ([round(car.acceleration, 4), car.first_seen] if self.trace is not None else []))

    def tick(self, now, vehicles):
        approaches = []
        crossing = set()
        for vid, data in vehicles.items():
            lane = data[tc.VAR_LANE_ID]
            pos = data[tc.VAR_LANEPOSITION]
            length = data[tc.VAR_LENGTH]
            if lane.startswith(":") or ("_out_" in lane and pos < length):
                crossing.add(vid)
                move = self.gate.active.get(vid)
                if move is None:
                    raise RuntimeError(f"Unreserved junction entry by {vid} at {now}s")
                if vid in self.first:
                    car = Approach(vid, move, self.first.pop(vid), 0, data[tc.VAR_SPEED],
                                   data[tc.VAR_ALLOWED_SPEED], length, data[tc.VAR_TYPE] == "cv",
                                   data.get(tc.VAR_ACCELERATION, 0.))
                    self.record(now, car, "checkpoint", detector=8000 + move.detector)
                    self.stages.pop(vid)
                continue
            if "_in_" not in lane:
                continue
            distance = self.network.lengths[lane] - pos
            if distance > CHECKPOINTS[0][0]:
                continue
            move = self.network.movements[lane, data[tc.VAR_EDGES][-1]]
            approaches.append(Approach(vid, move, self.first.setdefault(vid, now),
                                       distance, data[tc.VAR_SPEED], data[tc.VAR_ALLOWED_SPEED],
                                       length, data[tc.VAR_TYPE] == "cv", data.get(tc.VAR_ACCELERATION, 0.)))

        previous = set(self.gate.active)
        green, plans = self.gate.update(now, approaches, crossing)
        if self.trace is not None:
            from .orchestration import trace_plans
            self.trace.clear()
            trace_plans(self.trace, "J", approaches, plans)
        state = ["r"] * len(self.signal)
        caps = {}
        for car in approaches:
            vid, move = car.vehicle, car.movement
            plan = plans[vid]
            stage = self.stages.get(vid, 0)
            while stage < 3 and car.distance <= CHECKPOINTS[stage][0]:
                self.record(now, car, "checkpoint", plan, CHECKPOINTS[stage][1] + move.detector)
                stage += 1
            self.stages[vid] = stage
            if vid in green:
                state[move.index] = "G"
                if vid not in previous:
                    self.record(now, car, "grant", plan)
            elif plan.speed_cap is not None:
                # SpeedMode remains at its SUMO default. Never override a
                # red light, safe following speed, or acceleration limits.
                cap = round(plan.speed_cap, 3)
                previous_cap = self.caps.get(vid)
                if previous_cap is None or abs(previous_cap - cap) >= 0.25:
                    caps[vid] = cap
                    traci.vehicle.setSpeed(vid, cap)
                    self.record(now, car, "advice", plan)
                else:
                    caps[vid] = previous_cap
        for vid in self.caps.keys() - caps.keys():
            if vid in vehicles:
                traci.vehicle.setSpeed(vid, -1)
                self.counts["released"] += 1
        self.caps = caps
        signal = "".join(state)
        if self.signal != signal:
            traci.trafficlight.setRedYellowGreenState("J", signal)
            self.signal = signal
        return set(self.gate.active)


def _replay_frame(vehicles, granted, trace=None):
    for vid, data in vehicles.items():
        x, y = data[tc.VAR_POSITION]
        row = (vid, round(x, 2), round(y, 2), round(data[tc.VAR_ANGLE], 1),
               round(data[tc.VAR_SPEED], 2), data[tc.VAR_TYPE] == "cv", vid in granted,
               data[tc.VAR_SIGNALS] & 7, data[tc.VAR_LANE_ID], round(data[tc.VAR_ACCELERATION], 3))
        yield row + (trace[vid],) if trace and vid in trace else row


def _replay_events(log, by_vehicle, experiment):
    """Merge real grants and legacy detections with observations and lane entries.

    Event tuples are (zero-based frame, signal ID, kind). The grant bit in a
    frame includes rear clearance and may span two junctions, so use the
    controller's grant rows, including any re-grants, instead of rising edges.
    """
    log.seek(0)
    for row in csv.DictReader(log):
        if row["event"] == "grant":
            kind = 1
        elif (not experiment.upstream_requests and row["event"] == "checkpoint" and
              CHECKPOINTS[0][1] < int(row["detector"]) < CHECKPOINTS[1][1]):
            kind = 0
        else:
            continue
        frame = round(float(row["time_s"]) / experiment.step) - 1
        by_vehicle[row["vehicle"]].append((frame, row.get("junction", "J"), kind))
    for events in by_vehicle.values():
        events.sort(key=lambda e: (e[0], e[2], e[1]))
    return by_vehicle


def _metrics(directory, stats):
    trips = ET.parse(directory / "tripinfo.xml").findall("tripinfo")
    if len(trips) != stats["arrived"]:
        raise RuntimeError("TraCI arrival count and completed tripinfo records disagree")
    stats["collisions"] = len(ET.parse(directory / "collisions.xml").findall("collision"))
    stats["requested"] = len(ET.parse(directory / "demand.rou.xml").findall("vehicle"))
    stats["not_departed"] = stats["requested"] - stats["departed"]
    stats["in_network"] = stats["departed"] - stats["arrived"]
    if min(stats["not_departed"], stats["in_network"]) < 0:
        raise RuntimeError("Demand, departure and arrival counts disagree")
    for field, output in (("duration", "duration_s"), ("waitingTime", "waiting_s"),
                          ("timeLoss", "time_loss_s"), ("routeLength", "distance_m"),
                          ("departDelay", "depart_delay_s")):
        values = [float(trip.attrib[field]) for trip in trips]
        stats["mean_" + output] = round(mean(values), 3) if values else None
        stats["total_" + output] = round(sum(values), 3)
    return stats


def _regional_metrics(directory, duration):
    """Keep completed-trip statistics separate from all-request horizon totals."""
    vehicles = ET.parse(directory / "demand.rou.xml").findall("vehicle")
    start = {v.attrib["id"]: float(v.attrib["depart"]) for v in vehicles}
    tree = ET.parse(directory / "all_tripinfo.xml")
    trips = tree.findall("tripinfo")
    seen = set()
    delay, exposure, system = [], [], []
    for trip in trips:
        values = trip.attrib
        vid = values["id"]
        if vid in seen or vid not in start:
            raise RuntimeError(f"Unexpected regional trip {vid}")
        seen.add(vid)
        depart, arrival = float(values["depart"]), float(values["arrival"])
        if depart < 0:
            raise RuntimeError(f"Unexpected uninserted tripinfo record for {vid}")
        # SUMO rounds requested times before insertion. Include any residual
        # wait between the original millisecond request and actual insertion.
        delay.append(float(values["timeLoss"]) + max(0., depart - start[vid]))
        exposure.append(float(values["routeLength"]))
        system.append((duration if arrival < 0 else arrival) - start[vid])
        if arrival < 0:
            tree.getroot().remove(trip)
    pending = math.fsum(duration - start[vid] for vid in start.keys() - seen)
    tree.write(directory / "tripinfo.xml", encoding="utf-8", xml_declaration=True)
    return dict(total_delay_s=round(math.fsum(delay) + pending, 3),
                system_time_s=round(math.fsum(system) + pending, 3),
                vehicle_km=round(math.fsum(exposure) / 1000, 6),
                observed_trips=len(seen))


def run(experiment: Experiment, directory: Path, *, gui=False, replay=False) -> dict:
    """Build, run and collect one fixed-horizon replication."""
    experiment.validate()
    directory = Path(directory).resolve()
    if not replay and (directory / "replay.json").exists():
        raise ValueError("Existing replay.json would become stale. Use --replay or a new --output.")
    if experiment.ssam:
        from .assessment import check_ssam, replay_conflicts, ssam_options, summarize_ssam
        check_ssam()
    if not experiment.ssam and (directory / "vehicles.trj").exists():
        raise ValueError("Existing SSAM outputs. Use --ssam or a new --output.")
    use_ssm = (experiment.safety or experiment.ssam) and not experiment.ssam_only
    if not use_ssm and (directory / "ssm.xml").exists():
        raise ValueError("Existing SSM outputs. Use --safety or a new --output.")
    if experiment.network == "single":
        config = build_scenario(directory, experiment.duration, experiment.seed, experiment.scale,
                                binary("netconvert"), experiment.penetration, experiment.step,
                                experiment.greens)
        network = Network.load(directory / "network.net.xml")
    else:
        from .regional import build_region
        config, network = build_region(directory, experiment, binary("netconvert"))
    regional = experiment.network != "single"
    compact_fcd = regional and experiment.duration >= 3600
    trip_output = "all_tripinfo.xml" if regional else "tripinfo.xml"
    command = [binary("sumo-gui" if gui else "sumo"), "-c", str(config),
               "--threads", str(experiment.threads),
               "--thread-rngs", str(max(64, experiment.threads)),
               "--tripinfo-output", str(directory / trip_output),
               "--collision-output", str(directory / "collisions.xml"),
               "--error-log", str(directory / "sumo.log"), "--aggregate-warnings", "5",
               "--no-step-log", "--duration-log.disable"]
    if regional:
        command.extend(["--tripinfo-output.write-unfinished", "true"])
    if use_ssm:
        command.extend(ssm_options(directory))
    if experiment.ssam:
        command.extend(ssam_options(directory, compressed=compact_fcd))
    if gui:
        command.extend(["--start", "--quit-on-end"])
    stats = dict(departed=0, arrived=0, teleports=0, grants=0, speed_commands=0, releases=0)
    sim_fields = [tc.VAR_TIME, tc.VAR_DEPARTED_VEHICLES_IDS, tc.VAR_ARRIVED_VEHICLES_NUMBER,
                  tc.VAR_TELEPORT_STARTING_VEHICLES_NUMBER]
    fields = [tc.VAR_LANE_ID, tc.VAR_LANEPOSITION, tc.VAR_SPEED, tc.VAR_ALLOWED_SPEED,
              tc.VAR_TYPE, tc.VAR_LENGTH, tc.VAR_EDGES]
    if regional and experiment.mode == "arebic":
        fields.append(tc.VAR_ROUTE_INDEX)
    static_routes = {}
    if regional and experiment.mode == "arebic":
        # VA routes do not change. Reuse the generated demand rather than
        # copying entire routes across the TraCI boundary every half second.
        demand = ET.parse(directory / "demand.rou.xml")
        routes = {r.get("id"): tuple(r.get("edges").split()) for r in demand.iter("route")}
        static_routes = {v.get("id"): routes[v.get("route")] for v in demand.iter("vehicle")}
        fields.remove(tc.VAR_EDGES)
    if replay or experiment.upstream_requests:
        fields.append(tc.VAR_ACCELERATION)
    if replay:
        fields.extend((tc.VAR_POSITION, tc.VAR_ANGLE, tc.VAR_SIGNALS))
    with ExitStack() as stack:
        gpu = None
        if experiment.backend == "metal":
            from .metal import MetalScheduler
            gpu = MetalScheduler()
            stack.callback(gpu.close)
        event_log = stack.enter_context(
            (directory / "events.csv").open("w+" if replay else "w", newline="", encoding="utf8"))
        events = csv.writer(event_log)
        events.writerow(EVENT_COLUMNS + (["junction"] if regional else []) +
                        (["acceleration_m_s2", "first_seen_s"] if experiment.upstream_requests else []) +
                        (["plan_rank", "priority_basis", "queue_shift_s"] if experiment.hybrid else []))
        # In an hour-long run the compressed FCD is also the trajectory
        # source for the web player. SUMO does not store reservation status.
        grants = None
        if compact_fcd and experiment.ssam and experiment.mode == "arebic":
            grants = stack.enter_context((directory / "grants.csv").open("w", encoding="utf8"))
        if replay:
            stream = stack.enter_context((directory / "replay.json").open("w", encoding="utf8"))
        _, version = traci.start(command, numRetries=5)
        try:
            traci.simulation.subscribe(sim_fields)
            control = None
            request_step = experiment.step if experiment.upstream_requests else None
            if experiment.mode == "arebic":
                if experiment.improved or experiment.hybrid:
                    from .cooperative import CooperativeController
                    control = CooperativeController(directory / "network.net.xml", events, experiment.step,
                                                    experiment.guard67 or "queue", hybrid=experiment.hybrid)
                elif regional:
                    from .va_control import RegionalController
                    control = RegionalController(directory / "network.net.xml", events, gpu or schedule,
                                                 request_step=request_step)
                else:
                    control = Controller(network, events, gpu or schedule, request_step=request_step)
            if replay:
                from .coverage import coverage
                from .endpoints import endpoints
                from .indicators import turn_masks
                from .traffic import Traffic
                path = directory / "network.net.xml"
                traffic = Traffic(path)
                signals = {signal.attrib["id"] for signal in ET.parse(path).findall("tlLogic")}
                by_vehicle = defaultdict(list)
                departures = {}
                header = dict(asdict(experiment), center=network.center, lanes=network.lanes,
                              turns=turn_masks(path))
                if control:
                    extra = control.upstream.links if regional and experiment.upstream_requests else None
                    header["coverage"] = coverage(path, extensions=extra)
                if regional:
                    header.update(policy=experiment.policy, greens=None, min_greens=None)
                stream.write(json.dumps(header, separators=(",", ":"))[:-1] + ',"frames":[')
            frame_count = round(experiment.duration / experiment.step)
            for step in range(frame_count):
                traci.simulationStep()
                sim = traci.simulation.getSubscriptionResults()
                now = sim[tc.VAR_TIME]
                departed = sim[tc.VAR_DEPARTED_VEHICLES_IDS]
                stats["departed"] += len(departed)
                stats["arrived"] += sim[tc.VAR_ARRIVED_VEHICLES_NUMBER]
                stats["teleports"] += sim[tc.VAR_TELEPORT_STARTING_VEHICLES_NUMBER]
                if control or replay:
                    for vid in departed:
                        if replay:
                            # Departures include unfinished vehicles missing from tripinfo.
                            departures[vid] = step
                        traci.vehicle.subscribe(vid, fields)
                    vehicles = traci.vehicle.getAllSubscriptionResults()
                    if static_routes:
                        for vid, data in vehicles.items():
                            data[tc.VAR_EDGES] = static_routes[vid]
                    granted = control.tick(now, vehicles) if control else set()
                    if grants is not None:
                        grants.write(",".join(sorted(granted)) + "\n")
                    if replay:
                        frame = [now, stats["arrived"], list(_replay_frame(
                            vehicles, granted, control.trace if experiment.upstream_requests else None))]
                        for row in frame[2]:
                            vid = row[0]
                            # First contact includes held requests without a plan.
                            if len(row) > 10 and row[10][2] == now:
                                by_vehicle[vid].append((step, row[10][0], 0))
                            node = traffic.observe(vid, row[8], step)
                            if node in signals:
                                by_vehicle[vid].append((step, node, 2))
                        if step:
                            stream.write(",")
                        stream.write(json.dumps(frame, separators=(",", ":")))
            if control:
                if regional:
                    stats.update(control.summary())
                stats.update(grants=control.counts["grant"], speed_commands=control.counts["advice"],
                             releases=control.counts["released"])
            if gpu:
                stats.update(gpu_device=gpu.device, gpu_dispatches=gpu.dispatches,
                             gpu_requests=gpu.requests)
        finally:
            traci.close()
        if regional:
            stats.update(_regional_metrics(directory, experiment.duration))
            if stats["observed_trips"] != stats["departed"]:
                raise RuntimeError("Incomplete vehicle exposure totals")
            stats["policy"] = experiment.policy
            stats["demand_sha256"] = sha256((directory / "demand.rou.xml").read_bytes()).hexdigest()
        result = dict(asdict(experiment), sumo_version=version, **_metrics(directory, stats))
        if experiment.network != "single":
            result["delay_per_request_s"] = (round(result["total_delay_s"] / result["requested"], 3)
                                             if result["requested"] else None)
            result["regional"] = json.loads((directory / "network.json").read_text())
        fixed = experiment.mode == "fixed" and experiment.network == "single"
        result["greens"] = list(experiment.greens) if fixed else None
        result["min_greens"] = list(experiment.min_greens) if fixed else None
        if use_ssm:
            with (directory / "sumo.log").open(encoding="utf8", errors="replace") as warnings:
                geometry = any("Cannot compute SSM" in line for line in warnings)
            result.update(safety=True, ssm_geometry_warning=geometry, **summarize_safety(directory))
        if experiment.ssam:
            result.update(summarize_ssam(directory, retain_trajectory=not compact_fcd))
        if regional:
            for key in ("ssm", "ssam"):
                if key + "_conflicts" in result:
                    rate = result[key + "_conflicts"] * 1000
                    result[key + "_per_1000_vehicle_km"] = (
                        round(rate / result["vehicle_km"], 3) if result["vehicle_km"] else None)
        if replay:
            stream.write('],"summary":' + json.dumps(result))
            od = endpoints(directory, experiment.step, frame_count, departures)
            stream.write(',"od":' + json.dumps(od, separators=(",", ":"), allow_nan=False))
            stream.write(',"traffic":' + json.dumps(traffic.result(), separators=(",", ":")))
            markers = _replay_events(event_log, by_vehicle, experiment)
            stream.write(',"vehicle_events":' + json.dumps(markers, separators=(",", ":")))
            if experiment.ssam:
                conflicts = replay_conflicts(directory, experiment.step)
                stream.write(',"conflicts":' + json.dumps(conflicts, allow_nan=False))
            stream.write("}\n")
        (directory / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    return result
