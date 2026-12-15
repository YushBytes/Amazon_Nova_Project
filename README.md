# NovaFlow / Brand Guardian

A video brand-compliance application. You upload a video; the backend extracts
frames with FFmpeg, sends each frame to Amazon Bedrock (Nova Pro) for brand-safety
analysis, and stores per-frame detections with bounding boxes.

> **Frontend: accounts and project workspace (upgrade Phase 2).** The new
> frontend (`frontend/`) has the landing page, sign-up and sign-in, a dashboard,
> private projects (create, search, edit, archive, restore), account settings
> and a live **System status** page. Video upload, analysis and review arrive
> from Phase 3 and are labelled as not built wherever they appear. The visual
> specification is [`DESIGN.md`](DESIGN.md).

**Status: under active development, not production-ready.** See
[Limitations](#limitations) before relying on anything here. Statements in this
file are kept to what is verifiable in the code; `docs/PROJECT_AUDIT.md` is the
evidence base, and `CLAUDE.md` records the current phase.

---

## Architecture

```
Browser - Next.js frontend (:3000)
        │  JWT in Authorization header
        ▼
FastAPI API (:8000)  ─── accepts uploads, queues jobs, serves results
        │                  (never runs analysis in worker mode)
        ├── MongoDB ......... accounts, ownership, job state AND the job queue
        ├── S3 .............. source videos and extracted frames (one bucket)
        └── DynamoDB ........ per-frame metadata and detections

Worker process  ─── python backend/worker.py
        │             polls the queue, claims a job under a lease, runs it
        ├── S3 .............. downloads the source, uploads frames
        ├── DynamoDB ........ writes frame metadata and detections
        └── Bedrock ......... amazon.nova-pro-v1:0, one call per frame
```

The API and the worker are separate processes over shared storage. Acceptance
is a database write that happens **before** the API responds, so an accepted
job survives an API restart — there is no in-memory handoff to lose. The queue
is the `videos` collection itself, not a separate queue service; see
`docs/PIPELINE_ARCHITECTURE.md` §8 for why, including why SQS was rejected.

**Frontend** — Next.js 16.5 (App Router), React 19.3, TypeScript 6 (`strict`),
Tailwind CSS 4, Radix UI primitives, zod. Two areas exist: the landing page and
`/status`, which shows live answers from `/health/live`, `/health/ready` and
`/health/worker`. Details, commands and rules: `frontend/README.md`; visual
specification: `DESIGN.md`. The removed dashboard's contract and acceptance
criteria remain in `docs/FRONTEND_MIGRATION.md` for the phases that rebuild it.

**Backend** — FastAPI + Uvicorn, `python-jose` JWT (HS256), Argon2id password
hashing, `motor` (async MongoDB), `boto3`, `ffmpeg-python`. Tests run on pytest.

### Where data actually lives

| Data | Store | Notes |
| :-- | :-- | :-- |
| User accounts | MongoDB `novaflow.users` | Email sign-in (legacy username sign-in kept), Argon2id hashes, security epoch. Roles: `client`, `agent`. |
| Browser sessions | MongoDB `novaflow.sessions` | Only a SHA-256 digest of each session; revocable (ADR 0007). |
| Projects | MongoDB `novaflow.projects` | Private to the owner; revisions for safe concurrent edits (Phase 2). |
| Video ownership, job state, worker leases | MongoDB `novaflow.videos` | The job state machine lives here. |
| Remediation proposals and decisions | MongoDB `novaflow.remediations` | Phase 8. Owner-scoped; conditional writes keyed on the record's state. Phase 9 added the worker claim, lease and verification evidence. |
| Replacement images | S3 `remediation-assets/{remediation_id}/asset.{ext}` | Phase 9. Owner-supplied, accepted only after sniffing the bytes. |
| Reconstructed output videos | S3 `remediated/{output_video_id}/output.mp4` | Phase 9. A **new** object with its own video id. Nothing overwrites `sources/`. |
| Source videos | S3 `sources/{video_id}/source.{ext}` | Server-generated keys; no client filename is used. |
| Extracted frames | S3 `frames/{video_id}/frame_NNNN.jpg` | 1 frame per second by default. |
| Agent reel uploads (retired) | S3 `raw/{project_id}/{agent}/reel.mp4` | Nothing writes here since Phase 2 (ADR 0008). |
| Frame metadata and detections | DynamoDB `NovaFlowFrames` | PK `video_id`, SK `frame_number`. |
| Projects (retired store) | DynamoDB `NovaFlowProjects` | Read only by `migrate_projects.py` (`docs/architecture/PROJECT_PERSISTENCE.md`). |

MongoDB holds **no** video or frame bytes. An earlier parallel MongoDB/GridFS
pipeline existed; it was never reachable from the API and was removed.

### Pipeline

`POST /upload-reel` stores the video and records ownership — it does **not**
start analysis. `POST /analyze/{video_id}` queues a job, which then moves
`queued → extracting → analyzing → completed | failed`. A worker takes a lease
on the job and every subsequent write is conditional on that lease, so a
restarted or superseded worker cannot corrupt a newer attempt. A job is
`completed` only once results are persisted; an empty detections list means
nothing unless the state is `completed`.

A dead worker's lease lapses and the next recovery sweep requeues the job.
Retryable failures (a timeout, a throttle, an unreadable frame table) back off
and retry within a bounded attempt budget; deterministic failures fail
immediately rather than billing three times for the same answer.

Details: `docs/PIPELINE_ARCHITECTURE.md`. Operations: `docs/PIPELINE_OPERATIONS.md`.

### API surface

```
POST /auth/signup|login|logout     POST /upload-reel
GET  /auth/session                 POST /analyze/{video_id}
GET|PATCH /auth/me                 POST /analyze/{video_id}/retry
POST /auth/password                GET  /jobs/{video_id}
POST /auth/sessions/revoke-others  GET  /violations/{video_id}
GET  /status                       GET  /uploads/{file}?access_token=...
GET  /submissions                  GET|POST /projects, GET /projects/summary
POST /execute (501)                GET|PATCH /projects/{id}, POST .../archive|restore
                                   (11 operations under /remediations/)

GET  /health/live                  liveness; touches no dependency
GET  /health/ready                 config + MongoDB; 503 when not serveable
GET  /health/worker                queue depth and abandoned-job count
```

`/health/live` deliberately checks nothing external - if it depended on
MongoDB, a brief outage would fail every replica's liveness probe and get them
all restarted, turning degradation into guaranteed downtime. `/health/worker`
is inferred from the queue and does not contact the worker process.

Every route that touches user data requires a **server-side session** (an
HttpOnly cookie; POST/PATCH also need a trusted `Origin` and the session's CSRF
token) and checks ownership; a missing ownership record is a denial, and
unauthorized access returns 404 rather than 403 so ids cannot be enumerated.
Video playback uses a separate short-lived media token bound to one video id
and to the session that minted it. Details: `docs/security/AUTHENTICATION.md`.

`POST /execute` answers 501: browser automation left the scope (ADR 0005) and
the Phase 6 agent layer does not exist yet. The old project marketplace routes
answer 410 (ADR 0008).

`/remediations/*` is the remediation workflow: propose a change for a
persisted finding, read what it would change and on what basis, approve or
reject it, **supply the replacement image yourself**, have a new output video
built from it, and see what a fresh analysis **of that output** found.

**It still generates no image** — no provider is implemented, so
`POST /remediations/{id}/execute` on a proposal with no attached image answers
503 and leaves the record `approved`. **And it never modifies your original
upload**: an output is a separate object with its own video id under
`remediated/`. A remediation is reported as verified only after the output's
own analysis completed and the configured policy passed, which under the
default policy means *the targeted finding is gone* — not *the video is
compliant*. The decision record is `docs/REMEDIATION.md`.

---

## Setup

### Prerequisites

- **Python 3.11–3.14** (the Dockerfile targets 3.11)
- **FFmpeg** on `PATH` — a separate native binary. `pip install ffmpeg-python`
  provides only the Python wrapper; frame extraction shells out to the real
  `ffmpeg` executable. Verify with `ffmpeg -version`.
- **MongoDB** reachable at `MONGODB_URL`
- **AWS credentials** via the standard boto3 chain (IAM role, `aws configure`,
  or the conventional `AWS_*` variables) with access to S3, DynamoDB and
  Bedrock. Credentials are never read from the application's own variables.

### Configuration

```bash
cp .env.example .env     # then edit; .env is git-ignored, never commit it
```

`.env.example` is the authoritative list, documenting every variable, its
default, and whether it is required. The ones you cannot skip in production:

| Variable | Requirement |
| :-- | :-- |
| `JWT_SECRET_KEY` | **Required in production** (≥ 32 chars). Development generates an ephemeral per-process key, so sessions do not survive a restart. |
| `S3_BUCKET_NAME` | **Required in production.** Validated against the S3 naming rules at startup. |
| `NOVAFLOW_ENV` | Set to `production` to enforce the above. Defaults to `development`. |
| `CORS_ALLOWED_ORIGINS` | Set in production; `*` is rejected. |
| `MONGODB_URL` | The only MongoDB connection-string variable. It holds the job queue, so the worker needs it too. |
| `JOB_EXECUTION_MODE` | `worker` or `inline`. Defaults to `worker` in production. |

With `NOVAFLOW_ENV=production`, a missing `JWT_SECRET_KEY` or `S3_BUCKET_NAME`
raises `ConfigurationError` and the application refuses to start. That is
deliberate: the development bucket default (`novaflow-media`) is a placeholder
nobody owns, so accepting it in production would mean every upload failing later
with an opaque S3 error instead of a clear one at startup. **There is no
local-disk fallback for new uploads in any environment.**

### Provisioning AWS resources

`infra/cloudformation/storage.yaml` is the **only supported provisioning path**.
It creates the S3 bucket (public-access block, SSE-S3 encryption, versioning,
TLS-only bucket policy, lifecycle rules, optional access logging) and both
DynamoDB tables.

```bash
aws cloudformation deploy \
  --template-file infra/cloudformation/storage.yaml \
  --stack-name novaflow-storage \
  --parameter-overrides MediaBucketName=<globally-unique-name> Environment=staging
```

Each stack output names the environment variable to set it to
(`MediaBucketNameOut` → `S3_BUCKET_NAME`, and so on). Apply the identity policy
in `infra/iam_policy_least_privilege.json` alongside it — it is a **template**
whose `${PLACEHOLDER}` values must be substituted first.

> This template has never been deployed. It is validated structurally only (see
> below), so it is unverified against CloudFormation itself.

### Running

```bash
# API
cd backend
pip install --require-hashes -r requirements-dev.lock   # hashed, cross-platform lock (ADR 0004)
uvicorn app:app --host 0.0.0.0 --port 8000

# Worker - a second process. Required when JOB_EXECUTION_MODE=worker (the
# production default). In development the default is `inline`, where the API
# runs jobs itself, so you can skip this while getting started.
cd backend && python worker.py
```

Frontend (Windows PowerShell; Node 22.22.2+ or 24.15+; 24 recommended):

```powershell
cd frontend
npm ci
npm run dev        # http://localhost:3000 - /status reads the backend at :8000
```

In development the backend's `/docs` serves the interactive OpenAPI UI
(`EXPOSE_API_DOCS` governs it in production).

| `JOB_EXECUTION_MODE` | Processes needed | Durable? |
| :-- | :-- | :-- |
| `inline` (dev default) | API only | No - killing the API strands the running job until a sweep requeues it |
| `worker` (prod default) | API **and** at least one worker | Yes - acceptance is a database write |

With `worker` mode and no worker running, uploads and submissions still
succeed and jobs accumulate in `queued`. `GET /health/worker` is how you see
that: `queued` climbing with `active: 0`.

Worker CLI: `python worker.py --once` drains what is claimable and exits
(cron-style); `--status` prints queue depth and the abandoned-job count.
SIGTERM/SIGINT finish the current job, then exit.

There is **no seed script**, so no users exist on a fresh database. Create one
through the sign-up page (or `POST /auth/signup`). Public signup always assigns
the `client` role; the `agent` role is granted only by an operator updating
MongoDB directly, by design.

### Local walkthrough (Windows PowerShell)

```powershell
# 1. A disposable MongoDB (Docker Desktop running)
docker run -d --rm --name novaflow-mongo -p 27017:27017 mongo:7

# 2. The API, from the repository root. No AWS is needed for accounts and
#    projects. A local-only signing key keeps playback links working across
#    restarts; never reuse it anywhere else.
cd backend
$env:MONGODB_URL = "mongodb://localhost:27017"
$env:MONGODB_DB_NAME = "novaflow_local"
$env:JWT_SECRET_KEY = ..\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
..\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000

# 3. The frontend, in a second terminal (production build, as tested)
cd frontend
npm ci
$env:NEXT_PUBLIC_API_URL = "http://localhost:8000"
npm run build; npm run start
```

Open **http://localhost:3000** (not 127.0.0.1), choose **Get started**, create
an account, create a project, open it, edit it under **Settings**, archive it
and restore it from **Projects > Archived**, sign out from the account menu,
sign in again and check the project is still there. Stop both with Ctrl+C and
run `docker stop novaflow-mongo` (the container and its data are discarded).

| Symptom | Cause and fix |
| :-- | :-- |
| "Your session could not be checked" | The API on :8000 is not running, or `NEXT_PUBLIC_API_URL` was wrong at build time (it is compiled in; rebuild after changing it) |
| "Sign-in is temporarily unavailable" (503) | MongoDB is not reachable at `MONGODB_URL`; `http://localhost:8000/health/ready` names the failing check |
| Signed in, but every page returns to sign-in | The cookie is not sent: use `localhost` for both servers, never `127.0.0.1` for one of them |
| 403 `origin_rejected` | The page's origin is not in `CORS_ALLOWED_ORIGINS` (default `http://localhost:3000`) |
| 403 `csrf_failed` | A POST/PATCH arrived without `X-CSRF-Token`; reload the page to re-read it |
| "Projects are temporarily unavailable" | The projects collection could not be read; check MongoDB and the API log |

---

## Tests

```bash
# Backend  (1368 passed, 48 skipped without MongoDB; 1416 passed, 0 skipped
#           with a disposable mongo:7 - measured 2026-12-14 on Windows and
#           Linux, Python 3.11 and 3.14)
cd backend && pytest
pytest --cov=. --cov-branch --cov-report=term-missing   # 93% statements
pytest -m requires_mongodb                # needs MONGODB_TEST_URL
pytest -m requires_ffmpeg                 # 46 tests; needs ffmpeg on PATH
```

```powershell
# Frontend  (see frontend/README.md)
cd frontend
npm test                        # Vitest: 158 tests
npm run test:e2e                # Playwright, backend MOCKED: 56 passed, 2 skipped (device-specific)
npm run test:e2e:integration    # Playwright vs the REAL backend: 24 tests (needs :8000 and :8001, below)
```

The browser suites run against a production build and fail on any console
error, Content-Security-Policy violation or axe (WCAG 2.2 A/AA) violation.
The real-backend suite (`e2e/integration/`) signs up, signs in, creates,
edits, archives and restores projects, checks two-account isolation, CSRF from
another origin, password-change revocation, pagination, responsive layouts and
failure recovery - against the real API and a disposable MongoDB. Journey 6
also needs a second API instance on :8001 whose MongoDB is unreachable
(`MONGODB_URL=mongodb://127.0.0.1:1/?serverSelectionTimeoutMS=2000`); the main
instance needs higher per-address limits because every test account comes from
one address (`RATE_LIMIT_LOGIN=300/minute`, `RATE_LIMIT_SIGNUP=300/minute`).
Nothing reaches AWS.

There is **no test against real AWS or Bedrock**.

48 backend tests are **skipped by default** - all of them need a MongoDB
instance (`MONGODB_TEST_URL`, which must name a disposable database, because
setup drops collections). **Skipped means unverified, not passing.** CI runs
them against a `mongo:7` service container; they have passed there since
commit `9b99f6a` (GitHub Actions run 41297828697).

The 46 `requires_ffmpeg` tests **do** run wherever `ffmpeg` and `ffprobe` are
on PATH, and 25 of them build and inspect real video. See Limitations for what
that does and does not establish about a deployment.

No test calls real AWS or incurs cost. Every external service is stubbed.

## Continuous integration

`.github/workflows/ci.yml` runs the backend suite on Python 3.11 and 3.14 (the
range `requirements.txt` declares, 3.11 being the Dockerfile's base image) with
FFmpeg and a MongoDB service installed, the frontend's lint, format, type,
unit and build checks on Node 22 and 24, the mocked Playwright suites, and the
real-backend Playwright journeys with a disposable MongoDB. The backend suite
also fails if `frontend/lib/api/schema.d.ts` no longer matches the API.

`.github/workflows/security.yml` runs `pip-audit` (advisory-only, with the
known findings documented inline) and a gitleaks scan of the full commit
history and working tree, weekly as well as per push, plus `npm audit`
(blocking for the shipped tree, advisory for development tooling).

Neither workflow needs a secret, and no job can reach AWS, Bedrock, or a real
database.

---

## Limitations

These are current and deliberate to state plainly.

- **Nothing has ever been run against real AWS or Bedrock.** Every external
  service is mocked in tests. **Detection accuracy is unmeasured** and no claim
  is made about it. S3, DynamoDB, Bedrock and the CloudFormation template are
  unverified against the live services.
- **Execution is a polling worker over MongoDB, not a queue service.** It is
  durable (acceptance is a database write) and recovery runs continuously while
  a worker is up, but it is **not at-most-once**: a job interrupted mid-analysis
  re-runs from the start, so Bedrock is billed again for frames already
  analysed. Delivery is polled, not pushed, so a job waits up to one poll
  interval. With every worker down, nothing sweeps until one starts or an
  operator runs `python backend/recover_jobs.py --apply`.
- **No backpressure.** Submissions are accepted regardless of queue depth;
  `/health/worker` exposes the depth but nothing throttles on it.
- **No worker has ever run against real infrastructure**, and no process has
  been SIGKILLed. Crash recovery is verified as logic - a lapsed lease and its
  conditional reclaim - not as observed behaviour under a real crash.
- **Rate limiting is per-process**, so the effective limit multiplies by worker
  count (sign-in, sign-up and password change per address, plus a per-account
  failure window). There is no distributed limiter (Phase 11).
- **Session revocation is immediate for new requests** (logout, password
  change, sign-out-others), but a request already authorized when it happens
  may finish. No email service: no verification, email change or password reset.
- **Media tokens travel in URLs**, so they can reach browser history, `Referer`
  headers and proxy/CDN logs that this application cannot redact.
- **Frame sampling is 1 fps**, so a violation visible for under ~1 second can be
  missed.
- **There is no brand-rule configuration** — one static prompt in
  `backend/prompts.py`. No per-client policies, and no legal or regulatory
  evaluation.
- **Upload validation does not prove a file is a safe video.** There is no
  content scanning.
- **The frontend covers accounts and projects only.** There is no upload or
  review UI yet (Phase 3 onward). `POST /execute` answers 501; the retired
  marketplace routes answer 410.
- **Remediation can now build a corrected video, from an image you supply.**
  Phase 9 resolved whether reconstruction is in scope
  (`docs/REMEDIATION.md` §9): an owner approves a proposal, uploads the
  replacement image, and the backend builds a **new** video with it and
  analyses that output in its own right. **No image has ever been generated by
  this system** and no code path can generate one — the Nova Canvas request
  schema could not be verified from the pinned SDK or anything else in the
  repository, and guessing a provider wire format is forbidden.
- **The original upload is never modified.** An output is a separate S3 object
  under its own video id; three independent mechanisms prevent a write to
  `sources/`, and a test asserts the source bytes are unchanged after a run.
- **A reconstruction is a concealment, not a repair.** The image is scaled to
  the approved region and drawn over it with hard edges — no inpainting, no
  grain matching, no motion tracking. The whole clip is re-encoded once by the
  video pass; audio is copied and therefore unaffected.
- **`verified` means the targeted finding is gone, not that the video is
  compliant.** It requires a completed analysis of the output with at least one
  audited frame, and under the default policy other findings in the output do
  not block it — they are recorded and shown separately. A failed, pending or
  zero-frame analysis is never a pass.
- **Reconstruction has never run against the real FFmpeg binary** on the
  machine this was written on. FFmpeg 9.0.1 was later installed and those
  tests now pass there (25 reconstruction tests, verified by sampling real
  pixels), but a developer machine is not a deployment: no deployed image has
  been confirmed to carry the binary.
  Run `pytest -m requires_ffmpeg` in the target environment before trusting the
  output.
- `GET /submissions` caps at 100 records and has no server-side search.
- The AWS IAM hardening is a reviewed template, not an applied configuration.

Building a corrected video and checking it — the most recent work — closes the
loop from a finding to an auditable, evidence-based verdict. It does **not**
make the application production-ready: nothing here has run against real AWS,
the infrastructure template has never been deployed, detection accuracy remains
unmeasured, no image can be generated automatically, and the reconstruction
code has never executed against the real FFmpeg binary.

---

## Repository layout

```
backend/            FastAPI service and the pipeline
backend/worker.py   the durable analysis worker (run as its own process)
backend/tests/      pytest suite
frontend/           Next.js frontend (landing page, application shell, status)
DESIGN.md           the authoritative visual specification
infra/              CloudFormation storage template + IAM policy template
docs/               audit, roadmap, architecture and operations documents
analyzer_nova.py    standalone single-frame Nova Pro CLI
prompts.py          prompt used by analyzer_nova.py (backend/prompts.py is the
                    pipeline's own, and the two differ — see CLAUDE.md)
```

## Documentation

| Document | What it is |
| :-- | :-- |
| `CLAUDE.md` | Operational guide and current phase status. Start here. |
| `DESIGN.md` | Visual specification: tokens, type, layout, components, motion, accessibility. |
| `docs/architecture/` | System, API, data and AI architecture, plus decision records (ADRs). |
| `frontend/README.md` | Frontend commands, structure and rules. |
| `docs/security/FRONTEND_SECURITY.md` | Frontend headers, CSP (and its inline-script limitation), configuration and bundle checks. |
| `docs/design/ACCESSIBILITY_REVIEW.md` | Accessibility findings and a screen-reader test script. |
| `docs/PROJECT_AUDIT.md` | Evidence-based audit with file:line references. |
| `docs/IMPLEMENTATION_ROADMAP.md` | Phased plan to a releasable state. |
| `docs/PIPELINE_ARCHITECTURE.md` | Job state machine and pipeline stages. |
| `docs/PIPELINE_OPERATIONS.md` | Running, recovering and monitoring jobs. |
| `docs/SECURITY_AUDIT.md` | Security findings and what was fixed. |
| `docs/SECURITY_OPERATIONS.md` | Operator security procedures. |
| `docs/REMEDIATION.md` | The remediation scope decision, domain model, API and provider contract. |
| `docs/FRONTEND_MIGRATION.md` | What the removed frontend knew: API contract, journeys, wording rules, acceptance criteria. |

`docs/planning.md` is an original design **target**, not a description of the
system; much of it is unimplemented.
