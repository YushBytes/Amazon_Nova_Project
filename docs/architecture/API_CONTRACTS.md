# API contracts

Status: **Phase 1 audit, 2026-12-13**, at `bb4d48a`. The route list below was
generated from the running application's OpenAPI document
(`app.app.openapi()`, OpenAPI 3.1.0, 31 paths, 32 operations), not from older
docs. Field-level contracts for the routes the previous frontend consumed are
in `docs/FRONTEND_MIGRATION.md` §2 and are not repeated here.

## 1. Conventions (apply to every route)

- JSON in and out, except multipart uploads and the media stream.
- Authentication: `Authorization: Bearer <access token>` (HS256 JWT,
  `scope=access`). `GET /uploads/{file}` instead takes `?access_token=` — a
  short-lived **media** token bound to one `video_id`; the two are not
  interchangeable.
- Errors: `{"detail": "<safe message>"}`. Unhandled exceptions become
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
| POST | `/auth/signup` | none, rate-limited | `TokenResponse` | Working |
| POST | `/auth/login` | none, rate-limited | `TokenResponse` | Working |
| GET | `/auth/me` | user | `UserResponse` | Working |

### Video pipeline (`app.py`)

| Method | Path | Auth | Status |
| :-- | :-- | :-- | :-- |
| POST | `/upload-reel` | user | Working |
| GET | `/uploads/{stored_filename}` | media token | Working |
| POST | `/analyze/{video_id}` | user + owner | Working |
| POST | `/analyze/{video_id}/retry` | user + owner | Working |
| GET | `/jobs/{video_id}` | user + owner | Working |
| GET | `/violations/{video_id}` | user + owner | Working (paginated) |
| GET | `/submissions` | user | Working (own videos, ≤100) |
| POST | `/execute` | user | **501 Not Implemented** until the Phase 6 agent layer (ADR 0005); 401 without a token |

### Remediation (`remediation_routes.py`, 11 operations)

`GET /remediations/capabilities`, `POST /remediations`, `GET /remediations`,
`GET /remediations/{id}`, `POST …/approve|reject|cancel|asset|execute`,
`GET …/status`, `GET …/output`. Working (mock-tested); all owner-scoped; whole
router 404s when `REMEDIATION_ENABLED=false`. Contract: `docs/REMEDIATION.md`.

### Projects (`projects.py`, DynamoDB)

| Method | Path | Status |
| :-- | :-- | :-- |
| POST | `/projects/` | Working; **502** `Project store unavailable` when the write fails (fixed Phase 1) |
| GET | `/projects/marketplace` | Works; full-table `Scan`; **502** on a store failure, `200 []` only when genuinely empty (fixed Phase 1) |
| PATCH | `/projects/{id}/accept` | Working, agent role |
| POST | `/projects/{id}/upload-init` | Working (presigned PUT under `raw/`) |
| POST | `/projects/{id}/review` | Working; **502** `Project store unavailable` on a store failure, generic 500 otherwise — no exception text (fixed Phase 1) |
| POST | `/projects/{id}/chat` | **501 Not Implemented** after the participant check (404 for non-participants) |

Both 501 routes declare `501` in OpenAPI. FastAPI still adds its default
`200` entry to every operation, so the document also lists a 200 these two
routes never return — read the route table, not the generated default.

The project workspace is upgrade Phase 2. These routes are **not** to be used
by the new frontend until they are reviewed there.

## 3. Typing strategy for the new frontend

Only 7 of 32 operations declare `response_model`
(`/auth/signup`, `/auth/login`, `/auth/me`, `/projects/`,
`/projects/marketplace`, `/projects/{id}/upload-init`,
`/remediations/capabilities`). Every other route returns an untyped `dict`, so
its OpenAPI response schema is empty, and **no route documents its error
responses**. Generating TypeScript types from today's OpenAPI document would
produce `unknown` for almost everything — a false sense of safety.

Recommendation (ADR 0003):

1. **Phase 1:** hand-write types for the three health responses only, and
   validate them at runtime in the client (a malformed body is an error state,
   not a crash). Three small shapes do not justify a generator.
2. **Phase 2 onward:** as each route is brought into the UI, add a Pydantic
   `response_model` to it in the same vertical slice, then generate the
   TypeScript types from `/openapi.json` (`openapi-typescript`) and commit the
   generated file. One schema, owned by the backend.

## 4. CORS

`CORS_ALLOWED_ORIGINS` (default `http://localhost:3000`, `*` refused). The new
frontend's dev server must run on that origin or the variable must be set; the
backend default is **not** changed in Phase 1.
