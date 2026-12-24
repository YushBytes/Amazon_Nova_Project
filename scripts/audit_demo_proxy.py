"""Security checks specific to the demo profile's reverse proxy (ADR 0029).

    python scripts/demo_session.py local
    python scripts/audit_demo_proxy.py [--base http://localhost:8080]

Complements scripts/audit_api.py (run it with NOVAFLOW_API_BASE=<base>/api
and NOVAFLOW_WEB_ORIGIN=<base>). Uses fresh, isolated demo accounts. Exit 1
on any failure. Local stack only.
"""

from __future__ import annotations

import argparse
import json
import uuid

import httpx

import _localhost_cookies

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail and not ok else ""))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:8080")
    parser.add_argument("--main-account", default="journey-b92f7e4a@example.com",
                        help="an account that exists ONLY on the main stack")
    base = parser.parse_args().base.rstrip("/")
    _localhost_cookies.allow_for(base)
    api = base + "/api"

    c = httpx.Client(base_url=api, headers={"Origin": base}, timeout=60)
    email = f"proxy-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/auth/signup", json={"email": email, "password": "a proxy audit passphrase",
                                     "display_name": "Proxy audit",
                                     **_localhost_cookies.invitation(api, email)})
    check("sign-up through the proxy", r.status_code == 201, str(r.status_code))
    cookie = r.headers.get("set-cookie", "")
    check("session cookie is Secure", "secure" in cookie.lower())
    check("session cookie is HttpOnly and SameSite=Strict",
          "httponly" in cookie.lower() and "samesite=strict" in cookie.lower())
    check("session cookie is host-only (no Domain)", "domain=" not in cookie.lower())
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    check("the session works on the same origin", c.get("/auth/me").status_code == 200)

    # Origin isolation from the main stack (http://localhost:3000).
    r = httpx.post(api + "/projects", json={"name": "x"}, cookies=c.cookies,
                   headers={"Origin": "http://localhost:3000", "X-CSRF-Token": c.headers["X-CSRF-Token"]})
    check("the main stack's origin is refused", r.status_code == 403, str(r.status_code))
    # Data isolation, asked of the demo database itself (a login probe could be
    # rate-limited locally, where every client shares the proxy's address).
    import demo_session

    query = ("const u=db.users.countDocuments({$or:[{email:%s},{username:%s}]}); "
             "print(u, db.users.countDocuments({}), db.videos.countDocuments({}))") % (
        json.dumps(parser.parse_args().main_account), json.dumps(parser.parse_args().main_account))
    out = demo_session.compose("exec", "-T", "mongo", "mongosh", "--quiet", "novaflow", "--eval", query,
                               capture=True).stdout.split()
    check("a main-stack account does not exist in the demo database (data isolation)",
          out[:1] == ["0"], " ".join(out))

    # Upload limits: 90 MiB in the demo profile.
    project = c.post("/projects", json={"name": "Proxy audit"}).json()
    over = c.post(f"/projects/{project['project_id']}/videos",
                  json={"filename": "big.mp4", "size_bytes": 90 * 1024 * 1024 + 1})
    check("a declaration over 90 MiB is refused", over.status_code in (400, 413, 422), str(over.status_code))
    ok = c.post(f"/projects/{project['project_id']}/videos", json={"filename": "ok.mp4", "size_bytes": 1024})
    grant = ok.json()["upload"]
    check("the presigned upload targets this same origin", grant["url"].startswith(base + "/"), grant["url"])
    big = httpx.post(grant["url"], data=grant["fields"],
                     files={"file": ("ok.mp4", b"x" * 4096, "video/mp4")}, timeout=60)
    check("the store refuses bytes beyond the signed size (through the proxy)", big.status_code in (400, 403),
          str(big.status_code))
    huge = httpx.post(grant["url"], content=b"x" * (92 * 1024 * 1024),
                      headers={"Content-Type": "application/octet-stream"}, timeout=120)
    check("the proxy caps an upload body above 91 MiB", huge.status_code == 413, str(huge.status_code))
    tampered = dict(grant["fields"], key=grant["fields"]["key"] + "-other")
    t = httpx.post(grant["url"], data=tampered, files={"file": ("ok.mp4", b"x" * 1024, "video/mp4")}, timeout=60)
    check("a tampered upload key is refused (signature still enforced)", t.status_code in (400, 403), str(t.status_code))

    # Nothing but presigned POST reaches the store.
    for method, path in [("GET", "/novaflow-local"), ("GET", "/novaflow-local/"),
                         ("GET", "/novaflow-local/" + grant["fields"]["key"]), ("PUT", "/novaflow-local/x"),
                         ("DELETE", "/novaflow-local/x"), ("GET", "/novaflow-local?list-type=2")]:
        r = httpx.request(method, base + path, timeout=30)
        check(f"storage {method} {path[:30]} is not routed", r.status_code == 404, str(r.status_code))
    for path in ["/api/docs", "/api/openapi.json", "/api/../api/health/live", "/admin", "/:27017"]:
        r = httpx.get(base + path, timeout=30)
        check(f"{path} exposes nothing", r.status_code in (404, 400) or (path.endswith("live") and r.status_code == 200),
              str(r.status_code))

    # A spoofed X-Forwarded-For must not mint fresh rate-limit buckets. 11
    # attempts: fixed one-minute windows can allow 5 + 5 across a boundary
    # (ADR 0017), so 10 could pass legitimately; 11 cannot.
    statuses = [httpx.post(api + "/auth/login", headers={"Origin": base, "X-Forwarded-For": f"203.0.113.{i}"},
                           json={"login": email, "password": "wrong"}).status_code for i in range(11)]
    check("spoofed X-Forwarded-For does not evade rate limiting", 429 in statuses, str(statuses))

    # Headers set by the proxy.
    page = httpx.get(base + "/", timeout=30)
    h = page.headers
    check("no Server header", "server" not in h, h.get("server", ""))
    check("Referrer-Policy no-referrer (media tokens stay private)", h.get("referrer-policy") == "no-referrer",
          h.get("referrer-policy", ""))
    check("HSTS set for the HTTPS tunnel", "max-age" in h.get("strict-transport-security", ""))
    check("nonce CSP present, connect-src limited to self", "nonce-" in h.get("content-security-policy", "")
          and "connect-src 'self'" in h.get("content-security-policy", ""))

    failed = [name for name, ok, _ in RESULTS if not ok]
    print(json.dumps({"checks": len(RESULTS), "passed": len(RESULTS) - len(failed), "failed": failed}, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
