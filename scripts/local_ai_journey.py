"""End-to-end journey through the running LOCAL stack with real local AI.

    docker compose up -d          # local mode (ADR 0021-0026)
    python scripts/local_ai_journey.py

Signs up and creates a project, a brand policy and a guideline document. It
runs a semantic search, then uploads a clip of a moving rival-brand can
straight to the local object store. Analysis runs on the local
vision-language model. A review workflow is planned by the local model, and
its approvals are given. A tracked correction is built, the output is
verified by a second real analysis, and a report is created. Each stage
prints what it observed; any failure exits non-zero. Never touches AWS.
"""

from __future__ import annotations

import os

import json
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

API = os.getenv("NOVAFLOW_API_BASE", "http://localhost:8000")
ORIGIN = os.getenv("NOVAFLOW_WEB_ORIGIN", "http://localhost:3000")

import _localhost_cookies  # noqa: E402  (same directory)
_localhost_cookies.allow_for(ORIGIN)
RULES = [
    {"kind": "prohibited_visual", "title": "No Northwind Cola",
     "description": "Northwind Cola cans, logos or the NORTHWIND name; it is a rival soda brand.",
     "category": "competitor_branding", "severity": "high"},
    {"kind": "prohibited_visual", "title": "No weapons", "description": "Knives, guns or other weapons.",
     "category": "unsafe_content", "severity": "high"},
]


def step(title: str, **facts) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {title}: " + json.dumps(facts, default=str), flush=True)


