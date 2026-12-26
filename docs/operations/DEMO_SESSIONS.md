# Demo sessions and the portfolio page (ADR 0029)

## What exists

| Piece | Where | Status |
| :-- | :-- | :-- |
| Isolated, production-mode demo stack behind one origin | `compose.demo.yaml`, `infra/demo/Caddyfile` | verified locally through the proxy |
| Session control (local, remote, status, stop) | `scripts/demo_session.py` | local mode verified; **remote mode never run** |
| Proxy security probe | `scripts/audit_demo_proxy.py` | 28/28 locally |
| Portfolio page | `site/` | **published**: <https://yushbytes.github.io/Amazon_Nova_Project/> |
| Pages workflow | `.github/workflows/pages.yml` | manual only; run it after `site/` changes |

## Prerequisites

1. Docker, Ollama with `qwen3.5:4b`, and the main `.env` (its
   `NOVAFLOW_MODELS_DIR` path is reused for the optional image model).
2. For remote sessions only, `cloudflared` **2026.9.2 or later**, installed
   from Cloudflare's official package:
   ```powershell
   winget install --id Cloudflare.cloudflared
   cloudflared --version
   ```
   The session script refuses to run without it, and refuses any build whose
   help text does not list `--allowed-mail`.
3. **Before the first remote session:** finish the credential actions in
   [OWNER_CREDENTIAL_ACTIONS.md](OWNER_CREDENTIAL_ACTIONS.md), and keep the
   laptop awake and plugged in. Sleep ends a session's usefulness (D-008).

## Local review (nothing leaves the machine)

```powershell
python scripts/demo_session.py local            # http://localhost:8080
python scripts/demo_session.py local --minutes 30   # ends on its own
python scripts/demo_session.py status
python scripts/demo_session.py stop             # keep demo data
python scripts/demo_session.py stop --wipe      # delete demo data and accounts
```

The first run generates `.env.demo` (separate secrets, never printed, git-ignored).

## A remote session

```powershell
python scripts/demo_session.py start --confirm-public --hours 2 --fresh `
    --allow-email reviewer@company.com --allow-email you@example.com
```

1. The script checks `cloudflared`, runs the production preflight, starts
   the stack and confirms only `127.0.0.1:8080` is published.
2. It starts a Quick Tunnel with `--allowed-mail` for exactly those
   addresses.
3. It checks from outside that an anonymous request is **stopped by the
   email gate**. If the app answers instead, the tunnel is killed and the
   session refused.
4. It pins the Origin guard, CORS and upload endpoint to the tunnel's
   `https://…trycloudflare.com` origin, then prints it. Send that link to
   the reviewers.
5. **Reviewer access:** the script prints one invitation link per address.
   Send each privately. The reviewer opens it, enters their email and the
   one-time PIN Cloudflare sends, then creates the single account that link
   allows, in the isolated demo database. Sessions end after 60 idle minutes
   or 8 hours.
6. **The session ends** at the time limit (maximum 8 h), on Ctrl+C, if the
   tunnel exits, or on `stop`. The tunnel always closes first.

**Emergency stop**, from any terminal:

```powershell
python scripts/demo_session.py stop
```

**Another person, or a lost password**, while a session runs:

```powershell
python scripts/demo_session.py invite  person@example.com
python scripts/demo_session.py recover person@example.com
```

A person added this way must also be on the tunnel's `--allow-email` list,
which only a new session can change.

The emergency stop kills the recorded tunnel process, then stops the stack. If in doubt,
also run `taskkill /IM cloudflared.exe /F`.

Use `--fresh` to start from an empty demo database, and `stop --wipe` to
delete demo data afterwards. The main stack (`docker compose`, project
`novaflow`) is never touched.

## Verifying the profile

```powershell
python scripts/demo_session.py local
$env:NOVAFLOW_API_BASE="http://localhost:8080/api"; $env:NOVAFLOW_WEB_ORIGIN="http://localhost:8080"
python scripts/audit_api.py            # 52 functional and security checks
python scripts/audit_demo_proxy.py     # 28 proxy-specific checks
python scripts/local_ai_journey.py     # real AI: analysis, RAG, workflow, correction, verification, report
# recovery: point Compose at the demo project, then run the smoke test
$env:COMPOSE_PROJECT_NAME="novaflow-demo"; $env:COMPOSE_FILE="compose.yaml;compose.demo.yaml"; $env:COMPOSE_ENV_FILES=".env.demo"
python scripts/compose_smoke.py
```

Scripted clients use `scripts/_localhost_cookies.py`, so they send the
Secure session cookie to `http://localhost` the way browsers do (loopback
only).

