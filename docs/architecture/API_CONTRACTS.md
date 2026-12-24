# API contracts

Status: **Phase 1 audit, 2026-12-13**, at `bb4d48a`; **authentication and
projects rewritten in upgrade Phase 2 (2026-12-14)** - see §5 for the
breaking changes; **video routes replaced in upgrade Phase 3 (2026-12-18)** -
see §6. The route list below was
generated from the running application's OpenAPI document
(`app.app.openapi()`, OpenAPI 3.1.0, 31 paths, 32 operations), not from older
docs. Field-level contracts for the routes the previous frontend consumed are
in `docs/FRONTEND_MIGRATION.md` §2 and are not repeated here.

## 1. Conventions (apply to every route)

- JSON in and out, except multipart uploads and the media stream.
- Authentication (Phase 2, ADR 0007): the HttpOnly session cookie
  (`novaflow_session`, `__Host-novaflow_session` in production). Every
  POST/PATCH also needs an exact allowed `Origin`; authenticated ones need
  `X-CSRF-Token` (from `GET /auth/session`). `GET /uploads/{file}` takes
  `?access_token=` - a short-lived **media** token bound to one `video_id` and
  to the session that minted it. Bearer session tokens no longer exist.
- Errors: `{"detail": "<safe message>"}`; Phase 2 routes add a stable
  `"code"` (e.g. `not_authenticated`, `csrf_failed`, `origin_rejected`,
  `revision_conflict`, `store_unavailable`). API responses default to
  `Cache-Control: no-store`. Unhandled exceptions become
  `500 {"detail": "Internal server error"}`; AWS failures become a generic 502.
  Exception text is never returned.
- **Not authorised and not found are both 404** for user-owned resources, so
  ids cannot be enumerated.
- `429` from the credential rate limiter carries `Retry-After` (seconds).
- Health endpoints return a **useful body with a 503**, never an empty error.

## 2. Route inventory

Legend — *Auth*: none / user / agent. *Status*: **Working** (implemented,
mock-tested), **501** (truthfully not implemented), **Legacy**. No route returns
fabricated content as of upgrade Phase 1.

### Public / health

| Method | Path | Auth | Response | Status |
| :-- | :-- | :-- | :-- | :-- |
| GET | `/status` | none | `{status:"online", agent, version}` — fixed banner | Legacy (kept for compatibility) |
| GET | `/health/live` | none | `200 {status:"alive", mode}` — touches no dependency | Working |
| GET | `/health/ready` | none | `200\|503 {status:"ready"\|"not_ready", checks:[{name, ok, detail}]}` — checks configuration and MongoDB only, each under `READINESS_TIMEOUT_SECONDS` | Working |
| GET | `/health/worker` | none | `200\|503 {status:"ok"\|"degraded", execution_mode, counts{state:n}, active, abandoned, note}`; `503 {status:"unknown", detail}` when MongoDB is unreachable | Working — **inferred from the queue; does not contact the worker** |

The health endpoints are the **only** routes the Phase 1 frontend may call.
None of them says anything about S3, DynamoDB or Bedrock.

### Authentication (`auth.py`)

| Method | Path | Auth | Response model | Status |
| :-- | :-- | :-- | :-- | :-- |
| POST | `/auth/signup` | none, rate-limited | `{email, password, display_name, invite?}` → **201** `SessionResponse` + cookie; 403 `invite_required` when `SIGNUP_MODE=invite`; 409 `email_taken` | Integration-tested |
| POST | `/auth/login` | none, rate-limited | `{login, password}` → `SessionResponse` + cookie; 401 `invalid_credentials`; 429 `too_many_attempts` | Integration-tested |
| POST | `/auth/recover` | none, rate-limited | `{token, new_password}` → new `SessionResponse`, every earlier session ends; 400 `invalid_recovery_link` for any link that is unknown, used, expired or replaced. Links come from `account_tokens.py`, never from a route | Integration-tested |
| POST | `/auth/logout` | session (CSRF) | 204, cookie cleared; repeatable | Integration-tested |
| GET | `/auth/session` | session | `SessionResponse {user, csrf_token, expires_at}` | Integration-tested |
| GET | `/auth/me` | session | `AccountDetailResponse` (adds `active_sessions`) | Integration-tested |
| PATCH | `/auth/me` | session (CSRF) | `{display_name}` → `AccountResponse` | Integration-tested |
| POST | `/auth/password` | session (CSRF), rate-limited | `{current_password, new_password}` → new `SessionResponse`; 400 / 409 | Integration-tested |
| POST | `/auth/sessions/revoke-others` | session (CSRF) | new `SessionResponse` | Integration-tested |

