"""Local research exports are optional. Published viewer assets are always required."""

import csv
from pathlib import Path
from unittest import SkipTest


ROOT = Path(__file__).resolve().parents[1]
TABLE_DIRS = (ROOT / "runs" / "public-tables", ROOT / "docs")


def table_path(name):
    for folder in TABLE_DIRS:
        path = folder / name
        if path.is_file():
            return path
    raise SkipTest(f"로컬 실험 자료 {name} 없음")


def table(name):
    with table_path(name).open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))
