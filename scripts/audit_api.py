"""Functional and security probe of a RUNNING local stack (quality audit).

    docker compose up -d
    python scripts/audit_api.py            # exit 0 only if every check passes

Creates its own isolated accounts and data (it never touches existing
users) and checks behaviour through the real HTTP API and storage:
authentication and sessions, CSRF and Origin, input validation, NoSQL
injection, path traversal, upload limits and content validation,
cross-tenant isolation, policy versioning, document handling, security
headers, CORS, rate limiting and health. Local stack only; never AWS.
"""

from __future__ import annotations

import os

import json
import sys
import time
import uuid

import httpx

# Point at another deployment (e.g. the demo proxy) with NOVAFLOW_API_BASE / NOVAFLOW_WEB_ORIGIN.
API, WEB = os.getenv("NOVAFLOW_API_BASE", "http://localhost:8000"), os.getenv("NOVAFLOW_WEB_ORIGIN", "http://localhost:3000")
ORIGIN = WEB

import _localhost_cookies  # noqa: E402  (same directory)
_localhost_cookies.allow_for(ORIGIN)
RESULTS: list[dict] = []


def check(area: str, name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append({"area": area, "check": name, "pass": bool(ok), "detail": detail[:200]})
    print(f"[{'PASS' if ok else 'FAIL'}] {area}: {name}" + (f" - {detail[:160]}" if detail and not ok else ""))
    return ok


def call(client: httpx.Client, method: str, url: str, **kw) -> httpx.Response:
    """One request; waits out a 429 so ordinary steps are not rate-limited."""
    for _ in range(4):
        r = client.request(method, url, **kw)
        if r.status_code != 429:
            return r
        time.sleep(min(70, int(r.headers.get("Retry-After") or 20) + 1))
    return r


def account(tag: str) -> tuple[httpx.Client, str, str]:
    c = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=120)
    email, password = f"audit-{tag}-{uuid.uuid4().hex[:8]}@example.com", "an audit passphrase 2026"
    r = call(c, "POST", "/auth/signup", json={"email": email, "password": password, "display_name": f"Audit {tag}",
                                             **_localhost_cookies.invitation(API, email)})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c, email, password


