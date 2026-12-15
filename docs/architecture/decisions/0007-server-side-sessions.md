# ADR 0007 — Browser sessions: opaque server-side sessions in an HttpOnly cookie

- Status: **Accepted** (owner, Phase 2 Checkpoint A, 2026-12-14; decisions D2, D3).
- Supersedes the bearer-JWT session described in docs/SECURITY_AUDIT.md (Phase 3).
- Detail: `docs/security/AUTHENTICATION.md`; threats: `docs/security/THREAT_MODEL.md`.

## Context

Until upgrade Phase 2 a browser held a 24-hour HS256 JWT in script-readable
storage and sent it as `Authorization: Bearer`. It could not be revoked
(logout was client-side only), a stolen token stayed valid until expiry, and
python-jose carried the project's two open advisories (python-jose and ecdsa).
Phase 2 adds real accounts and private projects, so revocation, password
changes and "sign out everywhere" have to mean something on the server.

Compared: (a) short-lived access JWT plus rotating refresh token in an
HttpOnly cookie; (b) an opaque random session id in an HttpOnly cookie, looked
up on every request. (a) needs refresh rotation, replay detection and handling
for concurrent refreshes, and still cannot revoke an access token before it
expires. (b) is one indexed MongoDB read per request - almost every route
already reads MongoDB - and revokes instantly.

## Decision

**(b), one authentication system.** Bearer JWTs are retired as browser
credentials; nothing accepts `Authorization: Bearer` for a session any more.

| Aspect | Decision |
| :-- | :-- |
| Credential | 32 random bytes (`secrets.token_urlsafe`); MongoDB `sessions` stores only its SHA-256 digest |
| Cookie | `HttpOnly`, `SameSite=Strict`, `Path=/`, no `Domain` (host-only). Production: `__Host-novaflow_session` + `Secure`. Development over http: `novaflow_session`, no `Secure` |
| Lifetime | Idle 24 h (`SESSION_IDLE_MINUTES`), absolute 7 days (`SESSION_ABSOLUTE_MINUTES`); activity never extends the absolute limit; `last_seen_at` written at most every 10 min |
| Validity | Checked in code on every request: not revoked, before `expires_at`, inside the idle window, and `auth_epoch` equal to the account's current epoch. The TTL index only deletes old records |
| Security epoch | `users.auth_epoch`, incremented by a conditional write on password change and "sign out other sessions", invalidating every earlier session - including one a concurrent sign-in creates from the old password |
| CSRF | Unsafe methods need (1) an `Origin` from the exact CORS allowlist (missing / `null` refused, including on /auth/login and /auth/signup) and (2) for authenticated requests, the session's CSRF token in `X-CSRF-Token`, compared in constant time. The browser keeps the token in memory only |
| Outage | A MongoDB failure is `503 auth_unavailable`, never a 401: the browser keeps its session and retries |
| Media tokens | PyJWT, HS256/384/512 only, `iss`/`aud`/`scope`/`vid`/`sid` required; playback re-checks that the `sid` session is still active, so signing out ends playback too |
| Accounts (D3) | New accounts sign up with email + password + display name; the account key is a generated `usr_<32 hex>` stored in `users.username`, so video / remediation / project ownership needed no migration. Legacy accounts sign in with their exact username |
| Topology (D2) | Browser calls the API directly with `credentials: "include"`. Production must put the app and the API on the same registrable domain, or path-route one origin, so the cookie stays first-party (Phase 12 decides) |

A same-origin `/api` rewrite through Next.js was rejected: its proxy (httpxy)
adds `x-forwarded-host` but no `X-Forwarded-For`, so every request would
reach the per-address rate limiter from one address.

## Consequences

- python-jose, ecdsa, rsa and pyasn1 left the dependency tree; pip-audit
  reports no known vulnerabilities (2026-12-14).
- API clients other than a browser must send `Origin`, the session cookie and
  the CSRF token. There were none: the old frontend was removed in Phase 0.
- The anonymous session check (`GET /auth/session` → 401) appears in the
  browser console as a failed request on the sign-in page. Accepted: 401 is
  the correct answer.
- `JWT_SECRET_KEY` now signs only media tokens. The historical exposed value
  is still refused everywhere (`config.KNOWN_INSECURE_SECRETS`), and HMAC keys
  must be at least as long as their hash (32/48/64 bytes).
- Rate limiting stays per process (Phase 11): per address on sign-in, sign-up
  and password change, plus a per-identifier window on failed sign-ins.
