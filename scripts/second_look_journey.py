"""Second look (ADR 0024) through the running stack: findings and timing.

    python scripts/fetch_eval_images.py          # once: the licensed real-v1 photos
    docker compose up -d
    python scripts/second_look_journey.py --label on [--out result.json]
    LOCAL_SECOND_LOOK=false docker compose up -d worker
    python scripts/second_look_journey.py --label off

Builds a 6 s clip from three real-v1 photographs: two decoys (diet Pepsi,
Pepsi) and one real Coca-Cola can, 2 s each. Then it signs up a fresh
account, publishes the real-v1 policy ("No Coca-Cola", Pepsi allowed),
uploads and analyses the clip on the local model, and prints each finding
with its close-up text and the wall-clock analysis time. Local stack only.
"""

from __future__ import annotations

import os

import argparse
import json
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import httpx

API, ORIGIN = os.getenv("NOVAFLOW_API_BASE", "http://localhost:8000"), os.getenv("NOVAFLOW_WEB_ORIGIN", "http://localhost:3000")

import _localhost_cookies  # noqa: E402  (same directory)
_localhost_cookies.allow_for(ORIGIN)
ROOT = Path(__file__).resolve().parent.parent
IMAGES = Path.home() / "novaflow-eval-images"
CLIP_IMAGES = ["r21", "r24", "r00"]  # diet Pepsi decoy, Pepsi decoy, real Coca-Cola


def clip(directory: Path) -> Path:
    out = directory / "second-look.mp4"
    inputs = []
    for image in CLIP_IMAGES:
        inputs += ["-loop", "1", "-t", "2", "-i", str(IMAGES / f"{image}.jpg")]
    scale = "".join(f"[{i}:v]scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
                    f"setsar=1,fps=25[v{i}];" for i in range(len(CLIP_IMAGES)))
    concat = "".join(f"[v{i}]" for i in range(len(CLIP_IMAGES))) + f"concat=n={len(CLIP_IMAGES)}:v=1:a=0[out]"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", scale + concat,
                    "-map", "[out]", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    c = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=120)
    email = f"look-{uuid.uuid4().hex[:8]}@example.com"  # throwaway local test account
    r = c.post("/auth/signup", json={"email": email,
                                     "password": "a second look passphrase", "display_name": "Look"})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    project = c.post("/projects", json={"name": f"Second look ({args.label})"}).raise_for_status().json()
    rules = json.loads((ROOT / "backend/evaluation/real-v1.json").read_text(encoding="utf-8"))["policy"]
    policy = c.post("/policies", json={"name": "No Coca-Cola (real-v1)"}).raise_for_status().json()
    policy = c.patch(f"/policies/{policy['policy_id']}",
                     json={"revision": policy["revision"], "rules": rules}).raise_for_status().json()
    published = c.post(f"/policies/{policy['policy_id']}/publish",
                       json={"revision": policy["revision"]}).raise_for_status().json()
    c.post(f"/projects/{project['project_id']}/policy",
           json={"revision": project["revision"], "policy_id": policy["policy_id"],
                 "version": published.get("latest_version") or 1}).raise_for_status()

    with tempfile.TemporaryDirectory() as tmp:
        video = clip(Path(tmp))
        started = c.post(f"/projects/{project['project_id']}/videos",
                         json={"filename": video.name, "size_bytes": video.stat().st_size}).raise_for_status().json()
        grant = started["upload"]
        with video.open("rb") as fh:
            httpx.post(grant["url"], data=grant["fields"],
                       files={"file": (video.name, fh, "video/mp4")}, timeout=120).raise_for_status()
    vid = started["video"]["video_id"]
    t0 = time.monotonic()
    c.post(f"/videos/{vid}/upload/complete", json={"start_analysis": True}).raise_for_status()
    while not (job := c.get(f"/videos/{vid}").raise_for_status().json()["job"])["is_terminal"]:
        time.sleep(3)
    elapsed = round(time.monotonic() - t0, 1)
    findings = c.get(f"/videos/{vid}/findings").raise_for_status().json()["items"]
    result = {
        "label": args.label, "account": email, "state": job["state"], "frames_audited": job.get("frames_audited"),
        "analysis_seconds": elapsed, "video_id": vid, "project_id": project["project_id"],
        "findings": [{"t": f["timestamp"], "category": f["category_key"], "rule_id": f.get("rule_id"),
                      "close_up_text": (f.get("second_look") or {}).get("read") if f.get("second_look") else None}
                     for f in findings],
    }
    print(json.dumps(result, indent=1))
    if args.out:
        args.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 0 if job["state"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
