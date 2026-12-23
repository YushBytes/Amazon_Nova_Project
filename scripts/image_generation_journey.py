"""Generated-replacement workflow on the running local stack (ADR 0026).

    python scripts/image_generation_journey.py EMAIL PASSWORD VIDEO_ID

Takes an undecided proposal on VIDEO_ID (owned by EMAIL) and runs it through
an overlay edit, approval, local generation from a description, a preview of
the result on the analysed frame, the build, and verification by a real
re-analysis. It prints each stage; any failure exits non-zero. Local stack
only; no AWS.
"""

from __future__ import annotations

import os

import base64
import json
import sys
import time

import httpx

API, ORIGIN = os.getenv("NOVAFLOW_API_BASE", "http://localhost:8000"), os.getenv("NOVAFLOW_WEB_ORIGIN", "http://localhost:3000")

import _localhost_cookies  # noqa: E402  (same directory)
_localhost_cookies.allow_for(ORIGIN)


def main() -> int:
    email, password, vid = sys.argv[1:4]
    c = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=600)
    r = c.post("/auth/login", json={"login": email, "password": password})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    caps = c.get("/remediations/capabilities").json()
    print("capabilities:", {k: caps[k] for k in ("generation_available", "generation_provider")})
    proposals = c.get("/remediations", params={"video_id": vid}).json()["remediations"]
    rem = next(p for p in proposals if p["state"] == "proposed" and (p.get("finding") or {}).get("bounding_box"))
    rid, t = rem["remediation_id"], rem["finding"]["timestamp_seconds"]
    edit = c.patch(f"/remediations/{rid}/edit", json={
        "revision": rem["edit_revision"], "method": "overlay", "bounding_box": rem["finding"]["bounding_box"],
        "start_seconds": max(0.0, t - 0.5), "end_seconds": t + 0.5, "motion": "static"}).raise_for_status().json()
    c.post(f"/remediations/{rid}/approve", json={"edit_revision": edit["edit_revision"]}).raise_for_status()
    started = time.perf_counter()
    gen = c.post(f"/remediations/{rid}/generate",
                 json={"instruction": "a plain unbranded blue soda can, studio product photo"})
    print("generate:", gen.status_code, round(time.perf_counter() - started, 1), "s")
    gen.raise_for_status()
    body = gen.json()
    print("asset:", {k: body.get(k) for k in ("state", "asset_source", "asset_content_type", "asset_bytes")},
          body.get("asset_generation"))
    preview = c.post(f"/remediations/{rid}/preview", json={
        "method": "overlay", "bounding_box": rem["finding"]["bounding_box"]}).raise_for_status().json()
    image = base64.b64decode(preview["image"].split(",", 1)[1])
    open(sys.argv[4] if len(sys.argv) > 4 else "preview.jpg", "wb").write(image)
    print("preview:", len(image), "bytes; region", preview["region"])
    c.post(f"/remediations/{rid}/execute").raise_for_status()
    deadline = time.time() + 1500
    while time.time() < deadline:
        status = c.get(f"/remediations/{rid}/status").json()
        if status["state"] in ("verified", "verification_failed", "failed", "cancelled"):
            break
        time.sleep(10)
    verification = status.get("verification") or {}
    print("final:", status["state"], (status.get("reconstruction") or {}).get("method"),
          json.dumps({k: verification.get(k) for k in ("target_resolved", "policy_passed")}),
          "other findings:", len(verification.get("other_findings") or []))
    return 0 if status["state"] in ("verified", "verification_failed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
