# Authentication, sessions and authorization (upgrade Phase 2)

Decision record: ADR 0007. Threats: `THREAT_MODEL.md`. Code: `backend/auth.py`,
`backend/sessions.py`, `backend/projects.py`, `frontend/features/session/`.

Status labels follow CLAUDE.md §11.6. Everything here is **integration-tested**
against a real `mongo:7` and the real browser journeys; nothing has been
deployed, so production cookie behaviour behind a real domain and TLS is
**untested** until Phase 12.

## 1. Accounts

| Field (`users`) | Meaning |
| :-- | :-- |
| `username` | The immutable account key and ownership key (videos, projects, remediations). New accounts: generated `usr_<32 hex>`, never a credential. Legacy accounts: the username they chose |
| `email` | New accounts only. Trimmed, lowercased, conservative format check, at most 254 characters; unique via a **partial** unique index (legacy accounts have none). Not verified - there is no email service |
| `display_name` | 1-80 characters, no control characters; editable |
| `password` | Argon2id (64 MiB, t=3, p=4; ~63 ms per hash on the development host), hashed in the thread pool so it never blocks the event loop |
| `role` | `client` (all sign-ups) or `agent` (granted by an operator in MongoDB only) |
| `auth_epoch` | Security epoch; see §3 |

**Sign-in lookup is deterministic.** An identifier containing `@` is first
normalised and matched against `email`; otherwise (or if no email account
matches) it is matched **exactly** against `username` among accounts **with no
email**. Sign-up refuses an email equal (any case) to an existing username, so
one string can never reach two accounts. Generated ids cannot sign in.

**Passwords:** 12-256 characters for new passwords, no composition rules, never
truncated, paste and password managers allowed. Existing passwords only need to
be 1-1024 characters so pre-policy accounts still sign in. Legacy SHA-256
hashes upgrade to Argon2id on the next successful sign-in.

**Invitations and recovery (ADR 0033).** `SIGNUP_MODE=invite` (the default in
production) refuses sign-up without an invitation for that exact address. An
operator issues both kinds of link; no route can create or list them:

```powershell
docker compose exec api python account_tokens.py invite  person@example.com
docker compose exec api python account_tokens.py recover person@example.com
```

Tokens are 256 random bits, stored only as a SHA-256 digest, spent once and
atomically, valid 48 hours (invitation) or 30 minutes (recovery), and replaced
by the next one issued. The link holds the token after `#`, which a browser
never sends to a server, so it stays out of logs. `POST /auth/recover` answers
every invalid link identically, shares the password-change limit, and raises
the account's security epoch, which ends every existing session.

**Not built (no email service):** address verification, email change and
self-service reset. The sign-in page says to ask the operator. Account
deletion is deferred until data-retention and media-cleanup rules exist.

## 2. Session lifecycle

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant M as MongoDB
    B->>A: POST /auth/login {login, password} (Origin checked)
    A->>M: find user, verify Argon2id (thread pool)
    A->>M: insert session {sha256(token), epoch, csrf, expires_at}
    A-->>B: 200 {user, csrf_token} + Set-Cookie HttpOnly SameSite=Strict
    Note over B: CSRF token kept in memory only
    B->>A: PATCH /projects/{id} + cookie + X-CSRF-Token
    A->>M: session by digest, then user: check revoked, expiry, idle, epoch
    A-->>B: 200 (or 401 / 403 csrf / 503 store down)
    B->>A: POST /auth/logout + X-CSRF-Token
    A->>M: set revoked_at
    A-->>B: 204 + cookie cleared (same attributes)
```

| Event | Behaviour |
| :-- | :-- |
| Sign-up / sign-in | Always a new random session; a client-chosen value is never accepted (no fixation) |
| Reload | `GET /auth/session` returns the account, CSRF token and absolute expiry |
| Anonymous visit | One `GET /auth/session` answered **401 - expected**, handled as "signed out" (no error UI, no retry, no redirect, never re-asked on tab focus). The browser lists it in the console as a failed request; that is the browser's network log, not an application error (browser-tested) |
| Returning to the tab | A signed-in session is re-checked; if it was revoked elsewhere the page goes to sign-in with "Your session ended" (browser-tested) |
| Idle | Ends 24 h after recorded activity. Activity is written at most every 10 min, so the effective idle limit is **between 23 h 50 min and 24 h** after the last real request, never longer |
| Absolute | 7 days after sign-in, whatever the activity |
| Logout | Revokes this session; repeating it returns 204 |
| Password change | Verifies the current password, then **one conditional write** (on the verified hash) sets the new hash and increments `auth_epoch`; every older session is invalid; this browser gets a fresh session |
| Sign out other sessions | Increments `auth_epoch` conditionally; this browser gets a fresh session |
| Concurrent sessions | Allowed; the account page shows how many are active |
| MongoDB down | 503 `auth_unavailable`; the cookie is kept, the browser shows an outage with Retry |

## 3. Revocation guarantees - exactly what holds

- A request that **starts after** a logout, password change or sign-out-others
  commits is refused. Validity is re-checked on every request; nothing caches it.
- A sign-in that verified the **old** password just before a password change
  committed gets a session carrying the old epoch, which is refused from its
  first use (integration-tested with the interleaving forced, and raced 5×).
- Two concurrent password changes: exactly one succeeds; the other gets 409
  `account_changed` or 401 (integration-tested).
- **Not guaranteed:** a request already authorized before the revocation
  committed may finish its work. Revocation cannot undo a completed mutation.
- **Media tokens** (video playback URLs, 15 min) carry the session id; every
  playback request re-checks that session, so after logout, password change,
  sign-out-others, idle or absolute expiry the **next** request for the video
  is refused (401). Bytes the browser has already downloaded or buffered are
  outside the server's reach and cannot be recalled.

## 4. CSRF and origins

1. `OriginGuard` (app.py) refuses every POST/PUT/PATCH/DELETE whose `Origin` is
   missing, `null`, or not exactly in `CORS_ALLOWED_ORIGINS` - including sign-in
   and sign-up (login CSRF). Fail-closed by design.
2. Authenticated unsafe requests also need `X-CSRF-Token` equal to the session's
   token (constant-time comparison). The token lives in browser memory and is
   re-fetched from `GET /auth/session`, which another origin cannot read.
3. CORS: exact origins, credentials allowed, methods GET/POST/PATCH, request
   headers `Content-Type` and `X-CSRF-Token` only.
4. `SameSite=Strict` keeps the cookie off every cross-site request.

Verified in a real browser: a page on `http://127.0.0.1:3000` (another site
than `localhost`) can neither read the session nor create a project
(`e2e/integration/journeys.spec.ts`).

