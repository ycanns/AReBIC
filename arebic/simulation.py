"""TraCI adapter for single junction and regional experiments. All distances are metres."""

import csv
import json
import math
import shutil
import sys
import xml.etree.ElementTree as ET
from collections import Counter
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

    def validate(self) -> None:
        if self.network not in ("single", "district", "va"):
            raise ValueError("Unknown network")
        if self.network != "single" and self.mode != "fixed":
            raise ValueError("The 36-movement AReBIC controller requires the single network")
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
    def __init__(self, network: Network, events, scheduler: Scheduler = schedule):
        self.network = network
        self.events = events
        self.gate = Admission(scheduler)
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
                              round(plan.speed_cap, 3) if event == "advice" else ""])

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
                                   data[tc.VAR_ALLOWED_SPEED], length, data[tc.VAR_TYPE] == "cv")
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
                                       length, data[tc.VAR_TYPE] == "cv"))

        previous = set(self.gate.active)
        green, plans = self.gate.update(now, approaches, crossing)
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


def _replay_frame(vehicles, granted):
    for vid, data in vehicles.items():
        x, y = data[tc.VAR_POSITION]
        yield (vid, round(x, 2), round(y, 2), round(data[tc.VAR_ANGLE], 1),
               round(data[tc.VAR_SPEED], 2), data[tc.VAR_TYPE] == "cv", vid in granted)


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
    if not (experiment.safety or experiment.ssam) and (directory / "ssm.xml").exists():
        raise ValueError("Existing SSM outputs. Use --safety or a new --output.")
    if experiment.network == "single":
        config = build_scenario(directory, experiment.duration, experiment.seed, experiment.scale,
                                binary("netconvert"), experiment.penetration, experiment.step,
                                experiment.greens)
        network = Network.load(directory / "network.net.xml")
    else:
        from .regional import build_region
        config, network = build_region(directory, experiment, binary("netconvert"))
    command = [binary("sumo-gui" if gui else "sumo"), "-c", str(config),
               "--threads", str(experiment.threads),
               "--thread-rngs", str(max(64, experiment.threads)),
               "--tripinfo-output", str(directory / "tripinfo.xml"),
               "--collision-output", str(directory / "collisions.xml"),
               "--error-log", str(directory / "sumo.log"), "--aggregate-warnings", "5",
               "--no-step-log", "--duration-log.disable"]
    if experiment.safety or experiment.ssam:
        command.extend(ssm_options(directory))
    if experiment.ssam:
        command.extend(ssam_options(directory))
    if gui:
        command.extend(["--start", "--quit-on-end"])
    stats = dict(departed=0, arrived=0, teleports=0, grants=0, speed_commands=0, releases=0)
    sim_fields = [tc.VAR_TIME, tc.VAR_DEPARTED_VEHICLES_IDS, tc.VAR_ARRIVED_VEHICLES_NUMBER,
                  tc.VAR_TELEPORT_STARTING_VEHICLES_NUMBER]
    fields = [tc.VAR_LANE_ID, tc.VAR_LANEPOSITION, tc.VAR_SPEED, tc.VAR_ALLOWED_SPEED,
              tc.VAR_TYPE, tc.VAR_LENGTH, tc.VAR_EDGES]
    if replay:
        fields.extend((tc.VAR_POSITION, tc.VAR_ANGLE))
    with ExitStack() as stack:
        gpu = None
        if experiment.backend == "metal":
            from .metal import MetalScheduler
            gpu = MetalScheduler()
            stack.callback(gpu.close)
        events = csv.writer(stack.enter_context(
            (directory / "events.csv").open("w", newline="", encoding="utf8")))
        events.writerow(EVENT_COLUMNS)
        if replay:
            stream = stack.enter_context((directory / "replay.json").open("w", encoding="utf8"))
            header = dict(asdict(experiment), center=network.center, lanes=network.lanes)
            stream.write(json.dumps(header, separators=(",", ":"))[:-1] + ',"frames":[')
        _, version = traci.start(command, numRetries=5)
        try:
            traci.simulation.subscribe(sim_fields)
            control = None
            if experiment.mode == "arebic":
                control = Controller(network, events, gpu or schedule)
            for step in range(round(experiment.duration / experiment.step)):
                traci.simulationStep()
                sim = traci.simulation.getSubscriptionResults()
                now = sim[tc.VAR_TIME]
                departed = sim[tc.VAR_DEPARTED_VEHICLES_IDS]
                stats["departed"] += len(departed)
                stats["arrived"] += sim[tc.VAR_ARRIVED_VEHICLES_NUMBER]
                stats["teleports"] += sim[tc.VAR_TELEPORT_STARTING_VEHICLES_NUMBER]
                if control or replay:
                    for vid in departed:
                        traci.vehicle.subscribe(vid, fields)
                    vehicles = traci.vehicle.getAllSubscriptionResults()
                    granted = control.tick(now, vehicles) if control else set()
                    if replay:
                        frame = [now, stats["arrived"], list(_replay_frame(vehicles, granted))]
                        if step:
                            stream.write(",")
                        stream.write(json.dumps(frame, separators=(",", ":")))
            if control:
                stats.update(grants=control.counts["grant"], speed_commands=control.counts["advice"],
                             releases=control.counts["released"])
            if gpu:
                stats.update(gpu_device=gpu.device, gpu_dispatches=gpu.dispatches,
                             gpu_requests=gpu.requests)
        finally:
            traci.close()
        result = dict(asdict(experiment), sumo_version=version, **_metrics(directory, stats))
        if experiment.network != "single":
            result["regional"] = json.loads((directory / "network.json").read_text())
        fixed = experiment.mode == "fixed" and experiment.network == "single"
        result["greens"] = list(experiment.greens) if fixed else None
        result["min_greens"] = list(experiment.min_greens) if fixed else None
        if experiment.safety or experiment.ssam:
            with (directory / "sumo.log").open(encoding="utf8", errors="replace") as warnings:
                geometry = any("Cannot compute SSM" in line for line in warnings)
            result.update(safety=True, ssm_geometry_warning=geometry, **summarize_safety(directory))
        if experiment.ssam:
            result.update(summarize_ssam(directory))
        if replay:
            stream.write('],"summary":' + json.dumps(result))
            if experiment.ssam:
                conflicts = replay_conflicts(directory, experiment.step)
                stream.write(',"conflicts":' + json.dumps(conflicts, allow_nan=False))
            stream.write("}\n")
        (directory / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    return result
