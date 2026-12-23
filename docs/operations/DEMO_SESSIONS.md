# Demo sessions and the portfolio page (ADR 0029)

## What exists

| Piece | Where | Status |
| :-- | :-- | :-- |
| Isolated, production-mode demo stack behind one origin | `compose.demo.yaml`, `infra/demo/Caddyfile` | verified locally through the proxy |
| Session control (local, remote, status, stop) | `scripts/demo_session.py` | local mode verified; **remote mode never run** |
| Proxy security probe | `scripts/audit_demo_proxy.py` | 28/28 locally |
| Portfolio page | `site/` | previewed locally, not published |
| Pages workflow | `.github/workflows/pages.yml` | manual only; needs Pages enabled |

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
5. **Reviewer access:** they open the link, enter their email and the
   one-time PIN Cloudflare sends, then sign up or sign in to NovaFlow in the
   isolated demo database.
6. **The session ends** at the time limit (maximum 8 h), on Ctrl+C, if the
   tunnel exits, or on `stop`. The tunnel always closes first.

**Emergency stop**, from any terminal:

```powershell
python scripts/demo_session.py stop
```

This kills the recorded tunnel process, then stops the stack. If in doubt,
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
  console checks.
- **Regenerate the media** from the demo stack:
  `node frontend/scripts/record-walkthrough.mjs …`. Use only synthetic
  project footage; the real-v1 photographs are never published.
- **To publish** (owner decision):
  1. Settings → Pages → Source: **GitHub Actions**.
  2. Actions → **Portfolio page** → Run workflow.
  3. The page goes to `https://yushbytes.github.io/Amazon_Nova_Project/`.
- The page states availability by hand ("offline between scheduled
  sessions"). Update it if that changes; it is not a live health check.