**Development:** use `http://localhost:3000` and `http://localhost:8000`
consistently. Mixing `localhost` and `127.0.0.1` makes them different sites and
the cookie is not sent.

## 5. Authorization matrix

| Resource / action | Anonymous | Owner | Assigned agent (migrated legacy project only) | Any other account |
| :-- | :-- | :-- | :-- | :-- |
| Create project | 401 | ✓ any role | - | ✓ (their own) |
| List / search / summary | 401 | own only | `scope=assigned`, read-only | own only |
| Read project | 401 | ✓ | ✓ | **404** (same body as "no such project") |
| Edit, archive, restore | 401 | ✓ (revision + state checked) | 403 `read_only` | **404** |
| Own account: read, edit name, password, sessions | 401 | self | self | impossible (no id parameter) |
| Videos and remediations | unchanged from Phases 3-9: owner only, 404 for others |

Every project query carries the predicate itself (`owner`, or
`legacy.agent_id` for reads). Conflict details (current revision, state) are
returned only after the caller is shown to be the owner. Request models refuse
unknown fields (`extra="forbid"`), so `owner`, `role`, `lifecycle`, `revision`
and ids cannot be mass-assigned.

## 6. Enumeration and throttling

- Sign-in failures are identical for "no such account" and "wrong password".
- **Sign-up says when an email is already registered** (409). Without an email
  service there is no honest way to hide it ("check your inbox" would be a
  lie). Bounded by the sign-up limit (3/min, 10/h per address). With
  invitations on, the invitation is checked first, so an uninvited visitor
  gets the same 403 for a known and an unknown address.
- Per address: sign-in 5/min 20/h, sign-up 3/min 10/h, password change 5/min
  20/h (middleware, counts malformed requests too).
- **Account-targeted throttling is implemented**: per sign-in identifier, from
  any address, 10 failures per 15-minute moving window, then 429
  `too_many_attempts`. A window, not a lockout: an attacker can delay one
  account's sign-in by at most 15 minutes, never lock it. It bounds guessing
  against one account from many addresses; it is not evidence of protection
  against a large distributed attack.
- Counters are shared through MongoDB in production (ADR 0017), so extra API
  processes do not multiply a limit.
- The CI real-backend job raises the per-address sign-in and sign-up limits to
  300/minute for its own disposable test server only (every test account comes
  from one runner address). Those values exist only in that workflow step; the
  code defaults above are what every other environment gets. Behind a proxy set `TRUSTED_PROXY_COUNT` to the
  real proxy depth, or every client shares one address.

## 7. Credential remediation status (owner actions)

| Item | Status |
| :-- | :-- |
| Historical `JWT_SECRET_KEY` value in public Git history | **Exposure permanent; replaced (owner, 2026-12-26).** On the development machine the running API and worker were checked to use the new key. Any other place is on the owner's word. The value is refused in every environment and cannot sign a media token; sessions are not signed with any key |
| Exposed 21st.dev API key | **Unresolved risk: still active, by owner decision (2026-12-26).** Anyone who has a copy can use it against that 21st.dev account. NovaFlow neither uses nor stores it, so the application is not affected. **Revoking it is still recommended** |
| Production deployment | No longer blocked by credentials. A hosting plan and spend approval are still needed |

Rotating `JWT_SECRET_KEY` in an environment: generate at least 64 random bytes
(`python -c "import secrets; print(secrets.token_urlsafe(64))"`), set it in the
environment's secret store (never a file in the repository), restart the API
and worker. Effect: every outstanding **media token** (playback URL) becomes
invalid; browser sessions are unaffected because they are not signed.