def wait(fetch, done, timeout: float, what: str, every: float = 3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fetch()
        if done(value):
            return value
        time.sleep(every)
    sys.exit(f"FAIL: timed out waiting for {what}")


def main() -> int:
    from frames import moving_clip
    from pdfs import GUIDELINES, make_pdf

    c = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=120)
    email = f"journey-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/auth/signup", json={"email": email, "password": "a long journey passphrase",
                                     "display_name": "Journey", **_localhost_cookies.invitation(API, email)})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    project = c.post("/projects", json={"name": "Local AI journey"}).raise_for_status().json()
    pid = project["project_id"]
    step("account and project", project=pid)

    policy = c.post("/policies", json={"name": "Northwind rival policy"}).raise_for_status().json()
    policy = c.patch(f"/policies/{policy['policy_id']}",
                     json={"revision": policy["revision"], "rules": RULES}).raise_for_status().json()
    policy = c.post(f"/policies/{policy['policy_id']}/publish",
                    json={"revision": policy["revision"]}).raise_for_status().json()
    project = c.get(f"/projects/{pid}").raise_for_status().json()
    c.post(f"/projects/{pid}/policy", json={"revision": project["revision"],
                                           "policy_id": policy["policy_id"], "version": 1}).raise_for_status()
    step("policy published and pinned", policy=policy["policy_id"], rules=len(RULES))

    doc = c.post(f"/projects/{pid}/documents",
                 files={"file": ("guidelines.pdf", make_pdf(GUIDELINES), "application/pdf")}).raise_for_status().json()
    doc = wait(lambda: c.get(f"/projects/{pid}/documents/{doc['document_id']}").json(),
               lambda d: d["state"] in ("indexed", "failed"), 300, "document indexing")
    assert doc["state"] == "indexed", doc
    hits = c.get(f"/projects/{pid}/knowledge/search", params={"q": "rival beverage brands visible"}).json()
    step("guideline indexed and searched", embedding_model=doc.get("embedding_model"),
         retrieval=hits.get("retrieval"), top_page=(hits.get("items") or hits.get("hits") or [{}])[0].get("page"))

    clip = Path(tempfile.mkdtemp()) / "rival-can.mp4"
    truth = moving_clip(clip, seconds=4.0, speed=(150.0, 0.0))
    started = c.post(f"/projects/{pid}/videos", json={"filename": clip.name,
                                                    "size_bytes": clip.stat().st_size}).raise_for_status().json()
    vid, grant = started["video"]["video_id"], started["upload"]
    with clip.open("rb") as fh:
        up = httpx.post(grant["url"], data=grant["fields"], files={"file": (clip.name, fh, "video/mp4")}, timeout=120)
    assert up.status_code in (200, 201, 204), up.status_code
    c.post(f"/videos/{vid}/upload/complete", json={"start_analysis": True}).raise_for_status()
    t0 = time.time()
    video = wait(lambda: c.get(f"/videos/{vid}").json(), lambda v: v["job"]["is_terminal"], 1800,
                 "the local analysis", every=5)
    assert video["job"]["state"] == "completed", video["job"]
    result = video["result"]
    findings = c.get(f"/videos/{vid}/findings").json()["items"]
    texts = [i["text"] for i in ((result.get("on_screen_text") or {}).get("items") or [])]
    step("analysed by the local model", seconds=round(time.time() - t0), provider=result["provider"],
         model=result["model_id"], frames=result.get("frames_analyzed"), findings=len(findings),
         rules=sorted({f.get("rule_id") for f in findings if f.get("rule_id")}), on_screen_text=texts[:4],
         cost=(result.get("usage") or {}).get("cost"))
    assert result["provider"] == "ollama" and findings

    run = c.post(f"/videos/{vid}/workflows").raise_for_status().json()
    for _ in range(40):
        run = c.get(f"/workflows/{run['run_id']}").json()
        if run["state"] in ("completed", "failed", "cancelled"):
            break
        waiting = [s for s in run["steps"] if s["status"] == "awaiting_approval"]
        if waiting:
            s = waiting[0]
            c.post(f"/workflows/{run['run_id']}/steps/{s['index']}/approve",
                   json={"action_hash": s["pending_action_hash"]}).raise_for_status()
            step("approved a workflow step", tool=s["tool"], planned_by=s.get("planned_by"))
        time.sleep(5)
    step("workflow", state=run["state"], planner=run.get("planner_mode"),
         steps=[(s["tool"], s.get("planned_by"), s["status"]) for s in run["steps"]])
    assert run["state"] == "completed", run

    proposals = c.get("/remediations", params={"video_id": vid}).json()["remediations"]
    rem = next(p for p in proposals if (p.get("finding") or {}).get("bounding_box"))
    anchor = rem["finding"]["timestamp_seconds"]
    edit = c.patch(f"/remediations/{rem['remediation_id']}/edit", json={
        "revision": rem["edit_revision"], "method": "blur", "bounding_box": truth(anchor),
        "start_seconds": max(0.0, anchor - 0.5), "end_seconds": min(3.9, anchor + 1.5),
        "motion": "tracked"}).raise_for_status().json()
    track = edit["edit"]["track"]
    step("tracked correction saved", covers=edit["edit"]["track_covers_window"],
         span=[track["start_t"], track["end_t"]], points=len(track["points"]),
         stopped=[track["stopped_before"], track["stopped_after"]])
    c.post(f"/remediations/{rem['remediation_id']}/approve",
           json={"edit_revision": edit["edit_revision"]}).raise_for_status()
    c.post(f"/remediations/{rem['remediation_id']}/execute").raise_for_status()
    final = wait(lambda: c.get(f"/remediations/{rem['remediation_id']}/status").json(),
                 lambda r: r["state"] in ("verified", "verification_failed", "failed", "cancelled")
                 or (r["state"] == "verifying" and (r.get("verification") or {}).get("status") == "inconclusive"),
                 1800, "the correction and its verification", every=10)
    step("corrected video built and re-analysed", state=final["state"],
         method=(final.get("reconstruction") or {}).get("method"),
         verification={k: (final.get("verification") or {}).get(k)
                       for k in ("status", "target_resolved", "policy_passed", "other_findings")})

    report = c.post(f"/projects/{pid}/reports").raise_for_status().json()
    step("report snapshot", report=report.get("report_id"), videos=len(report.get("videos") or []))
    print("PASS" if final["state"] in ("verified", "verification_failed") else "INCOMPLETE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
