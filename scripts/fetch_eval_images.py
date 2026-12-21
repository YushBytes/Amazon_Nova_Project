"""Fetch the real-v1 evaluation photographs (ADR 0024) without redistributing them.

    python scripts/fetch_eval_images.py [DEST]     # default ~/novaflow-eval-images

Downloads each Wikimedia Commons file listed in backend/evaluation/real-v1.json
and checks it against the recorded SHA-256 (the exact bytes that were
labelled). A changed or missing file is reported, never silently used. Each
image keeps the licence and author recorded in the manifest.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "backend" / "evaluation" / "real-v1.json"
HEADERS = {"User-Agent": "NovaFlowEvaluation/1.0 (research; local evaluation dataset)"}


def main() -> int:
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "novaflow-eval-images"
    dest.mkdir(parents=True, exist_ok=True)
    bad = 0
    for image in json.loads(MANIFEST.read_text(encoding="utf-8"))["images"]:
        path = dest / f"{image['id']}.jpg"
        if not path.exists():
            request = urllib.request.Request(image["url"], headers=HEADERS)
            path.write_bytes(urllib.request.urlopen(request, timeout=60).read())
        if hashlib.sha256(path.read_bytes()).hexdigest() != image["sha256"]:
            print(f"{image['id']}: SHA-256 differs from the labelled file; not usable")
            bad += 1
    print(f"{dest}: {'all files verified' if not bad else f'{bad} file(s) differ'}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
