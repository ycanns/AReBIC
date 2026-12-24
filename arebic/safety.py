"""Screen simulated encounters with SUMO's surrogate safety measures (SSM).

SUMO logs a conflict when *any* threshold triggers. The 1.5 s TTC and
5 s PET limits follow FHWA SSAM defaults. SUMO also screens for DRAC
above 3 m/s². Its event definitions differ from FHWA SSAM. A threshold
crossing alone does not indicate a collision. PET is only defined for
crossing/merging encounters. Extrema refer to logged encounters only,
at the precision SUMO writes to XML.

https://sumo.dlr.de/docs/Simulation/Output/SSM_Device.html
https://www.fhwa.dot.gov/publications/research/safety/10038/003.cfm
"""

import csv
from dataclasses import astuple, dataclass, fields
from math import isfinite
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET


def ssm_options(directory: Path) -> list[str]:
    """Observe every vehicle, including unequipped cars, without random sampling."""
    return [
        "--device.ssm.probability", "1",
        "--device.ssm.deterministic", "true",
        "--device.ssm.measures", "TTC PET DRAC",
        "--device.ssm.thresholds", "1.5 5.0 3.0",
        "--device.ssm.range", "50",
        "--device.ssm.extratime", "5",
        "--device.ssm.write-na", "false",
        "--device.ssm.exclude-conflict-types", "none",
        "--device.ssm.file", str(directory.resolve() / "ssm.xml"),
    ]


def _value(node: ET.Element, tag: str) -> Optional[float]:
    element = node.find(tag)
    if element is None or element.get("value", "NA") in ("", "NA"):
        return None
    value = float(element.attrib["value"])
    return value if isfinite(value) and value >= 0 else None


def _extreme(operation, values):
    return operation((v for v in values if v is not None), default=None)


@dataclass
class _Encounter:
    vehicle_a: str
    vehicle_b: str
    begin_s: float
    end_s: float
    min_ttc_s: Optional[float]
    min_pet_s: Optional[float]
    max_drac_m_s2: Optional[float]
    reports: int = 1

    def merge(self, other: "_Encounter") -> None:
        self.end_s = max(self.end_s, other.end_s)
        self.min_ttc_s = _extreme(min, (self.min_ttc_s, other.min_ttc_s))
        self.min_pet_s = _extreme(min, (self.min_pet_s, other.min_pet_s))
        self.max_drac_m_s2 = _extreme(max, (self.max_drac_m_s2, other.max_drac_m_s2))
        self.reports += 1


def _encounters(path: Path) -> list[_Encounter]:
    # Opposite observers can report different end times for the same event.
    # Union overlapping time intervals per unordered vehicle pair. Keep later,
    # disjoint encounters between the same vehicles as separate events.
    root = ET.parse(path).getroot()
    if root.tag != "SSMLog":
        raise ValueError(f"Expected SUMO SSMLog in {path}")
    reports = []
    for item in root.iter("conflict"):
        values = (_value(item, "minTTC"), _value(item, "PET"), _value(item, "maxDRAC"))
        if all(v is None for v in values):
            continue
        a, b = sorted((item.attrib["ego"], item.attrib["foe"]))
        begin, end = float(item.attrib["begin"]), float(item.attrib["end"])
        if not (isfinite(begin) and isfinite(end) and begin <= end):
            raise ValueError(f"Invalid SSM encounter interval for {a}, {b}")
        reports.append(_Encounter(a, b, begin, end, *values))

    events = []
    latest = {}
    for report in sorted(reports, key=lambda r: (r.begin_s, r.vehicle_a, r.vehicle_b)):
        pair = report.vehicle_a, report.vehicle_b
        previous = latest.get(pair)
        if previous is not None and report.begin_s <= previous.end_s:
            previous.merge(report)
        else:
            latest[pair] = report
            events.append(report)
    return events


def summarize_safety(directory: Path) -> dict:
    """Write ssm.csv and return JSON-safe metrics after SUMO has closed."""
    path = directory / "ssm.xml"
    routes = directory / "demand.rou.xml"
    # SUMO 1.29 creates no log when there are no vehicles to equip. Avoid
    # reusing a previous run's XML in that case. Other missing files are errors.
    if routes.exists() and ET.parse(routes).find("vehicle") is None:
        path.write_text("<SSMLog/>\n", encoding="utf8")
    events = _encounters(path)
    with (directory / "ssm.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow([field.name for field in fields(_Encounter)])
        writer.writerows(astuple(event) for event in events)
    return {
        "ssm_reports": sum(event.reports for event in events),
        "ssm_conflicts": len(events),
        "ssm_min_ttc_s": _extreme(min, (event.min_ttc_s for event in events)),
        "ssm_min_pet_s": _extreme(min, (event.min_pet_s for event in events)),
        "ssm_max_drac_m_s2": _extreme(max, (event.max_drac_m_s2 for event in events)),
    }
