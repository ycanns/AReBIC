"""TraCI adapter for the single-junction experiment. All distances are metres."""

import csv
import json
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

from .controller import Admission, Approach, CHECKPOINTS
from .network import Network
from .scenario import build_scenario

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


class Controller:
    def __init__(self, network: Network, events):
        self.network = network
        self.events = events
        self.gate = Admission()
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
    for field, output in (("duration", "duration_s"), ("waitingTime", "waiting_s"),
                          ("timeLoss", "time_loss_s"), ("routeLength", "distance_m"),
                          ("departDelay", "depart_delay_s")):
        values = [float(trip.attrib[field]) for trip in trips]
        stats["mean_" + output] = round(mean(values), 3) if values else None
        stats["total_" + output] = round(sum(values), 3)
    return stats


def run(experiment: Experiment, directory: Path, *, gui=False, replay=False) -> dict:
    """Build, run and collect one fixed-horizon replication."""
    if experiment.mode not in ("arebic", "fixed") or experiment.step not in (0.1, 0.2, 0.5, 1.0):
        raise ValueError("Invalid mode or time step")
    if not isinstance(experiment.duration, int) or experiment.duration < 1:
        raise ValueError("Duration must be a positive integer number of seconds")
    if not 0 <= experiment.seed <= 2147483647:
        raise ValueError("Seed must be in [0, 2147483647]")
    directory = Path(directory).resolve()
    if not replay and (directory / "replay.json").exists():
        raise ValueError("Existing replay.json would become stale. Use --replay or a new --output.")
    config = build_scenario(directory, experiment.duration, experiment.seed, experiment.scale,
                            binary("netconvert"), experiment.penetration, experiment.step)
    network = Network.load(directory / "network.net.xml")
    command = [binary("sumo-gui" if gui else "sumo"), "-c", str(config),
               "--tripinfo-output", str(directory / "tripinfo.xml"),
               "--collision-output", str(directory / "collisions.xml"),
               "--no-step-log", "--duration-log.disable"]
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
            control = Controller(network, events) if experiment.mode == "arebic" else None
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
        finally:
            traci.close()
        result = dict(asdict(experiment), sumo_version=version, **_metrics(directory, stats))
        if replay:
            stream.write('],"summary":' + json.dumps(result) + "}\n")
        (directory / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    return result
