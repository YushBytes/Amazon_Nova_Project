"""Measure local replacement-image generation (ADR 0026).

    IMAGE_MODEL_DIR=... python measure_image_generation.py OUT_DIR

Loads the pinned model, generates images for realistic replacement
prompts with fixed seeds, and reports load time, per-image latency and the
process's peak working set. The PNGs are written to OUT_DIR for human
review of quality. Nothing is uploaded anywhere.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from pathlib import Path

PROMPTS = [
    ("plain-can", "a plain unbranded silver soda can on a white background, product photo"),
    ("own-brand", "a blue soda can with the word FIZZ, studio product photo"),
    ("fruit", "a bowl of fresh oranges on a wooden table, natural light"),
    ("sign", "a blank white wooden sign board, photo"),
]


def peak_working_set_mb() -> float | None:
    if os.name != "nt":
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    kernel32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p     # a pointer-sized handle
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    ok = psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return round(counters.PeakWorkingSetSize / 2**20, 1) if ok else None


def main() -> int:
    import local_image

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("generated")
    out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    local_image._load()
    load_seconds = round(time.perf_counter() - started, 1)
    rows = []
    count = int(os.environ.get("MEASURE_IMAGES", len(PROMPTS)))
    for name, prompt in PROMPTS[:count]:
        data, info = local_image.generate(prompt, seed=42)
        (out / f"{name}.png").write_bytes(data)
        rows.append({"name": name, "prompt": prompt, "seconds": info["seconds"], "bytes": len(data)})
    print(json.dumps({"model": local_image.MODEL_ID, "load_seconds": load_seconds,
                      "images": rows, "peak_working_set_mb": peak_working_set_mb(),
                      "cpu_threads": os.cpu_count()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
