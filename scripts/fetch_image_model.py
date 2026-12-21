"""Resumable, memory-bounded download of the pinned image model (ADR 0026).

    python scripts/fetch_image_model.py [DEST]     # default ~/novaflow-models

For hosts where the Hugging Face client stalls or bandwidth is poor.
- Each file is fetched as 64 MB parts kept on disk (`<file>.parts/`); a
  rerun resumes each part from its current size with an HTTP Range request
  and skips finished parts.
- At most 6 parts download at once (curl when available); every read is 1 MB and is written
  straight to disk (no part or file is held in memory).
- Parts are concatenated by streaming, and the result must match the
  SHA-256 pinned in backend/local_image.py, or it is deleted.
Nothing here is trusted until that hash matches.
"""

from __future__ import annotations

import concurrent.futures as cf
import hashlib
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import local_image  # noqa: E402  (pins live there)

PART = 64 * 1024 * 1024
WORKERS = 6
READ = 1024 * 1024
CURL = shutil.which("curl")
BASE = f"https://huggingface.co/{local_image.REPO}/resolve/{local_image.REVISION}/"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(READ), b""):
            digest.update(block)
    return digest.hexdigest()


def remote_size(url: str) -> int:
    request = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return int(response.headers["Content-Range"].split("/")[1])


def fetch_part(url: str, path: Path, start: int, end: int) -> None:
    want = end - start + 1
    for attempt in range(12):
        have = path.stat().st_size if path.exists() else 0
        if have == want:
            return
        if have > want:
            path.unlink()
            have = 0
        try:
            if CURL:
                # curl streams straight to the part file; measured several
                # times faster than urllib against the Hugging Face CDN here.
                with path.open("ab") as out:
                    subprocess.run([CURL, "-s", "-L", "--fail", "--max-time", "900",
                                    "--speed-limit", "10000", "--speed-time", "60",
                                    "-r", f"{start + have}-{end}", url],
                                   stdout=out, check=True, timeout=960)
            else:
                request = urllib.request.Request(url, headers={"Range": f"bytes={start + have}-{end}"})
                with urllib.request.urlopen(request, timeout=120) as response, path.open("ab") as out:
                    while chunk := response.read(READ):
                        out.write(chunk)
        except Exception:  # noqa: BLE001 - network: retry with backoff
            time.sleep(min(60, 3 * (attempt + 1)))
    raise RuntimeError(f"part {path.name} did not complete")


def fetch_file(dest: Path, name: str, digest: str | None) -> None:
    target = dest / name
    if target.exists() and digest and sha256(target) == digest:
        print(f"{name}: already verified", flush=True)
        return
    url = BASE + name
    total = remote_size(url)
    parts_dir = target.with_name(target.name + ".parts")
    parts_dir.mkdir(parents=True, exist_ok=True)
    ranges = [(i, s, min(s + PART, total) - 1) for i, s in enumerate(range(0, total, PART))]
    started = time.time()
    with cf.ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(lambda r: fetch_part(url, parts_dir / f"{r[0]:05d}", r[1], r[2]), ranges))
    partial = target.with_name(target.name + ".assembling")
    with partial.open("wb") as out:
        for index, _, _ in ranges:
            with (parts_dir / f"{index:05d}").open("rb") as part:
                shutil.copyfileobj(part, out, READ)
    if digest and sha256(partial) != digest:
        partial.unlink()
        raise RuntimeError(f"{name}: SHA-256 mismatch; parts kept for inspection")
    partial.replace(target)
    shutil.rmtree(parts_dir)
    print(f"{name}: {total} bytes in {time.time() - started:.0f}s, "
          + ("SHA-256 verified" if digest else "NO PINNED HASH"), flush=True)


def main() -> int:
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "novaflow-models" / "lcm-dreamshaper-v7-onnx"
    for name, digest in {**local_image.TEXT_FILES, **local_image.FILES}.items():
        fetch_file(dest, name, digest)
    local_image.verify_model_dir(dest)
    print("all files present and verified:", dest, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
