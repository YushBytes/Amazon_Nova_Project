# Threat model - accounts, sessions and projects (upgrade Phase 2)

Scope: the browser, the Next.js frontend, the FastAPI API and MongoDB as built
in Phase 2. Out of scope until later phases: video upload and analysis (3),
AWS deployment (12). "Test" names the evidence; "Residual" is what remains.

| Threat | Control | Test | Residual |
| :-- | :-- | :-- | :-- |
| Credential stuffing / brute force | Per-address limits on sign-in, sign-up, password change; per-identifier failure window; Argon2id | `test_security_rate_limit.py`, `test_sign_in_is_throttled_per_account_from_any_address` | In-memory counters, per process (Phase 11) |
| Account enumeration | Identical sign-in failures | `test_wrong_password_and_unknown_account_look_identical` | Sign-up reveals a registered email (no email service); rate-limited |
| JWT forgery / algorithm confusion | Sessions are not JWTs. Media tokens: pinned algorithm list, `none` refused, key length ≥ hash size, required `iss`/`aud`/`scope`/`vid`/`sid` | `test_security_auth.py` media-token section | - |
| Token theft (XSS) | Session cookie HttpOnly; CSRF token in memory only; nonce CSP with `strict-dynamic`, no `unsafe-inline` for scripts | `journeys.spec` journey 5; `status.spec` CSP tests | Inline `style` attributes allowed (`FRONTEND_SECURITY.md`) |
| Token theft (network) | `Secure` + `__Host-` cookie and HSTS in production | Config test only | Untested until deployed behind TLS |
| Session replay after logout | Server-side revocation, checked per request | `test_logout_revokes...`; journey 5 replay | A request already authorized may finish |
| Refresh-token replay | No refresh tokens exist | - | - |
| Session fixation | New random session at every sign-in; client value never adopted | `test_login_issues_a_new_session_and_ignores_a_planted_one` | - |
| Old password still usable during a change | Security epoch with conditional writes | `test_integration_phase2.py` (forced interleaving + races) | - |
| CSRF / login CSRF | Exact-Origin guard on all unsafe methods; session CSRF token; SameSite=Strict | `test_unsafe_requests_need_an_exact_trusted_origin`; cross-origin browser test | Clients must send `Origin` |
| Broken access control / IDOR / BOLA | Ownership in every query; 404 for others; two-user tests | `test_projects_routes.py`, journey 4, real-MongoDB test | - |
| Mass assignment / privilege escalation | `extra="forbid"` request models; role only from storage | `test_signup_refuses_server_controlled_fields`, `test_update_refuses...` | Operators grant `agent` in MongoDB directly |
| NoSQL / regex injection | Typed Pydantic fields; search is `re.escape`d; cursor decoded and type-checked, never passed to MongoDB raw | `test_search_is_a_literal_never_a_pattern`, `test_unreadable_cursors_are_400`, `test_collision_check_treats_the_email_literally` | Substring search cost is linear in one owner's projects |
| Cursor tampering | Owner predicate rebuilt from the session; cursor bound to its filters | `test_a_cursor_from_another_user_only_pages...` | - |
| Session data in logs | Only digests stored; tokens, CSRF tokens, passwords, hashes never logged | `test_sign_in_does_not_log_secrets` | Reverse-proxy logs are outside this process |
| Unsafe redirects | `safeNext` allow-list of in-app prefixes | `safe-next.test.ts` (17 hostile forms) | - |
| Cross-origin reads | Exact CORS allowlist, no wildcard with credentials | `test_untrusted_origin_cannot_read...` | - |
| Sensitive error disclosure | `{detail, code}` written for people; no exception text; 500 handler generic | `test_a_failed_create_is_never_reported_as_created` | - |
| Cached personal data | `Cache-Control: no-store` default on API responses; HTML is dynamic `no-store`; query cache keyed by account and cleared on sign-out/switch | `test_session_restores_after_a_reload`, cache-isolation unit + browser tests | Browser back/forward cache shows the last rendered page until a request runs |
| Event-loop starvation by Argon2 | Hashing in the thread pool | `test_password_hashing_never_blocks_other_requests` | CPU-bound under load |
| Historical secret | Refused in every environment; sessions unsigned | `test_security_config.py` | Rotation unconfirmed (owner) |
