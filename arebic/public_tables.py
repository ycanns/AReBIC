"""Keep standalone research tables outside the repository's Pages directory."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]


def table_directory(output):
    """Only redirect this checkout's docs, not another folder named docs."""
    output = Path(output)
    if output.resolve() == ROOT / "docs":
        output = ROOT / "runs" / "public-tables"
        output.mkdir(parents=True, exist_ok=True)
    return output


def table_path(path):
    return table_directory(path.parent) / path.name


def publish_files(stage, output, *viewer_scripts):
    """Move the standalone tables first and replace viewer manifests last.

    Hourly studies manage the tracks subdirectory separately.
    """
    tables = table_directory(output)
    for item in stage.iterdir():
        if item.is_file() and item.name not in viewer_scripts:
            item.replace(tables / item.name)
    for name in viewer_scripts:
        (stage / name).replace(output / name)


@contextmanager
def staged_export(output, *viewer_scripts):
    """Stage locally and publish only the script actually used by the viewer."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=table_directory(output)) as folder:
        stage = Path(folder)
        yield stage
        publish_files(stage, output, *viewer_scripts)