## Portfolio page

- **Preview:** `python -m http.server 8090 --bind 127.0.0.1 -d site`, then
  <http://127.0.0.1:8090>.
- **Browser checks:** `node frontend/scripts/check-site.mjs http://127.0.0.1:8090 <out>`
  runs axe (WCAG 2.2 AA), forced colours, 200% zoom, image decoding and
  console checks. `node frontend/scripts/check-try.mjs URL OUT` walks the "Try
  me" page; its server must support byte ranges, which `http.server` does not.
- **"Try me" data:** `site/media/try/` holds one advert and its two corrected
  versions, exported through the demo's own API. Never edit `run.json` by hand.
- **Regenerate the media** from the demo stack: `python scripts/demo_advert.py
  demo.json`, then in `frontend/`, `node scripts/record-walkthrough.mjs
  ../demo.json OUT`. It clicks through the real app with real local models and
  labels every time cut. Only synthetic project footage is used; the real-v1
  photographs are never published.
- **To publish a change** (Pages is enabled since 2026-12-26):
  1. Push it, then Actions → **Portfolio page** → Run workflow.
  2. The page goes to `https://yushbytes.github.io/Amazon_Nova_Project/`.
- The page states by hand that the full app is not hosted. Update it if that
  changes; it is not a live health check.

## Verification record (2026-12-23)

**Local reverse-proxy verification**, on this host, through
`http://localhost:8080`, in production mode. **No remote session has been
run.** `cloudflared` 2026.12.2 was installed later (2026-12-26); exposure awaits
the owner's authorization. Everything below is local-only evidence.

| Check | Result |
| :-- | :-- |
| Production preflight of the demo configuration | 77 settings, 0 refused |
| Published ports | only `127.0.0.1:8080` (proxy); every other service internal |
| `scripts/audit_api.py` through the proxy | **52/52** |
| `scripts/audit_demo_proxy.py` | **28/28**: Secure, HttpOnly, SameSite=Strict, host-only cookie; main-stack origin refused; main-stack account absent from the demo DB; 90 MiB declaration refused; store refuses over-size bytes and a tampered key through the proxy; proxy caps a 92 MiB body (413); storage GET/PUT/DELETE/list not routed; API docs 404; spoofed `X-Forwarded-For` still rate-limited; no `Server` header; `Referrer-Policy: no-referrer`; HSTS; nonce CSP with `connect-src 'self'` |
| `scripts/local_ai_journey.py` through the proxy | **PASS**: sign-up, project, policy published and pinned, guideline indexed (hybrid retrieval, bge-small), upload, qwen3.5:4b analysis (4 frames / 4 findings in 127 s, OCR "NORTHWIND COLA"), workflow planned by the local model with one human approval, tracked blur correction approved and built, re-analysis **verified** (target resolved, policy passed, other findings reported honestly), report snapshot |
| UI crawl (Edge, 390/820/1366/1920 px, 15 routes) | 60 visits, **0 problems**; desktop loads 49-136 ms |
| Accessibility (`a11y-manual-checks.mjs`) | no focus stop without a visible indicator; no horizontal overflow under 320 px reflow, forced colours (emulated) or text spacing |
| Session expiry (`local --minutes 1`) | ended at the limit; every demo container stopped; proxy unreachable; state file removed |
| `stop --wipe` | removed only `novaflow-demo_*` volumes; main stack and its volumes untouched |
| Worker recovery (`compose_smoke.py` on the demo project) | **PASS**: worker SIGKILLed mid-analysis, job reclaimed and completed on attempt 2; account, project, video, result and media bytes intact after restarting mongo, s3, api, worker and frontend (range and full reads). One earlier run failed in the script, not the product: the first upload into a freshly wiped store exceeded httpx's 5 s default while the store allocated its first volume, so the script now allows 120 s |
| Portfolio page (`check-site.mjs`) | axe WCAG 2.2 AA: 0 violations at desktop, mobile and forced colours; no overflow at 200% text; every image decodes; no CSP violation |

**Local limitation, found in testing:** without the tunnel, every local
client reaches the API from the proxy's one address. After the probes'
deliberate failed sign-ins, the shared login budget ran out (429 for every
local client). That is conservative, and correct. In a remote session each
visitor is identified by Cloudflare's `Cf-Connecting-Ip`. `stop --wipe`
resets the counters, since they live in the demo database.

**Not verified:**
- a real tunnel, including the email PIN, the 100 MB edge limit and the
  `Cf-Connecting-Ip` behaviour;
- genuine Windows High Contrast and a screen reader (manual);
- GitHub Pages publication.
