"""Optional Apple Metal reservation scheduler. Loaded only on explicit request."""

import ctypes as ct
from functools import lru_cache
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from .controller import CLEARANCE_S, Approach, Plan, make_plan, ordered_requests, predict
from .network import Movement

_ROOT = Path(__file__).parent
_TICKS = 10 ** 12
_SLOT = struct.Struct("<QQQ")
_STRIDE = 32 * _SLOT.size


@lru_cache(maxsize=1)
def _bridge():
    """Build once per Python process. Never load a binary from the repository."""
    if sys.platform != "darwin":
        raise RuntimeError("The Metal backend requires a Mac with an Apple GPU. Use --backend cpu.")
    with TemporaryDirectory(prefix="arebic-metal-") as temp:
        target = Path(temp) / "metal.dylib"
        try:
            subprocess.run(["/usr/bin/clang", "-O2", "-fobjc-arc", "-dynamiclib",
                            "-framework", "Foundation", "-framework", "Metal",
                            "-fmodules-cache-path=" + temp, str(_ROOT / "metal_bridge.m"),
                            "-o", str(target)], capture_output=True, text=True, check=True)
            library = ct.CDLL(str(target))
        except (OSError, subprocess.CalledProcessError) as error:
            detail = getattr(error, "stderr", None) or str(error)
            raise RuntimeError("Metal bridge build failed. Check Xcode Command Line Tools. "
                               + detail) from error
    ptr, size = ct.c_void_p, ct.c_size_t
    library.arebic_open.argtypes = [ct.c_char_p, ptr, ptr]
    library.arebic_open.restype = ptr
    library.arebic_run.argtypes = [ptr, ptr, size, ptr, size, ct.c_uint32, ptr]
    library.arebic_run.restype = ct.c_int
    library.arebic_close.argtypes = [ptr]
    library.arebic_close.restype = None
    return library


@lru_cache(maxsize=128)
def _slots(move: Movement):
    # With a per-cell max-clearance table, the first arrival is binding
    # on entry, and the last rear exit is binding for subsequent vehicles.
    cells = {}
    for cell, offset in move.cells:
        if not 1 <= cell <= 196:
            raise ValueError("Metal requires 14x14 AReBIC grid cells")
        first, last = cells.get(cell, (offset, offset))
        cells[cell] = (min(first, offset), max(last, offset))
    if len(cells) > 31 or not 1 <= move.detector <= 12:
        raise ValueError("Metal requires 1..12 approach IDs and at most 31 distinct cells")
    return tuple((cell, first, last) for cell, (first, last) in cells.items())


class MetalScheduler:
    """Dispatch live cell reservations to the GPU and return advisory plans."""

    def __init__(self):
        self.library = _bridge()
        device = ct.create_string_buffer(256)
        self.error = ct.create_string_buffer(4096)
        source = (_ROOT / "reservations.metal").read_bytes()
        self.handle = self.library.arebic_open(source, device, self.error)
        if not self.handle:
            raise RuntimeError("Metal initialization failed. " + self.error.value.decode(errors="replace"))
        self.device = device.value.decode()
        self.dispatches = 0
        self.requests = 0

    def close(self):
        if self.handle:
            self.library.arebic_close(self.handle)
            self.handle = None

    def __call__(self, now: float, approaches: list[Approach],
                 priority: dict[str, int]) -> dict[str, Plan]:
        if not self.handle:
            raise RuntimeError("Metal scheduler is closed")
        if not approaches:
            return {}
        cars = ordered_requests(approaches, priority)
        estimates = [predict(now, car) for car in cars]
        count = len(cars)
        payload = bytearray(count * _STRIDE)
        for i, (car, p) in enumerate(zip(cars, estimates)):
            base = i * _STRIDE
            # Use relative times, keeping the GPU independent of the
            # absolute clock and avoiding single-precision drift.
            factor = _TICKS / p.within
            rear = car.length * factor + CLEARANCE_S * _TICKS
            _SLOT.pack_into(payload, base, 196 + car.movement.detector,
                            round((p.earliest - now) * _TICKS), round(rear))
            for j, (cell, first, last) in enumerate(_slots(car.movement), 1):
                _SLOT.pack_into(payload, base + j * _SLOT.size, cell,
                                round(first * factor), round(last * factor + rear))
        packed = (ct.c_char * len(payload)).from_buffer(payload)
        times = (ct.c_uint64 * count)()
        status = self.library.arebic_run(self.handle, packed, len(payload), times,
                                         ct.sizeof(times), count, self.error)
        if status:
            raise RuntimeError("Metal dispatch failed. " + self.error.value.decode(errors="replace"))
        self.dispatches += 1
        self.requests += count
        return {car.vehicle: make_plan(now, car, p, max(p.earliest, now + ticks / _TICKS))
                for car, p, ticks in zip(cars, estimates, times)}
