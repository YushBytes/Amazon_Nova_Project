# Frontend security

Status: upgrade Phase 1, verified 2026-12-14 against a production build. Scope:
the Next.js frontend in `frontend/`. Backend security is
`docs/SECURITY_AUDIT.md` and `docs/SECURITY_OPERATIONS.md`.

## 1. What the browser receives

| Control | Value | Verified by |
| :-- | :-- | :-- |
| Content-Security-Policy | `default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self' <backend origin>; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'` | `e2e/status.spec.ts` "sends the security headers" |
| CSP violations at runtime | **none** on `/` and `/status` | Every browser test fails on any `securitypolicyviolation` event (`e2e/fixtures.ts`); proven by re-introducing the Zod `eval` probe, which failed the suite with `script-src blocked eval` |
| `X-Frame-Options` | `DENY` | e2e |
| `X-Content-Type-Options` | `nosniff` | e2e |
| `Referrer-Policy` | `strict-origin-when-cross-origin` (future media URLs carry tokens; a full URL never leaves the origin) | e2e |
| `Permissions-Policy` | camera, microphone, geolocation, payment disabled | curl |
| `Cross-Origin-Opener-Policy` | `same-origin` | curl |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` (production builds only) | curl |
| `X-Powered-By` | absent | e2e |

Headers are set by `next.config.ts` and therefore by the Next.js server. A CDN
or static host in front of it would need the same headers configured there
(Phase 12).

## 2. Known limitation — inline scripts (`script-src 'unsafe-inline'`)

**Why it is there.** Every Phase 1 page is statically prerendered. The App
Router inlines its bootstrap and React Server Component payload as inline
`<script>` elements in that static HTML. A nonce cannot be used, because a
nonce must be unique per response and static HTML is identical for everyone;
without `'unsafe-inline'` the pages do not hydrate.

**What it costs.** If an attacker could inject markup into a page, an inline
script would run. Today the exposure is small: the pages render no user
input, no third-party script is loaded, and `object-src`, `base-uri`,
`form-action` and `frame-ancestors` are all locked down.

**Planned reassessment — upgrade Phase 2.** Phase 2 introduces authentication
and user data, which makes pages dynamic and raises the stakes. Before it
ships, replace `'unsafe-inline'` with a **per-request nonce** generated in
Next.js middleware (`proxy.ts`) and `'strict-dynamic'`, accepting that the
affected routes render dynamically. The marker in `next.config.ts` is the
`shortcut:` comment above the `script-src` line.

## 3. Configuration

- The only build-time variable is `NEXT_PUBLIC_API_URL`, a **public** origin.
  It is compiled into the bundle and the CSP.
- `lib/config/env.ts` refuses, with a clear message, a production build or
  start where it is missing, not http(s), has a path/query/hash, or contains
  credentials — and the message never echoes the value. Verified by building
  with each bad value (2026-12-14) and by `lib/config/env.test.ts`.
- Development falls back to `http://localhost:8000`; production never does.

## 4. What the shipped JavaScript contains

A scan of `.next/static` (2026-12-14) found **zero** matches for AWS access
keys, private keys, JWTs, `JWT_SECRET`, `AWS_SECRET`, `MONGODB_URL`, MongoDB
connection strings, Anthropic and GitHub tokens, `S3_BUCKET` and assigned
passwords. The only environment value present is `NEXT_PUBLIC_API_URL`.

## 5. What the status page shows

Only what the backend's **unauthenticated** health endpoints already return:
the API origin, its execution mode (`inline`/`worker`), the readiness checks
by name with fixed detail phrases, and job counts per state. No ids, owners,
bucket names, connection strings or exception text — the backend guarantees
that, and the frontend renders nothing else. AWS services are explicitly
labelled "not probed".

## 6. Other controls

- **Development showcase** (`/dev/components`) calls `notFound()` in
  production builds: 404, verified by e2e.
- **Illustrative content**: the landing viewer is labelled "Illustrative ·
  review" and "Finding · illustrative" in visible text (e2e asserts both).
- **External links** open with `rel="noopener noreferrer"` (unit + e2e).
- **Fonts** are self-hosted at build time; the browser makes no third-party
  request.
- **Dependencies**: `npm audit` and `npm audit --omit=dev` report 0
  vulnerabilities; the shipped-tree audit is a blocking CI gate.
- **Requests**: GET only, no credentials, no cookies, no request URL in any
  error message (unit-tested).