Unauthenticated: 401 `not_authenticated`. Store down: 503 `auth_unavailable`.
Unknown request fields (e.g. `role`) are refused with 422.

### Videos (`video_routes.py`, upgrade Phase 3)

| Method | Path | Body / query | Response |
| :-- | :-- | :-- | :-- |
| GET | `/projects/{id}/videos` | `limit` (1-100, 24), `cursor` | `VideoPage`; the caller's videos in a project they can read; 400 `invalid_cursor` |
| POST | `/projects/{id}/videos` | `{filename, size_bytes}` (extra fields 422) | **201** `UploadStarted {video, upload: {url, fields, expires_at, max_bytes}}`; owner + active project; 400 `unsupported_type`, 413 `upload_too_large`, 409 `project_archived` |
| GET | `/videos/unassigned` | `limit`, `cursor` | `VideoPage` of the caller's videos in no project |
| GET | `/videos/{id}` | - | `VideoView` (upload, media, job, published `result`, playback/thumbnail URLs with a media token) |
| POST | `/videos/{id}/upload/complete` | `{start_analysis}` | `UploadCompleted`; idempotent; 409 `upload_missing`/`upload_finalizing`/`upload_expired`/`upload_changed`/`project_archived`, 413, 422 `upload_size_mismatch` |
| DELETE | `/videos/{id}/upload` | - | `VideoView`; only a pending upload; 409 `upload_not_pending` |
| POST | `/videos/{id}/project` | `{project_id}` | `VideoView`; once, owner-only, active project; 409 `already_assigned` |
| POST | `/videos/{id}/analysis` , `/analysis/retry` | - | `VideoView`; 409 `analysis_running`/`upload_not_complete`/`project_archived`, 429 `quota_exceeded`/`retry_limit` |
| POST | `/videos/{id}/analysis/cancel` | - | `VideoView` (cancelled, or `cancel_requested`); 409 `nothing_to_cancel` |
| GET | `/videos/{id}/findings` | `cursor` (frame), `category`*, `severity`* | `FindingPage` of the **published** attempt (`published: false` before one exists) |
| GET | `/videos/{id}/frames/{n}/image` | `access_token` | JPEG of the published attempt's frame; media token + live session |
| GET | `/uploads/{stored_filename}` | `access_token` | Playback stream, pinned to the finalized object (IfMatch) |
| POST | `/execute` | - | **501 Not Implemented** until the Phase 6 agent layer (ADR 0005) |

Retired in upgrade Phase 3 (**410** `endpoint_retired`): `POST /upload-reel`,
`GET /submissions`, `POST /analyze/{id}`, `POST /analyze/{id}/retry`,
`GET /jobs/{id}`, `GET /violations/{id}`. Their only client was the frontend
removed in upgrade Phase 0; remediation and verification read results through
`frame_store`. Every video route returns 404 (never 403) for another account's
video. Design: `VIDEO_UPLOADS.md`, `VIDEO_PIPELINE.md`.

### Remediation (`remediation_routes.py`, 11 operations)

`GET /remediations/capabilities`, `POST /remediations`, `GET /remediations`,
`GET /remediations/{id}`, `POST …/approve|reject|cancel|asset|execute`,
`GET …/status`, `GET …/output`. Working (mock-tested); all owner-scoped; whole
router 404s when `REMEDIATION_ENABLED=false`. Contract: `docs/REMEDIATION.md`.

### Projects (`projects.py`, MongoDB - Phase 2, ADR 0008)

| Method | Path | Body / query | Response |
| :-- | :-- | :-- | :-- |
| POST | `/projects` | `{name, description?}` | **201** `ProjectResponse` |
| GET | `/projects` | `lifecycle=active\|archived`, `scope=owned\|assigned`, `sort=updated\|name`, `q` (≤100), `limit` (1-50, default 20), `cursor` (≤512) | `ProjectPage {items, next_cursor}`; 400 `invalid_cursor` |
| GET | `/projects/summary` | - | `{active, archived, assigned}` |
| GET | `/projects/{id}` | - | `ProjectResponse`; 404 for missing, malformed **or someone else's** |
| PATCH | `/projects/{id}` | `{revision, name?, description?}` | `ProjectResponse`; 409 `revision_conflict` / `lifecycle_conflict` (+ `X-Current-Revision`); 403 `read_only` |
| POST | `/projects/{id}/archive`, `/restore` | `{revision}` | `ProjectResponse`; 409 as above |
| GET/PATCH/POST | `/projects/marketplace`, `/{id}/accept`, `/{id}/upload-init`, `/{id}/review`, `/{id}/chat` | - | **410** `endpoint_retired` (ADR 0008) |