def main() -> int:
    a, a_email, a_password = account("a")
    b, _, _ = account("b")

    # --- authentication and sessions -----------------------------------------------
    cookie = a.cookies.jar
    set_cookie = next((c for c in cookie), None)
    check("auth", "session cookie is HttpOnly", set_cookie is not None and
          set_cookie.has_nonstandard_attr("HttpOnly"), str(set_cookie))
    anon = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=60)
    check("auth", "protected route without a session is 401", call(anon, "GET", "/auth/me").status_code == 401)
    wrong = call(anon, "POST", "/auth/login", json={"login": a_email, "password": "not the password"})
    unknown = call(anon, "POST", "/auth/login", json={"login": "nobody-" + uuid.uuid4().hex + "@example.com",
                                                     "password": "not the password"})
    check("auth", "wrong password and unknown user answer identically (no enumeration)",
          wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json(),
          f"{wrong.status_code}/{unknown.status_code}")
    injected = call(anon, "POST", "/auth/login", json={"login": {"$ne": ""}, "password": {"$ne": ""}})
    check("injection", "NoSQL operator objects in login are rejected (422)", injected.status_code == 422,
          str(injected.status_code))
    no_csrf = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, cookies=a.cookies, timeout=60)
    r = call(no_csrf, "POST", "/projects", json={"name": "no csrf"})
    check("csrf", "unsafe request without the CSRF token is refused", r.status_code in (401, 403), str(r.status_code))
    evil = httpx.Client(base_url=API, headers={"Origin": "https://evil.example", "X-CSRF-Token": a.headers["X-CSRF-Token"]},
                        cookies=a.cookies, timeout=60)
    r = call(evil, "POST", "/projects", json={"name": "foreign origin"})
    check("csrf", "unsafe request from a foreign Origin is refused", r.status_code in (401, 403), str(r.status_code))

    # --- projects ------------------------------------------------------------------
    xss = '<img src=x onerror="alert(1)">Launch'
    p1 = call(a, "POST", "/projects", json={"name": xss}).json()
    p2 = call(a, "POST", "/projects", json={"name": "Audit beta"}).json()
    check("projects", "markup in a name is stored literally, never interpreted", p1.get("name") == xss)
    r = call(a, "POST", "/projects", json={"name": "x", "owner": "someone-else"})
    check("validation", "server-controlled fields in a body are rejected (422)", r.status_code == 422, str(r.status_code))
    r = call(a, "POST", "/projects", json={"name": "   "})
    check("validation", "blank project name is rejected (422)", r.status_code == 422, str(r.status_code))
    found = call(a, "GET", "/projects", params={"q": "beta"}).json()["items"]
    check("projects", "search filters by name", [p["project_id"] for p in found] == [p2["project_id"]])
    regex = call(a, "GET", "/projects", params={"q": ".*"}).json()["items"]
    check("injection", "search text is a literal, not a regex", regex == [], f"{len(regex)} hits")
    page = call(a, "GET", "/projects", params={"limit": 1}).json()
    nxt = call(a, "GET", "/projects", params={"limit": 1, "cursor": page.get("next_cursor")}).json() if page.get("next_cursor") else {"items": []}
    check("projects", "pagination returns distinct pages", page.get("next_cursor") and nxt["items"] and
          nxt["items"][0]["project_id"] != page["items"][0]["project_id"])
    r = call(a, "GET", "/projects", params={"cursor": "not-a-cursor"})
    check("validation", "malformed cursor is a 400, not a 500", r.status_code == 400, str(r.status_code))
    upd = call(a, "PATCH", f"/projects/{p2['project_id']}", json={"revision": p2["revision"], "name": "Audit gamma"})
    stale = call(a, "PATCH", f"/projects/{p2['project_id']}", json={"revision": p2["revision"], "name": "lost update"})
    check("concurrency", "a stale revision cannot overwrite a newer edit (409)",
          upd.status_code == 200 and stale.status_code == 409, f"{upd.status_code}/{stale.status_code}")
    arch = call(a, "POST", f"/projects/{p2['project_id']}/archive", json={"revision": upd.json()["revision"]})
    active = [p["project_id"] for p in call(a, "GET", "/projects").json()["items"]]
    rest = call(a, "POST", f"/projects/{p2['project_id']}/restore", json={"revision": arch.json()["revision"]})
    check("projects", "archive hides a project; restore brings it back",
          arch.status_code == 200 and p2["project_id"] not in active and rest.status_code == 200)

    # --- cross-tenant isolation --------------------------------------------------------
    for method, url, body in [("GET", f"/projects/{p1['project_id']}", None),
                              ("PATCH", f"/projects/{p1['project_id']}", {"revision": 1, "name": "stolen"}),
                              ("POST", f"/projects/{p1['project_id']}/archive", {"revision": 1}),
                              ("GET", f"/projects/{p1['project_id']}/documents", None),
                              ("GET", f"/projects/{p1['project_id']}/videos", None),
                              ("POST", f"/projects/{p1['project_id']}/reports", None)]:
        r = call(b, method, url, json=body) if body is not None else call(b, method, url)
        check("isolation", f"another user's {method} {url.split('/')[-1] or 'project'} is 404", r.status_code == 404,
              str(r.status_code))
    check("isolation", "another user's project never appears in a list",
          p1["project_id"] not in [p["project_id"] for p in call(b, "GET", "/projects").json()["items"]])

    # --- policies --------------------------------------------------------------------
    pol = call(a, "POST", "/policies", json={"name": "Audit policy"}).json()
    bad = call(a, "PATCH", f"/policies/{pol['policy_id']}", json={"revision": pol["revision"], "rules": [
        {"kind": "prohibited_visual", "title": "", "category": "x", "severity": "extreme"}]})
    check("validation", "an invalid rule is reported, not stored silently",
          bad.status_code in (200, 422) and (bad.status_code == 422 or bool(bad.json().get("issues"))), str(bad.status_code))
    pol = call(a, "GET", f"/policies/{pol['policy_id']}").json()
    rule = {"kind": "prohibited_visual", "title": "No rival cans", "description": "Rival cans.",
            "category": "competitor_branding", "severity": "high"}
    pol = call(a, "PATCH", f"/policies/{pol['policy_id']}", json={"revision": pol["revision"], "rules": [rule]}).json()
    pub = call(a, "POST", f"/policies/{pol['policy_id']}/publish", json={"revision": pol["revision"]}).json()
    draft = call(a, "PATCH", f"/policies/{pol['policy_id']}", json={"revision": pub["revision"],
                                                                   "rules": [{**rule, "title": "Changed draft"}]})
    v1 = call(a, "GET", f"/policies/{pol['policy_id']}/versions/1").json()
    check("policies", "a published version is immutable when the draft changes",
          draft.status_code == 200 and v1.get("rules", [{}])[0].get("title") == "No rival cans")
    check("isolation", "another user's policy is 404", call(b, "GET", f"/policies/{pol['policy_id']}").status_code == 404)

    # --- documents -------------------------------------------------------------------
    r = call(a, "POST", f"/projects/{p1['project_id']}/documents",
             files={"file": ("run.exe", b"MZ\x90\x00not a pdf", "application/octet-stream")})
    check("uploads", "a non-PDF document is refused (415/422)", r.status_code in (415, 422), str(r.status_code))
    r = call(a, "POST", f"/projects/{p1['project_id']}/documents",
             files={"file": ("broken.pdf", b"%PDF-1.7\nthis is not a real pdf", "application/pdf")})
    state = None
    if r.status_code == 201:
        doc = r.json()
        for _ in range(30):
            state = call(a, "GET", f"/projects/{p1['project_id']}/documents/{doc['document_id']}").json()["state"]
            if state in ("indexed", "failed"):
                break
            time.sleep(2)
    check("uploads", "a malformed PDF ends 'failed' with no crash", r.status_code in (415, 422) or state == "failed",
          f"{r.status_code}/{state}")
    r = call(b, "GET", f"/projects/{p1['project_id']}/knowledge/search", params={"q": "rival"})
    check("isolation", "another user's knowledge search is 404", r.status_code == 404, str(r.status_code))

    # --- videos and media ---------------------------------------------------------------
    r = call(a, "POST", f"/projects/{p1['project_id']}/videos", json={"filename": "x.exe", "size_bytes": 100})
    check("uploads", "a disallowed extension is refused", r.status_code in (400, 415, 422), str(r.status_code))
    r = call(a, "POST", f"/projects/{p1['project_id']}/videos", json={"filename": "x.mp4", "size_bytes": 10 ** 12})
    check("uploads", "an over-size declaration is refused", r.status_code in (400, 413, 422), str(r.status_code))
    started = call(a, "POST", f"/projects/{p1['project_id']}/videos", json={"filename": "fake.mp4", "size_bytes": 64}).json()
    grant = started["upload"]
    big = httpx.post(grant["url"], data=grant["fields"], files={"file": ("fake.mp4", b"x" * 5000, "video/mp4")}, timeout=60)
    check("uploads", "storage refuses bytes beyond the signed size", big.status_code in (400, 403), str(big.status_code))
    ok = httpx.post(grant["url"], data=grant["fields"], files={"file": ("fake.mp4", b"not a video at all, 64 bytes......"
                                                                       b"..............................", "video/mp4")}, timeout=60)
    vid = started["video"]["video_id"]
    comp = call(a, "POST", f"/videos/{vid}/upload/complete", json={"start_analysis": True})
    final = None
    for _ in range(60):
        final = call(a, "GET", f"/videos/{vid}").json()
        if final["job"]["is_terminal"] or final["upload"]["state"] not in ("pending", "uploading", "complete"):
            break
        time.sleep(3)
    clear = (final or {}).get("job", {}).get("error_summary") or (final or {}).get("upload", {}).get("error") or ""
    check("negative", "a non-video file fails with a clear, safe message",
          ok.status_code in (200, 201, 204) and (comp.status_code >= 400 or (final["job"]["state"] == "failed" and clear)),
          f"complete={comp.status_code} state={final and final['job']['state']} msg={clear[:60]}")
    check("negative", "the failure message leaks no path, bucket or stack trace",
          not any(s in (clear + comp.text) for s in ("Traceback", "/app/", "novaflow-local", "s3://", "botocore")))
    for method, url in [("GET", f"/videos/{vid}"), ("GET", f"/videos/{vid}/findings"), ("POST", f"/videos/{vid}/workflows"),
                        ("POST", f"/videos/{vid}/analysis")]:
        r = call(b, method, url)
        check("isolation", f"another user's {method} {url.split('/')[-1]} is 404", r.status_code == 404, str(r.status_code))
    r = call(b, "GET", "/remediations", params={"video_id": vid})
    check("isolation", "another user cannot list remediations of a foreign video",
          r.status_code == 404 or not r.json().get("remediations"), str(r.status_code))
    for path in ["/uploads/..%2f..%2fetc%2fpasswd", "/uploads/../../etc/passwd", f"/uploads/{vid}.mp4"]:
        r = httpx.get(API + path, timeout=30)
        check("traversal", f"media route refuses {path[:30]} without a valid token", r.status_code in (401, 404), str(r.status_code))
    playback = (final or {}).get("playback_url") or ""
    if "access_token=" in playback:
        token = playback.split("access_token=")[1]
        other = call(b, "POST", "/projects", json={"name": "b"}).json()
        theirs = call(b, "POST", f"/projects/{other['project_id']}/videos", json={"filename": "y.mp4", "size_bytes": 64}).json()
        r = httpx.get(f"{API}/uploads/{theirs['video']['video_id']}.mp4?access_token={token}", timeout=30)
        check("isolation", "a media token for one video cannot fetch another", r.status_code == 404, str(r.status_code))

    # --- headers, CORS, rate limits, sessions -------------------------------------------
    page = httpx.get(WEB + "/", timeout=30)
    csp = page.headers.get("content-security-policy", "")
    check("headers", "pages carry a nonce-based CSP with frame-ancestors",
          "nonce-" in csp and "frame-ancestors" in csp and "unsafe-eval" not in csp, csp[:120])
    check("headers", "pages send nosniff", page.headers.get("x-content-type-options") == "nosniff")
    pre = httpx.options(API + "/projects", headers={"Origin": "https://evil.example",
                                                    "Access-Control-Request-Method": "POST"}, timeout=30)
    check("cors", "a foreign origin gets no CORS grant", "access-control-allow-origin" not in pre.headers or
          pre.headers["access-control-allow-origin"] != "https://evil.example")
    second = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=60)
    r = call(second, "POST", "/auth/login", json={"login": a_email, "password": a_password})
    second.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    new_password = "a changed audit passphrase 2026"
    r = call(a, "POST", "/auth/password", json={"current_password": a_password, "new_password": new_password})
    if r.status_code == 200:
        a.headers["X-CSRF-Token"] = r.json().get("csrf_token", a.headers["X-CSRF-Token"])
    check("sessions", "changing the password ends the other sessions",
          r.status_code == 200 and call(second, "GET", "/auth/me").status_code == 401, str(r.status_code))
    check("sessions", "the session that changed it stays signed in", call(a, "GET", "/auth/me").status_code == 200)
    out = call(a, "POST", "/auth/logout")
    check("sessions", "logout ends the session", out.status_code == 204 and call(a, "GET", "/auth/me").status_code == 401)
    statuses = [anon.post("/auth/login", json={"login": a_email, "password": "wrong"}).status_code for _ in range(8)]
    check("rate-limit", "repeated failed logins are throttled (429)", 429 in statuses, str(statuses))

    # --- health ---------------------------------------------------------------------------
    check("health", "liveness 200", httpx.get(API + "/health/live", timeout=10).status_code == 200)
    ready = httpx.get(API + "/health/ready", timeout=10)
    check("health", "readiness 200 with every check ok", ready.status_code == 200 and all(
        c["ok"] for c in ready.json()["checks"]))
    workers = httpx.get(API + "/health/worker", timeout=10).json()
    check("health", "at least one live worker", workers.get("live_workers", 0) >= 1, json.dumps(workers)[:120])

    failed = [r for r in RESULTS if not r["pass"]]
    print(json.dumps({"checks": len(RESULTS), "passed": len(RESULTS) - len(failed),
                      "failed": [f"{r['area']}: {r['check']}" for r in failed]}, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
