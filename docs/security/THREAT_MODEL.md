# Threat model - accounts, sessions and projects (upgrade Phase 2)

Scope: the browser, the Next.js frontend, the FastAPI API and MongoDB as built
in Phase 2. Upgrade Phase 3 rows are at the end. Out of scope: AWS deployment (12). "Test" names the evidence; "Residual" is what remains.

| Threat | Control | Test | Residual |
| :-- | :-- | :-- | :-- |
| Credential stuffing / brute force | Per-address limits on sign-in, sign-up, password change, recovery; per-identifier failure window; Argon2id | `test_security_rate_limit.py`, `test_sign_in_is_throttled_per_account_from_any_address` | Counters are shared through MongoDB in production; a fixed window allows up to twice the limit across its boundary |
| Account enumeration | Identical sign-in failures | `test_wrong_password_and_unknown_account_look_identical` | With invitations (the production default) sign-up says nothing about an account without a valid link. With open sign-up it reveals a registered email; rate-limited |
| Stolen or guessed invitation / recovery link | 256-bit token, stored as a digest, single use, short-lived, bound to one address, replaced by the next one; carried after `#` so it never reaches a server log | `test_security_auth.py` invitation and recovery tests | Whoever receives the link first can use it: the operator must send it over a trusted channel |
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

## Upgrade Phase 3 - uploads, processing and analysis

| Threat | Control | Test | Residual |
| :-- | :-- | :-- | :-- |
| Cross-account / cross-project video access | Owner in every query (`videos`, `analysis_frames`); project read vs owner-only mutation; 404 for others | `test_video_routes.py`, `test_security_db_integrity.py`, browser journey "another account" | - |
| Unauthorized upload start / finalization / analysis / retry / cancel | Session + CSRF + project OWNER + active lifecycle on every mutation; assigned agents cannot mutate | `test_an_assigned_agent_cannot_upload...`, `test_only_the_owner_can_finalize` | - |
| Storage-key manipulation, path traversal | Keys server-minted (`incoming/{vid}/{uuid}`, `sources/{vid}/source.ext`); filename is display metadata only; extension allowlisted | `test_disallowed_or_degenerate_names_are_refused`, `test_stored_names_are_server_generated` | - |
| Upload replay / object swap after acceptance | Server-only final key; copy read-back; reads pinned to ETag + VersionId | `test_replaying_the_grant...`, `test_an_ignored_copy_condition...`, `test_a_source_replaced_after_finalization_is_refused` | Against Moto (development only) a grant can write any key - S3_ENDPOINT_URL refused in production |
| Oversized / empty / corrupt / hostile media | S3 policy size range; finalize re-checks the stored size; ffprobe (timeout) + duration/dimension limits; extraction deadline; FFmpeg killed on stop | `test_video_uploads.py`, `test_extractor.py` (real FFmpeg, pipe-flood and hang tests) | No content scanning beyond decodability |
| FFmpeg resource exhaustion | Timeouts, frame cap, dimension cap, no pipes, temp dir per job removed on every path | `test_a_hung_process_is_killed_at_the_deadline`, `test_the_temporary_directory_is_removed` | CPU per job is unbounded within the deadline |
| Prompt injection through video content | Untrusted-content instruction in the prompt; no tools; strict schema validation; output never triggers an action | `test_the_prompt_treats_frame_text_as_untrusted`, parser tests | A successful injection can still corrupt that frame's findings (bounded, visible) |
| Unbounded inference spending | Frame cap, per-frame request budget (SDK retries off), job attempts, atomic per-account job slots, reuse after crashes | `test_persistent_throttling_stops_at_the_budget...`, `test_the_job_cap_holds_across_separate_api_processes` (real processes) | Duplicate spend after a crash is reduced, not eliminated |
| Job replay / stale worker writes | Claim fencing; publish only in the fenced completed transition; frame rows written once | `test_a_stale_worker_cannot_publish`, `test_publication_is_fenced_on_the_real_driver`, `test_worker_processes.py` | - |
| Media-token misuse / revocation | Token bound to one video and a live session; frame route rechecks owner and published attempt | `test_an_evidence_frame_needs_a_token...`, browser journey (sign-out ends playback) | Tokens travel in URLs (browser history, proxies) |
| Sensitive metadata exposure | Responses omit bucket, keys, claim ids; errors are written sentences | `test_an_unanalysed_video_has_no_result...` | - |
| Unsafe logs | No presigned URL, policy, token or analysis text logged; Bedrock error bodies not logged | `test_no_presigned_url_or_key_is_logged`, `test_error_bodies_are_not_logged` | - |
| Cross-account frontend cache leakage | Every video query key starts with the account id; cleared on sign-out | `queries.ts` keys; Phase 2 cache tests | - |
| Fake results presented as real | Fixture provider refused in production; labelled in API and UI | `test_the_fixture_provider_is_refused_in_production`, browser journey | - |