`ProjectResponse`: `project_id, name, description, lifecycle, created_at,
updated_at, archived_at, revision, access (owner|assigned), migrated`. All
need a session; mutations need CSRF. No permanent delete. Behaviour and
indexes: `PROJECT_PERSISTENCE.md`.

## 3. Typing strategy for the new frontend

Only 7 of 32 operations declare `response_model`
(`/auth/signup`, `/auth/login`, `/auth/me`, `/projects/`,
`/projects/marketplace`, `/projects/{id}/upload-init`,
`/remediations/capabilities`). Every other route returns an untyped `dict`, so
its OpenAPI response schema is empty, and **no route documents its error
responses**. Generating TypeScript types from today's OpenAPI document would
produce `unknown` for almost everything — a false sense of safety.

Recommendation (ADR 0003) - **implemented in Phase 2** for the auth and
project routes, with a ~80-line generator instead of `openapi-typescript`
(no release supports TypeScript 6): `backend/export_api_types.py` writes
`frontend/lib/api/schema.d.ts`; `backend/tests/test_api_types.py` fails if it
is stale; `Expect<Equals<...>>` in `frontend/lib/api/*.ts` fails the type
check if a runtime Zod schema drifts from it.

1. **Phase 1:** hand-write types for the three health responses only, and
   validate them at runtime in the client (a malformed body is an error state,
   not a crash). Three small shapes do not justify a generator.
2. **Phase 2 onward:** as each route is brought into the UI, add a Pydantic
   `response_model` to it in the same vertical slice, then generate the
   TypeScript types from `/openapi.json` (`openapi-typescript`) and commit the
   generated file. One schema, owned by the backend.

## 4. CORS

`CORS_ALLOWED_ORIGINS` (default `http://localhost:3000`, `*` refused) with
credentials, methods GET/POST/PATCH, request headers `Content-Type` and
`X-CSRF-Token`. The same list drives the `Origin` guard on unsafe methods.

## 5. Breaking changes in upgrade Phase 2

| Change | Old | New | Consumers affected |
| :-- | :-- | :-- | :-- |
| Session credential | Bearer JWT in the response body | HttpOnly cookie; nothing in the body but the CSRF token | None (the old frontend was removed in Phase 0); API scripts must use the cookie |
| Sign-up body | `{username, password, role?}` | `{email, password, display_name}`; `role` refused | as above |
| Sign-in body | `{username, password}` | `{login, password}` (`login` = email or legacy username) | as above |
| `/auth/me` | `{username, role}` | `{id, email, display_name, role, created_at, active_sessions}` | as above |
| Unsafe requests | any origin | exact allowed `Origin` required | non-browser clients must send it |
| Project routes | DynamoDB marketplace | MongoDB private workspace; old paths 410 | none in use |

## 6. Breaking changes in upgrade Phase 3

- The six id-only video routes answer 410 (above). Their replacements are
  project-scoped and owner-scoped.
- `/health/worker` adds `live_workers` (worker heartbeats seen in 60 s) and the
  job state `cancelled` appears in `counts`.
- CORS allows `DELETE` (cancelling a pending upload). Found missing by the
  real-browser suite: the preflight refused it, which a fetch-mocking unit test
  cannot see.
- Generated TypeScript types (`frontend/lib/api/schema.d.ts`) include every new
  model; `frontend/lib/api/videos.ts` proves each Zod schema equal to them.

## 7. Additions in upgrade Phase 4 (brand policies, ADR 0010)

Additive only; no existing route changed shape.

| Method | Path | Purpose |
| :-- | :-- | :-- |
| GET | `/policies?lifecycle=active\|archived` | The caller's policies (at most 100) |
| POST | `/policies` | Create (empty draft) |
| POST | `/policies/preview` | Validate a rule list and measure compiled size; saves nothing |
| GET | `/policies/{id}` | Draft, counts, versions, projects using it |
| PATCH | `/policies/{id}` | Edit name/description/draft rules (`revision` required; 422 `invalid_rules`) |
| POST | `/policies/{id}/publish` | Snapshot the draft as version n+1 (422 `empty_policy`) |
| GET | `/policies/{id}/versions/{n}` | One immutable version |
| POST | `/policies/{id}/archive` \| `/restore` | Lifecycle (409 `policy_in_use`) |
| POST | `/projects/{id}/policy` | Pin `{policy_id, version}` or `{}` for the baseline (403 `read_only` for a legacy assignee) |

