# ADR 0029: Remote demo profile (same-origin proxy, self-hosted storage in production)

- Status: **Accepted** (owner approved the hybrid architecture, 2026-12-23;
  remote exposure itself awaits a separate authorization).

## Context

The owner wants recruiters and companies to use the real application, with
real local AI, at $0. `docs/operations/FINAL_DEPLOYMENT_ARCHITECTURE.md`
chose scheduled sessions from the owner's machine, reached through a
Cloudflare Quick Tunnel. Its documented `--allowed-mail` flag requires an
emailed one-time PIN. Four facts shaped the design:

1. The session cookie is `SameSite=Strict` and host-only, and the API's
   Origin guard compares an exact allow-list. The browser must therefore see
   **one origin** for the pages, the API and uploads.
2. API routes such as `/projects` collide with page routes, so the API needs
   a path prefix. The frontend accepted only an absolute origin.
3. A Quick Tunnel's hostname changes every run, so build-time origins
   cannot name it.
4. Production mode refused any custom S3 endpoint, so a public session would
   otherwise have run with development defaults.

## Decision

1. **`compose.demo.yaml`** is an overlay on `compose.yaml`:
   - its own Compose project (`novaflow-demo`), volumes and secrets
     (`.env.demo`, from `init_local_env.py --env-file`);
   - `NOVAFLOW_ENV=production`;
   - only a Caddy proxy is published, on `127.0.0.1:8080`;
   - bounded work: one active job per account, 3 queued, clips up to 30 s;
   - **90 MiB uploads**, below the tunnel's 100 MB body limit. Normal local
     use keeps 100 MiB.
2. **Caddy** (`infra/demo/Caddyfile`, pinned by digest, admin off, read-only,
   no capabilities):
   - `/api/*` goes to the API, prefix stripped, with a 12 MiB body cap;
   - `POST /novaflow-local` goes to SeaweedFS (presigned POST only, 91 MiB
     cap);
   - everything else goes to the frontend;
   - every other storage path returns 404, and MongoDB, Ollama and the
     worker are never routed;
   - security headers: no `Server`, `Referrer-Policy: no-referrer` (media
     tokens live in URLs), nosniff, DENY framing, HSTS.
3. **Client address:** Caddy *replaces* `X-Forwarded-For` with
   Cloudflare's `Cf-Connecting-Ip`, which clients cannot set through
   Cloudflare, and the API trusts exactly one hop (`TRUSTED_PROXY_COUNT=1`).
   Locally the header is empty and the API uses the proxy's address, so all
   local clients share one rate-limit bucket. That is conservative.
4. **Frontend:** `NEXT_PUBLIC_API_URL` also accepts a same-origin path
   (`/api`), and `NEXT_PUBLIC_UPLOAD_ORIGIN` accepts `same-origin`. The CSP
   becomes `connect-src 'self'`. The absolute form is unchanged.
5. **Backend:** `SELF_HOSTED_STORAGE=true` is an explicit production opt-in
   for an S3-compatible store:
   - the server-side endpoint must be a private or internal host;
   - the browser-facing endpoint must be `https`, or loopback for local
     verification;
   - presigned POST policies (exact key, content type, signed size), SSE and
     conditional copies are unchanged.
   Off by default, so production still talks only to Amazon S3. `API_URL`
   is `/api`, so media links are relative and work under any hostname.
6. **`scripts/demo_session.py`** is the only way to run the profile:
   - `local` serves it on loopback only.
   - `start` refuses unless all of these hold: `--confirm-public`; exact
     `--allow-email` addresses (no wildcards); `cloudflared` at version
     2026.9.2 or later **and** a help text that lists `--allowed-mail`; a
     passing production preflight; and nothing published beyond the loopback
     proxy.
   - After the tunnel starts, it proves an anonymous request does not reach
     the app, or kills the tunnel.
   - It then pins the Origin guard, CORS and the upload endpoint to the
     tunnel's origin.
   - Every exit path stops the tunnel first, then the stack: the time limit
     (8 h maximum), Ctrl+C, the tunnel dying, or `stop`.

## Consequences

- Two independent gates protect a remote session: Cloudflare's email PIN,
  then NovaFlow's own account sign-in. Neither is relaxed for the demo.
- The demo cannot see the owner's main accounts, projects or media.
- A Quick Tunnel is "for testing and development", has no uptime guarantee
  and gets a new hostname per session. Acceptable for scheduled sessions; a
  stable URL would need a domain and a named tunnel with Cloudflare Access.
- Verified locally through the proxy. A remote session has **not** been
  run: `cloudflared` is not installed on the host, and exposure awaits the
  owner's authorization.
