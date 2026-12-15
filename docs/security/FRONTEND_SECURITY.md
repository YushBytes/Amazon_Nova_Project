# Frontend security

Status: upgrade Phase 1, verified 2026-12-14 against a production build;
CSP and session handling updated in upgrade Phase 2 (§2, §2a). Scope:
the Next.js frontend in `frontend/`. Backend security is
`docs/SECURITY_AUDIT.md` and `docs/SECURITY_OPERATIONS.md`.

## 1. What the browser receives

| Control | Value | Verified by |
| :-- | :-- | :-- |
| Content-Security-Policy | per response (§2): `default-src 'self'; script-src 'self' 'nonce-…' 'strict-dynamic'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self' <backend origin>; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'` | `e2e/status.spec.ts` "sends the security headers" |
| CSP violations at runtime | **none** on `/` and `/status` | Every browser test fails on any `securitypolicyviolation` event (`e2e/fixtures.ts`); proven by re-introducing the Zod `eval` probe, which failed the suite with `script-src blocked eval` |
| `X-Frame-Options` | `DENY` | e2e |
| `X-Content-Type-Options` | `nosniff` | e2e |
| `Referrer-Policy` | `strict-origin-when-cross-origin` (future media URLs carry tokens; a full URL never leaves the origin) | e2e |
| `Permissions-Policy` | camera, microphone, geolocation, payment disabled | curl |
| `Cross-Origin-Opener-Policy` | `same-origin` | curl |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` (production builds only) | curl |
| `X-Powered-By` | absent | e2e |

Headers are set by `next.config.ts` (and the CSP by `proxy.ts`), therefore by the Next.js server. A CDN
or static host in front of it would need the same headers configured there
(Phase 12).

## 2. Nonce-based CSP (upgrade Phase 2)

`proxy.ts` (Next.js 16's request proxy) generates 128 random bits per HTML
response and sends `script-src 'self' 'nonce-<n>' 'strict-dynamic'`
(`lib/security/csp.ts`); Next.js reads the nonce from the request header and
stamps it on its own scripts. `'unsafe-inline'` and (in production)
`'unsafe-eval'` are gone from `script-src`.

- **Rendering:** a nonce must differ per response, so the root layout calls
  `connection()` and **every page renders per request** (none prerendered).
  Measured cost: 10-12 ms server time locally; Lighthouse scores did not drop
  (`docs/architecture/PERFORMANCE.md`). Partial Prerendering is incompatible
  and not used.
- **Caching:** HTML is `private, no-store`; a CDN must not cache it (Phase 12).
  `_next/static`, `_next/image` and the icon are outside the proxy matcher, so
  static assets keep their long-lived caching. Router prefetches are skipped.
- **Remaining exception - `style-src 'unsafe-inline'`.** Radix and Next.js set
  inline `style` attributes (positioning, transitions), which a nonce cannot
  authorize. Injected CSS cannot run script; the residual risk is UI redress
  inside our own origin, which `frame-ancestors 'none'` and the absence of user
  HTML rendering keep small.
- **Verified in a real browser** (`e2e/status.spec.ts`): four responses carry
  four different nonces; every Next.js `<script>` carries the response's nonce;
  an injected `<img onerror>` handler does not run and raises a `script-src`
  violation; no page logs any other CSP violation.

## 2a. Sessions in the browser (Phase 2)

- The session is an HttpOnly cookie on the API origin; JavaScript never sees
  it. Requests use `credentials: "include"`.
- The CSRF token is held in a module variable only (`lib/api/csrf.ts`): never
  in localStorage, sessionStorage, a readable cookie or a URL. Browser test:
  storage and `document.cookie` are empty while signed in.
- Server state uses TanStack Query keyed `["user", <account id>, ...]`.
  Sign-out and a 401 cancel those queries (aborting their requests) and remove
  them; a new sign-in clears everything except the session entry. A late
  response from the previous account can only land under that account's key,
  which nothing reads. Unit-tested, and a browser test watches the page while
  account B signs in after A and asserts A's project name never appears.
- After sign-in the browser goes only to an allow-listed in-app path
  (`lib/navigation/safe-next.ts`), never to `//host`, `/\host`, encoded or
  `javascript:` targets.
- Route guards are presentation only; the API authorizes every request.
  Project pages are client-rendered after the API answers, so no project name
  reaches HTML or `<title>` for someone the API refused.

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
- **Requests**: credentials included (session cookie), CSRF header on
  mutations only, never retried automatically when they change data, no
  request URL in any error message (unit-tested).
