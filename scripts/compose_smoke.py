"""Smoke test for the local Docker Compose stack (upgrade Phase 12).

    JOB_LEASE_SECONDS=30 docker compose up -d
    python scripts/compose_smoke.py

Signs up, uploads a generated clip straight to the local object store
(SeaweedFS, ADR 0023), starts analysis with the configured provider (the
local model by default, ADR 0021), HARD-KILLS the worker container mid-job,
starts it again and requires the job to be recovered and completed. Then
restarts EVERY stateful service, the object store included, and requires a
fresh sign-in, the project, the video, its result and its media bytes to
have persisted.
Local stack only: it calls `docker compose` and never touches AWS.
"""

from __future__ import annotations

import os
from urllib.parse import urljoin

import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

API = os.getenv("NOVAFLOW_API_BASE", "http://localhost:8000")
ORIGIN = os.getenv("NOVAFLOW_WEB_ORIGIN", "http://localhost:3000")

import _localhost_cookies  # noqa: E402  (same directory)
_localhost_cookies.allow_for(ORIGIN)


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
        body.update(display_name="Smoke", **_localhost_cookies.invitation(API, email))
    r = c.post("/auth/signup" if signup else "/auth/login",
               json=body if signup else {"login": email, "password": password})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c


def main() -> None:
    email, password = f"smoke-{uuid.uuid4().hex[:8]}@example.com", "a long smoke-test passphrase"
    c = session(email, password, signup=True)
    pid = c.post("/projects", json={"name": "Compose smoke"}).raise_for_status().json()["project_id"]
    video = clip(6)
    started = c.post(f"/projects/{pid}/videos",
                     json={"filename": video.name, "size_bytes": video.stat().st_size}).raise_for_status().json()
    vid, grant = started["video"]["video_id"], started["upload"]
    with video.open("rb") as fh:
        # A freshly created store allocates its first volume on the first write.
        r = httpx.post(grant["url"], data=grant["fields"], files={"file": (video.name, fh, "video/mp4")},
                       timeout=120)
    assert r.status_code in (200, 201, 204), f"upload to the emulator failed: {r.status_code}"
    c.post(f"/videos/{vid}/upload/complete", json={"start_analysis": True}).raise_for_status()

    job = lambda: c.get(f"/videos/{vid}").raise_for_status().json()["job"]  # noqa: E731
    wait(lambda: (job().get("frames_audited") or 0) >= 1, 600, "the first analysed frame")
    compose("kill", "worker")                      # SIGKILL: no shutdown handler runs
    print("worker killed mid-analysis:", job()["state"], job()["frames_audited"], "frames")
    compose("start", "worker")
    done = wait(lambda: (j := job())["is_terminal"] and j, 1200, "recovery to a terminal state")
    assert done["state"] == "completed", done
    assert done["recovered_count"] >= 1, done
    print("recovered and completed: attempt", done["attempt"], "recovered_count", done["recovered_count"])

    # Restart everything that holds state durably. The S3 emulator (Moto) keeps
    # objects in memory only, so restarting `s3` would lose uploaded media:
    # a documented limit of the LOCAL stack (real S3 is durable).
    compose("restart", "mongo", "s3", "api", "worker", "frontend")
    wait(lambda: httpx.get(API + "/health/ready").status_code == 200, 120, "readiness after restart")
    c2 = session(email, password, signup=False)
    again = c2.get(f"/videos/{vid}").raise_for_status().json()["job"]
    assert again["state"] == "completed", again
    view = c2.get(f"/videos/{vid}").json()
    playback = view.get("playback_url")
    assert playback, view
    # A relative link (API_URL=/api behind the demo proxy) resolves against the
    # page origin, exactly as the browser resolves it.
    url = urljoin(ORIGIN + "/", playback)
    body = wait(lambda: (r := c2.get(url, headers={"Range": "bytes=0-1023"})).status_code == 206 and r,
                120, "media playback after the restart")
    assert len(body.content) == 1024, len(body.content)
    full = c2.get(url)
    assert full.status_code == 200 and len(full.content) == video.stat().st_size, full.status_code
    print("persisted across a restart of mongo/s3/api/worker/frontend: account, project, video,"
          " result and the media bytes (range and full reads)")
    print("analysed by:", done.get("provider") or view.get("result", {}).get("provider"),
          (view.get("result") or {}).get("model_id"))
    print("PASS")


if __name__ == "__main__":
    main()