Owner-only throughout; another account's policy is 404 `policy_not_found`.
`ProjectResponse` gains `policy`; `ResultView` gains `policy` (rules plus one
outcome per rule); `FindingView` gains `rule_id`. Assignment uses POST so CORS
keeps its method allowlist.

## 8. Additions in upgrade Phase 5 (guideline documents, ADR 0011)

Additive. Owner-only and project-scoped (404 for anything not the caller's).

| Method | Path | Purpose |
| :-- | :-- | :-- |
| GET | `/projects/{p}/documents` | Documents with indexing state (at most 50) |
| POST | `/projects/{p}/documents` | Multipart upload, PDF/.txt/.md, at most 10 MB (409 `duplicate_document`, 413, 415) |
| GET | `/projects/{p}/documents/{d}` | State, pages, pages without text, suggestions |
| GET | `/projects/{p}/documents/{d}/passages` | Indexed text of the current version (reader) |
| POST | `/projects/{p}/documents/{d}/reindex` | Build a new version (409 `document_busy`) |
| DELETE | `/projects/{p}/documents/{d}` | Remove document, index and original (204) |
| GET | `/projects/{p}/knowledge/search?q=&k=` | Cited passages, or `abstained: true` |

`RuleCheckView` gains `evidence` (citations with page, offsets and `excerpt`);
`ResultPolicyView` gains `guidance_unavailable`. The API client sends
`FormData` bodies as multipart.

## 9. Upgrade Phase 6 (review workflows, ADR 0012)

| Method | Path | Purpose |
| :-- | :-- | :-- |
| POST | `/videos/{v}/workflows` | Plan and queue a review (409 `workflow_active`) |
| GET | `/videos/{v}/workflows` | Latest 20 runs |
| GET | `/workflows/{r}` | Steps, outputs, approvals, usage, budget |
| POST | `/workflows/{r}/steps/{i}/approve` | Body `{action_hash}`: approve exactly the pending action (409 `approval_not_applicable` when stale or already used) |
| POST | `/workflows/{r}/steps/{i}/reject` | Decline; the run is cancelled |
| POST | `/workflows/{r}/cancel` | Stop before the next step |
| POST | `/workflows/{r}/retry` | Resume a failed run at its failed step |

**Breaking:** `POST /execute` answers 410 `endpoint_retired` (was 501).

## 10. Additions in upgrade Phase 7 (coverage, ADR 0013)

Additive: `ResultView.sampling` (`profile`, `fixed`, `scene`,
`max_gap_seconds`, `samples[{timestamp, reason}]`) and `ResultView.audio`
(`silent_segments`, `silent_seconds`, `audible_seconds`, `method`). Both are
null for results published earlier.

## 11. Additions in upgrade Phase 8 (corrections, ADR 0014)

| Method | Path | Purpose |
| :-- | :-- | :-- |
| PATCH | `/remediations/{id}/edit` | `{revision, method, bounding_box, start_seconds, end_seconds}`; only while `proposed` (409 stale revision, 422 invalid) |
| POST | `/remediations/{id}/preview` | `{method, bounding_box}` -> `{image: data URI, note}`; writes nothing |

`approve` accepts `edit_revision` and refuses any other revision (409).
Record views gain `edit`, `edit_revision`, `needs_asset`,
`execution_requested`; capabilities gain `correction_methods`. An approved
blur/mask can be executed without an asset.

## 12. Additions in upgrade Phase 9 (verification evidence, evaluation; ADR 0015)

| Method | Path | Purpose |
| :-- | :-- | :-- |
| GET | `/evaluations` | Latest 20 runs (any signed-in account; no user data) |
| GET | `/evaluations/{run_id}` | Metrics with n and 95% intervals, per category, per clip (FP/FN), config, usage |

Runs are created only by `python evaluation.py`. Remediation `verification`
evidence gains provenance fields (policy versions, attempts, window, covered
timestamps) and new inconclusive outcomes (policy changed, window not
examined).

## 13. Additions in upgrade Phase 10 (reports and analytics, ADR 0016)

| Method | Path | Purpose |
| :-- | :-- | :-- |
| POST | `/projects/{p}/reports` | Immutable snapshot with `content_sha256` (409 `report_limit`) |
| GET | `/projects/{p}/reports` | Latest 50 snapshots |
| GET | `/reports/{r}` | One snapshot |
| GET | `/reports/{r}/export.csv` | Formula-injection-safe CSV, `no-store` |
| GET | `/projects/{p}/analytics?start=&end=` | UTC days, at most 366 (422 `invalid_range`) |
