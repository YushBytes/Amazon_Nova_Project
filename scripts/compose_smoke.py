"""Smoke test for the local Docker Compose stack (upgrade Phase 12).

    ANALYSIS_FIXTURE_DELAY_MS=1500 JOB_LEASE_SECONDS=30 docker compose up -d
    python scripts/compose_smoke.py

Signs up, uploads a generated clip straight to the S3 emulator, starts
analysis, HARD-KILLS the worker container mid-job, starts it again and
requires the job to be recovered and completed. Then restarts the whole stack
(except the in-memory S3 emulator) and requires a fresh sign-in, the project,
the video and its result to have persisted.
Local stack only: it calls `docker compose` and never touches AWS.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

API = "http://localhost:8000"
ORIGIN = "http://localhost:3000"


def compose(*args: str) -> None:
    subprocess.run(["docker", "compose", *args], check=True, capture_output=True)


def clip(seconds: int) -> Path:
    path = Path(tempfile.mkdtemp()) / "smoke.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"testsrc=size=320x240:rate=10:duration={seconds}", "-pix_fmt", "yuv420p",
                    str(path)], check=True)
    return path


def wait(predicate, timeout: float, what: str):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            value = predicate()
        except httpx.TransportError:      # a service still starting
            value = None
        if value:
            return value
        time.sleep(1)
    sys.exit(f"FAIL: timed out waiting for {what}")


def session(email: str, password: str, signup: bool) -> httpx.Client:
    c = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=30)
    body = {"email": email, "password": password}
    if signup:
        body["display_name"] = "Smoke"
    r = c.post("/auth/signup" if signup else "/auth/login",
               json=body if signup else {"login": email, "password": password})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c


def main() -> None:
    email, password = f"smoke-{uuid.uuid4().hex[:8]}@example.com", "a long smoke-test passphrase"
    c = session(email, password, signup=True)
    pid = c.post("/projects", json={"name": "Compose smoke"}).raise_for_status().json()["project_id"]
    video = clip(10)
    started = c.post(f"/projects/{pid}/videos",
                     json={"filename": video.name, "size_bytes": video.stat().st_size}).raise_for_status().json()
    vid, grant = started["video"]["video_id"], started["upload"]
    with video.open("rb") as fh:
        r = httpx.post(grant["url"], data=grant["fields"], files={"file": (video.name, fh, "video/mp4")})
    assert r.status_code in (200, 201, 204), f"upload to the emulator failed: {r.status_code}"
    c.post(f"/videos/{vid}/upload/complete", json={"start_analysis": True}).raise_for_status()

    job = lambda: c.get(f"/videos/{vid}").raise_for_status().json()["job"]  # noqa: E731
    wait(lambda: (job().get("frames_audited") or 0) >= 1, 120, "the first analysed frame")
    compose("kill", "worker")                      # SIGKILL: no shutdown handler runs
    print("worker killed mid-analysis:", job()["state"], job()["frames_audited"], "frames")
    compose("start", "worker")
    done = wait(lambda: (j := job())["is_terminal"] and j, 240, "recovery to a terminal state")
    assert done["state"] == "completed", done
    assert done["recovered_count"] >= 1, done
    print("recovered and completed: attempt", done["attempt"], "recovered_count", done["recovered_count"])

    # Restart everything that holds state durably. The S3 emulator (Moto) keeps
    # objects in memory only, so restarting `s3` would lose uploaded media:
    # a documented limit of the LOCAL stack (real S3 is durable).
    compose("restart", "mongo", "api", "worker", "frontend")
    wait(lambda: httpx.get(API + "/health/ready").status_code == 200, 120, "readiness after restart")
    c2 = session(email, password, signup=False)
    again = c2.get(f"/videos/{vid}").raise_for_status().json()["job"]
    assert again["state"] == "completed", again
    media = c2.get(f"/videos/{vid}").json().get("media") or {}
    print("persisted across a restart of mongo/api/worker/frontend: account, project, video, result")
    print("media keys on the record:", sorted(media)[:4])
    print("PASS")


if __name__ == "__main__":
    main()
