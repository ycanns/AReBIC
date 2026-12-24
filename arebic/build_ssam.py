"""Build the official USDOT SSAM 3 console engine locally on macOS or Linux."""

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

URL = "https://raw.githubusercontent.com/usdot-jpo-codehub/SSAM/master/SSAMDLL/SSAMDLL.zip"
SHA256 = "4a1b9eb86bc8e310a5ea6e8f21b7bc70741fe23f6293a727656a58158303461a"
DEFAULT_BINARY = Path("build/arebic-ssam")


def build(archive=None, target=DEFAULT_BINARY):
    compiler = shutil.which("c++")
    if not compiler:
        raise RuntimeError("Install a C++14 compiler before building SSAM.")
    target = Path(target).resolve()
    target.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        work = Path(temp)
        if archive is None:
            archive = work / "SSAMDLL.zip"
            subprocess.run(["curl", "-fsSL", "--max-time", "120", URL, "-o", str(archive)],
                           check=True)
        if hashlib.sha256(Path(archive).read_bytes()).hexdigest() != SHA256:
            raise ValueError("Unexpected SSAMDLL archive version. Check its source before building.")
        with ZipFile(archive) as bundle:
            for member in bundle.namelist():
                if member.endswith((".h", ".cpp")):
                    bundle.extract(member, work)
        # The console code only needs Windows headers for DLL declarations.
        # Compile it as one program and supply standard C++ headers directly.
        for header in ("windows.h", "SDKDDKVer.h"):
            (work / header).touch()
        sources = ["Conflict", "Event", "MotionPrediction", "SSAM", "Summary", "Utility",
                   "Vehicle", "ZoneGrid"]
        command = [compiler, "-O2", "-std=c++14", "-D__declspec(x)=", "-I.", "-Iinclude"]
        for header in ("cfloat", "algorithm", "iostream", "stdexcept", "cmath"):
            command.extend(["-include", header])
        command.extend(f"src/{name}.cpp" for name in sources)
        subprocess.run(command + ["SSAM/Source.cpp", "-o", "console"], cwd=work, check=True)
        (work / "console").replace(target)
    print(f"Built SSAM console at {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="local USDOT SSAMDLL.zip instead of download")
    parser.add_argument("--output", type=Path, default=DEFAULT_BINARY)
    args = parser.parse_args()
    build(args.archive, args.output)
