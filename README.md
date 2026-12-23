# NovaFlow / Brand Guardian

A multimodal video brand-compliance platform with an agentic review
workflow. You upload a video. NovaFlow samples its frames and has a
vision-language model check each one against your brand policy. It reads
on-screen text, transcribes speech, and cites your own guideline documents.
It then proposes corrections (blur, mask or a replacement image, fixed or
following a moving object), renders them into a **new** video after you
approve, and re-analyses that video to verify the fix.

**Hybrid AI, local first.**

| Mode | Analysis | Planning | Storage | Cost |
| :-- | :-- | :-- | :-- | :-- |
| **Local (default)** | `qwen3.5:4b` vision-language model on your own hardware (Ollama) | same model proposes, fixed rules validate | SeaweedFS (S3-compatible, persistent, encrypted) | **$0** |
| **AWS (optional)** | Amazon Nova through Bedrock Converse | Amazon Nova | Amazon S3 | per call; never the default |
| **Test** | scripted provider, labelled "Test provider" everywhere | rule planner | Moto / in-memory | $0, CI only |

**What is verified, and how** (labels from CLAUDE.md §11.6):

- **Local mode: integration-tested with real local inference.** Model
  accuracy has been measured on synthetic scenes ([ADR 0024](docs/architecture/decisions/0024-real-model-evaluation.md)):
  - synthetic scenes: semantic detection **33/33** with no false positive;
    mean box IoU 0.48;
  - **real photographs** (19 licensed Wikimedia images): detection F1 **0.86**,
    mean IoU 0.74, but 3 of 6 look-alike decoys (Pepsi, Red Bull) were
    wrongly flagged as the rival brand;
  - planner: chose the correct next step in **13/14** labelled states on its
    first proposal, and **14/14** after validation;
  - OCR: character error rate 0.0;
  - transcription: word error rate 3%;
  - tracking: IoU 0.92-0.996.

  These are clean synthetic inputs, **not real-world accuracy**.
- **AWS mode: implemented and contract-tested, never live-verified.** No
  paid call has been made. The first real run is planned in
  `docs/operations/CLOUD_VALIDATION_PLAN.md` and needs owner authorization.

**See it:** screenshots of the real product in
[`docs/screenshots/final-review/`](docs/screenshots/final-review/), a demo
script in [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md),
accessibility results in [`docs/ACCESSIBILITY_CHECKS.md`](docs/ACCESSIBILITY_CHECKS.md)
and release notes in [`docs/RELEASE_NOTES.md`](docs/RELEASE_NOTES.md) (draft
v0.9.0, not tagged).

**Status: under active development, not production-ready.** See
[Limitations](#limitations). Statements here are kept to what is verifiable;
`docs/COMPLETION_MATRIX.md` labels every capability with its evidence, and
the visual specification is [`DESIGN.md`](DESIGN.md). The latest quality
audit, with verdicts per area and a defect register, is
[`docs/quality/`](docs/quality/README.md); every document is indexed in
[`docs/README.md`](docs/README.md).

---

## Architecture

```
Browser - Next.js frontend (:3000)
        │  HttpOnly session cookie + CSRF token (ADR 0007)
        │  uploads go straight to S3 with a presigned POST
        ▼
FastAPI API (:8000)  ─── sessions, projects, policies, documents, uploads,
        │                  job admission, results, reports
        │                  (never runs analysis in worker mode)
        ├── MongoDB ......... accounts, sessions, projects, policies, documents,
        │                     job state AND queue, frame results, reports
        └── S3 .............. source videos, frames, documents, corrected outputs

Worker process  ─── python backend/worker.py   (one asyncio loop)
        │             claims jobs under a lease: analysis, document indexing,
        │             review workflows, corrections
        ├── S3 .............. reads sources, writes frames and outputs
        ├── FFmpeg .......... probing, sampling, correction rendering
        ├── MongoDB ......... frame results (published attempt only), heartbeats
        ├── Ollama (local) .. qwen3.5:4b: frame analysis + workflow planning
        │   or Bedrock ...... Amazon Nova via Converse (opt-in, billed)
        ├── on-host models .. bge-small embeddings, RapidOCR, Whisper base.en,
        │                     optical-flow tracking, LCM image generation (optional)
        └── storage ......... SeaweedFS locally, Amazon S3 in the cloud (same API)
```

The API and the worker are separate processes over shared storage. Acceptance
is a database write that happens **before** the API responds, so an accepted
job survives an API restart — there is no in-memory handoff to lose. The queue
is the `videos` collection itself, not a separate queue service; see
`docs/PIPELINE_ARCHITECTURE.md` §8 for why, including why SQS was rejected.

**Frontend** — Next.js 16.5 (App Router), React 19.3, TypeScript 6 (`strict`),
Tailwind CSS 4, Radix UI primitives, TanStack Query, zod. Public pages: the
landing page, sign-in/up and `/status` (live health). Signed in: dashboard,
projects (overview, video workspace with evidence timeline, knowledge,
reports, settings), brand policies, evaluation and account. Details, commands
and rules: `frontend/README.md`; visual specification: `DESIGN.md`.

**Backend** — FastAPI 0.168 + Uvicorn, opaque server-side sessions (ADR 0007),
PyJWT for short-lived media tokens only, Argon2id password hashing, PyMongo's
native async client, `boto3`, FFmpeg, pypdf. Tests run on pytest.

### Where data actually lives

| Data | Store | Notes |
| :-- | :-- | :-- |
| User accounts | MongoDB `novaflow.users` | Email sign-in (legacy username sign-in kept), Argon2id hashes, security epoch. Roles: `client`, `agent`. |
| Browser sessions | MongoDB `novaflow.sessions` | Only a SHA-256 digest of each session; revocable (ADR 0007). |
| Projects | MongoDB `novaflow.projects` | Private to the owner; revisions for safe concurrent edits (Phase 2). |
| Video ownership, project, upload state, job state, worker leases, published result pointer | MongoDB `novaflow.videos` | The job state machine and the durable queue live here. |
| Per-frame results and findings | MongoDB `novaflow.analysis_frames` | Keyed (video, **attempt**, frame); only the published attempt is ever shown (ADR 0009). |
| Per-account active-job slots, worker heartbeats | MongoDB `novaflow.job_slots`, `novaflow.worker_heartbeats` | Atomic cost cap; real worker liveness. |
| Remediation proposals and decisions | MongoDB `novaflow.remediations` | Phase 8. Owner-scoped; conditional writes keyed on the record's state. Phase 9 added the worker claim, lease and verification evidence. |
| Replacement images | S3 `remediation-assets/{remediation_id}/asset.{ext}` | Phase 9. Owner-supplied, accepted only after sniffing the bytes. |
| Reconstructed output videos | S3 `remediated/{output_video_id}/output.mp4` | Phase 9. A **new** object with its own video id. Nothing overwrites `sources/`. |
| Upload staging | S3 `incoming/{video_id}/{upload_id}` | The only prefix a browser can write, under a 15-minute presigned POST; deleted after finalization. |
| Source videos | S3 `sources/{video_id}/source.{ext}` | Server-only key; reads are pinned to the finalized ETag/VersionId (`docs/architecture/VIDEO_UPLOADS.md`). |
| Extracted frames | S3 `frames/{video_id}/a{attempt}/frame_NNNN.jpg` | 1 frame per second, scaled to at most 1280 px. |
| Agent reel uploads (retired) | S3 `raw/{project_id}/{agent}/reel.mp4` | Nothing writes here since Phase 2 (ADR 0008). |
| Frame results (retired store) | DynamoDB `NovaFlowFrames` | Nothing writes it since Phase 3; `migrate_frames.py --verify` checks it is empty before cutover. |
| Projects (retired store) | DynamoDB `NovaFlowProjects` | Read only by `migrate_projects.py` (`docs/architecture/PROJECT_PERSISTENCE.md`). |

MongoDB holds **no** video or frame bytes. An earlier parallel MongoDB/GridFS
pipeline existed; it was never reachable from the API and was removed.

### Pipeline

Inside a project, `POST /projects/{id}/videos` returns a short-lived grant; the
browser uploads straight to S3; `POST /videos/{id}/upload/complete` copies the
staged object to a server-only key, verifies it, and (with the owner's
"Upload and analyze" consent) queues analysis. A separate worker process claims
the job under a lease and moves it `queued → extracting → analyzing →
completed | failed | cancelled`: real ffprobe validation and FFmpeg extraction,
then one Bedrock Converse request per sampled frame. Results are written per
**attempt** and published by one fenced write only when every frame is
analysed, so a failed, cancelled or interrupted re-run never replaces the
result being shown. A crashed worker's job is recovered by the next worker and
reuses frames whose complete input identity already has a validated result.

Details: `docs/architecture/VIDEO_PIPELINE.md` (authoritative since Phase 3),
`docs/architecture/VIDEO_UPLOADS.md`, ADR 0009. Operations:
`docs/PIPELINE_OPERATIONS.md`.

### API surface

```
POST /auth/signup|login|logout     GET|POST /projects/{id}/videos
GET  /auth/session                 GET  /videos/unassigned, GET /videos/{id}
GET|PATCH /auth/me                 POST /videos/{id}/upload/complete, DELETE .../upload
POST /auth/password                POST /videos/{id}/analysis[/retry|/cancel]
POST /auth/sessions/revoke-others  GET  /videos/{id}/findings
GET  /status                       GET  /videos/{id}/frames/{n}/image?access_token=...
POST /execute (410)                GET  /uploads/{file}?access_token=...
                                   GET|POST /projects, GET /projects/summary
                                   GET|PATCH /projects/{id}, POST .../archive|restore
                                   (11 operations under /remediations/)
Retired (410): /upload-reel /submissions /analyze/* /jobs/* /violations/*

GET  /health/live                  liveness; touches no dependency
GET  /health/ready                 config + MongoDB; 503 when not serveable
GET  /health/worker                queue depth, abandoned jobs, live worker heartbeats
```

`/health/live` deliberately checks nothing external - if it depended on
MongoDB, a brief outage would fail every replica's liveness probe and get them
all restarted, turning degradation into guaranteed downtime. `/health/worker`
reads queue counts and the heartbeats workers write each loop; it does not
contact a worker.

Every route that touches user data requires a **server-side session** (an
HttpOnly cookie; POST/PATCH/DELETE also need a trusted `Origin` and the session's
CSRF token) and checks ownership; a missing ownership record is a denial, and
unauthorized access returns 404 rather than 403 so ids cannot be enumerated.
Video playback uses a separate short-lived media token bound to one video id
and to the session that minted it. Details: `docs/security/AUTHENTICATION.md`.

`POST /execute` answers 410: there is no free-form goal agent. Review
workflows (`POST /videos/{id}/workflows`, ADR 0012) are bounded, typed and
approval-gated. The old project marketplace routes answer 410 (ADR 0008).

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

### Quickest: the local stack with real local AI ($0)

```bash
python scripts/init_local_env.py   # random secrets into .env (git-ignored), never printed
ollama pull qwen3.5:4b             # the local model, about 3.4 GB (needs Ollama 0.40+)
docker compose up --build -d       # then open http://localhost:3000
```

This starts MongoDB, SeaweedFS (persistent media), the API, the worker and
the frontend, all bound to `127.0.0.1`. Analysis and workflow planning use
the local model on the host's Ollama. Nothing reaches AWS.

Requirements measured on a 6-core laptop with 15 GB RAM and a 4 GB AMD GPU:

- **Time:** 8-35 s per analysed frame, 3-10 s per planning step.
- **Disk:** about 6 GB for images and models.
- **Memory:** the Docker VM needs at least 8 GB.

Setup, backup and restore, recovery, and why free public hosting cannot run
this stack: [`docs/operations/LOCAL_DEPLOYMENT.md`](docs/operations/LOCAL_DEPLOYMENT.md).

### Prerequisites

- **Python 3.11–3.14** (the Dockerfile targets 3.11)
- **FFmpeg** on `PATH` — a separate native binary. `pip install ffmpeg-python`
  provides only the Python wrapper; frame extraction shells out to the real
  `ffmpeg` executable. Verify with `ffmpeg -version`.
- **MongoDB** reachable at `MONGODB_URL`
- **AWS credentials** via the standard boto3 chain (IAM role, `aws configure`,
  or the conventional `AWS_*` variables) with access to S3 and Bedrock
  (DynamoDB only for the read-only legacy migration checks). Credentials are never read from the application's own variables.

### Configuration

```bash
cp .env.example .env     # then edit; .env is git-ignored, never commit it
```

`.env.example` is the authoritative list, documenting every variable, its
default, and whether it is required. The ones you cannot skip in production:

| Variable | Requirement |
| :-- | :-- |
| `JWT_SECRET_KEY` | **Required in production** (≥ 32 chars). Signs short-lived media tokens only; sessions are server-side records. Development generates an ephemeral per-process key, so playback links do not survive a restart. |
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

The whole pipeline runs locally with no AWS account: MongoDB in Docker, an S3
stand-in (Moto, from the dev lock), the real FFmpeg, and the **test provider**
in place of Amazon Nova (labelled on every screen that shows its findings).

```powershell
# 0. Once: the backend venv from the hashed lock, FFmpeg on PATH
#    (winget install Gyan.FFmpeg), Docker Desktop running.
uv pip sync -p .venv\Scripts\python.exe backend\requirements-dev.lock

# 1. MongoDB and the S3 stand-in (second terminal for Moto)
docker run -d --rm --name novaflow-mongo -p 27017:27017 mongo:7
.\.venv\Scripts\moto_server.exe -H 127.0.0.1 -p 5000
.\.venv\Scripts\python.exe -c "import boto3; boto3.client('s3', endpoint_url='http://127.0.0.1:5000', region_name='us-east-1', aws_access_key_id='test', aws_secret_access_key='test').create_bucket(Bucket='novaflow-local')"

# 2. Shared settings, then the API (terminal 3) and the worker (terminal 4).
#    Run this block in EACH of those two terminals.
$env:MONGODB_URL = "mongodb://localhost:27017"
$env:MONGODB_DB_NAME = "novaflow_local"
$env:S3_ENDPOINT_URL = "http://127.0.0.1:5000"
$env:S3_BUCKET_NAME = "novaflow-local"
$env:AWS_ACCESS_KEY_ID = "test"; $env:AWS_SECRET_ACCESS_KEY = "test"; $env:AWS_REGION = "us-east-1"
$env:ANALYSIS_PROVIDER = "fixture"; $env:ANALYSIS_FIXTURE_SCENARIO = "by_filename"
$env:ANALYSIS_FIXTURE_DELAY_MS = "600"     # slow enough to watch the stages
$env:JOB_EXECUTION_MODE = "worker"
$env:JWT_SECRET_KEY = "local-walkthrough-only-key-change-me-0123456789abcdef"
cd backend
..\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000   # terminal 3
..\.venv\Scripts\python.exe worker.py                                         # terminal 4

# 3. The frontend (terminal 5), production build as tested
cd frontend
npm ci
$env:NEXT_PUBLIC_API_URL = "http://localhost:8000"
$env:NEXT_PUBLIC_UPLOAD_ORIGIN = "http://127.0.0.1:5000"
npm run build; npm run start
```

Open **http://localhost:3000**, create an account and a project, open it and
choose **Upload video**. Pick a short MP4 (under 60 s) and choose **Upload and
analyze**: you see real upload progress, then the video page moves through
*Queued*, *Validating and extracting frames* and *Analysing frames* (with frame
counts) to *Analysed*. Select a finding to jump the player to it and see the
analysed frame and its region. Name a file with `[fail-once]` to see a failure
and recover it with **Retry**, or `[clean]` for a no-findings result. Stop
everything with Ctrl+C and `docker stop novaflow-mongo`. The JWT key above is
for this walkthrough only.

| Symptom | Cause and fix |
| :-- | :-- |
| "Your session could not be checked" | The API on :8000 is not running, or `NEXT_PUBLIC_API_URL` was wrong at build time (it is compiled in; rebuild after changing it) |
| "Sign-in is temporarily unavailable" (503) | MongoDB is not reachable at `MONGODB_URL`; `http://localhost:8000/health/ready` names the failing check |
| Signed in, but every page returns to sign-in | The cookie is not sent: use `localhost` for both servers, never `127.0.0.1` for one of them |
| 403 `origin_rejected` | The page's origin is not in `CORS_ALLOWED_ORIGINS` (default `http://localhost:3000`) |
| 403 `csrf_failed` | A POST/PATCH arrived without `X-CSRF-Token`; reload the page to re-read it |
| "Projects are temporarily unavailable" | The projects collection could not be read; check MongoDB and the API log |
| "Uploads are not configured for this site" | `NEXT_PUBLIC_UPLOAD_ORIGIN` was not set at build time; rebuild with it |
| Video stays *Queued* | No worker is running, or it uses a different `MONGODB_DB_NAME`; `/health/worker` shows `live_workers` |
| "The upload did not finish" | Storage (Moto) unreachable at `S3_ENDPOINT_URL`, or the bucket was not created |

---

## Tests

```bash
# Backend  (1780 passed, 0 skipped with a disposable mongo:7 and
#           NOVAFLOW_REQUIRE_INTEGRATION=1; 8 real-model tests deselected -
#           measured 2026-12-22 from a clean clone, quality audit)
cd backend && pytest
pytest --cov=. --cov-branch --cov-report=term-missing   # 92% statements+branches
pytest -m requires_mongodb                # needs MONGODB_TEST_URL
pytest -m requires_ffmpeg                 # 68 tests; needs ffmpeg on PATH
# NOVAFLOW_REQUIRE_INTEGRATION=1 turns a missing FFmpeg/MongoDB into a FAILURE (CI)
```

```powershell
# Frontend  (see frontend/README.md)
cd frontend
npm test                        # Vitest: 274 tests
npm run test:e2e                # Playwright, backend MOCKED: 56 passed, 2 skipped (device-specific)
npm run test:e2e:integration    # Playwright vs the REAL backend: 40 tests (needs :8000, :8001, Moto, below)
```

The browser suites run against a production build and fail on any console
error, Content-Security-Policy violation or axe (WCAG 2.2 A/AA) violation.
The real-backend suite (`e2e/integration/`) signs up, signs in, creates,
edits, archives and restores projects, checks two-account isolation, CSRF from
another origin, password-change revocation, pagination, responsive layouts and
failure recovery - against the real API and a disposable MongoDB. The eight
Phase 3 journeys (`videos.spec.ts`) upload real FFmpeg-generated clips through
Moto, run real worker processes they start and kill (including a crash and
recovery), and check evidence geometry in rendered pixels; they need the
walkthrough's environment variables in the shell that runs Playwright. Journey 6
also needs a second API instance on :8001 whose MongoDB is unreachable
(`MONGODB_URL=mongodb://127.0.0.1:1/?serverSelectionTimeoutMS=2000`); the main
instance needs higher per-address limits because every test account comes from
one address (`RATE_LIMIT_LOGIN=300/minute`, `RATE_LIMIT_SIGNUP=300/minute`).
Nothing reaches AWS.

There is **no test against real AWS or Bedrock**. The evaluation harness
(`python evaluation.py --split test`, ADR 0015) runs with the scripted test
provider by default; its numbers measure the harness, not a model.

55 backend tests are **skipped by default** - all of them need a MongoDB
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

- **Nothing has ever been run against real AWS or Bedrock.** The AWS mode
  is checked against the SDK's own models, not the live services. Its
  accuracy, cost per frame and S3 behaviour are unverified until the planned
  run (`docs/operations/CLOUD_VALIDATION_PLAN.md`).
- **Local accuracy rests on small sets** (ADR 0024): 43 synthetic frames and
  19 real photographs, reported separately. The main real-world weakness is
  brand confusion on look-alike products (3 of 6 decoys flagged), so brand
  findings need a reviewer. A 4B local model's results say nothing about
  Amazon Nova's accuracy.
- **Local inference is slow on a laptop:** 8-35 s per frame, so a one-minute
  video at 1 fps takes 10-20 minutes. Stages are reported; no ETA is
  invented.
- **Spoken phrases are matched after deterministic normalization**
  (case, Unicode, punctuation, number words to digits, a curated
  British-to-American list). There is no stemming, synonym or fuzzy
  matching, and spoken years ("nineteen ninety nine") are not joined into
  one number.
- **Tracking follows rigid, textured motion.** It stops (never guesses) at a
  scene cut or when it loses the object. The corrected region is the largest
  tracked box, and rotation is not modelled (ADR 0025).
- **Execution is a polling worker over MongoDB, not a queue service.** It is
  durable (acceptance is a database write) and recovery runs continuously while
  a worker is up, but it is **not at-most-once**: a job interrupted mid-analysis
  re-runs, and while frames with a validated result are reused, a request that
  was in flight when the worker died is billed and lost. Delivery is polled, not pushed, so a job waits up to one poll
  interval. With every worker down, nothing sweeps until one starts or an
  operator runs `python backend/recover_jobs.py --apply`.
- **Backpressure**: at most 3 queued or running analyses per account, and at
  most `MAX_QUEUED_JOBS` (default 500) across the system; both atomic across
  API processes (Phase 12). Beyond that, new analyses get 503 with
  `Retry-After`.
- **Worker crash recovery is verified locally with real processes** (a worker
  SIGKILLed mid-job and recovered by a second process; two concurrent workers
  never run one job twice), against real MongoDB, FFmpeg and Moto - not on real
  AWS infrastructure.
- **Rate limits are shared through MongoDB** (Phase 11) with fixed windows, so
  a burst across a window boundary can reach twice a limit. If the limiter's
  store is unreachable, each process falls back to its own counter: the limit
  is multiplied by the process count until it recovers (ADR 0017).
- **Session revocation is immediate for new requests** (logout, password
  change, sign-out-others), but a request already authorized when it happens
  may finish. No email service: no verification, email change or password reset.
- **Media tokens travel in URLs**, so they can reach browser history, `Referer`
  headers and proxy/CDN logs that this application cannot redact.
- **Frame sampling is 1 fps by default** (FRAME_SAMPLING_PROFILE=adaptive adds
  scene-change frames, ADR 0013), so a violation visible for under ~1 second can be
  missed.
- **Brand policies (Phase 4) are owner-defined rules, not legal review.**
  Visual rules are model judgments on sampled frames; file rules are measured
  exactly; audio rules with phrases are matched as exact words in the local
  English transcript (ADR 0020), and audio rules without phrases are not checked.
  Projects without a policy use the fixed baseline (`backend/prompts.py`).
  No legal or regulatory evaluation.
- **Guideline retrieval fuses keywords with a local embedding model**
  (ADR 0019, bge-small-en-v1.5 on the host). It finds paraphrases that share no
  word with the query, abstains below both relevance bars, and is English-only.
  Similarity is not proof. PDFs without a text layer are not OCR'd.
- **On-screen text and speech are recognised locally** (ADR 0020): OCR on
  analysed frames only, and English-only transcription. Both can miss or
  misread text and words; neither is exhaustive. **Local replacement-image
  generation** (ADR 0026) is verified with real inference: about 36 s per
  512x512 image on CPU, with a peak of 5.6 GB. It cannot render text, and
  produces garbled lettering, so every generated asset must be previewed
  before building. Nova Canvas reached end of life on 2026-09-30.
- **Playback copies.** Uploads browsers cannot decode get an H.264/AAC copy
  (ADR 0027). Analysis always uses the original.
- **Upload validation does not prove a file is a safe video.** ffprobe must
  read it and the limits must hold; there is no content scanning.
- **Uploads cannot resume.** A single presigned POST; an interrupted upload
  starts again. The local stack's SeaweedFS enforces the signed policy
  (measured, ADR 0023); Moto, used only by tests and CI, does not, so the API
  also re-checks size, pins reads, and refuses an endpoint override in
  production.
- **Cancelling cannot stop a model request already in flight**; it completes,
  is billed, and its result is discarded.
- `POST /execute`, the retired marketplace and id-only video routes answer 410.
- **Review workflows are one fixed template, planned without a model.** They
  chain NovaFlow's own tools and wait for approval before spending or creating
  records; they do not reason about content.
- **Remediation builds a corrected video by blurring, masking, or covering the
  region with an image you supply** (owner-corrected region and window,
  approval of the exact version, ADR 0014).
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
scripts/            local setup, model download, smoke, journeys, conformance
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
| `docs/operations/DEMO_SESSIONS.md` | Scheduled remote demos (isolated production-mode stack, email-gated tunnel) and the `site/` portfolio page. |
| `docs/RELEASE_AUDIT.md` | Release audit: every capability with its evidence label, release blockers and draft notes. |
| `docs/operations/DEPLOYMENT.md` | Local Docker stack, its verification, the production plan and the cost model. |
| `docs/PHASE_LEDGER.md` | Verified status of every upgrade phase. |
| `docs/PROJECT_AUDIT.md` | Evidence-based audit with file:line references (historical, 2026-10-18). |
| `docs/IMPLEMENTATION_ROADMAP.md` | The original phased plan (historical). |
| `docs/PIPELINE_ARCHITECTURE.md` | Job state machine and pipeline stages. |
| `docs/PIPELINE_OPERATIONS.md` | Running, recovering and monitoring jobs. |
| `docs/SECURITY_AUDIT.md` | Security findings and what was fixed. |
| `docs/SECURITY_OPERATIONS.md` | Operator security procedures. |
| `docs/REMEDIATION.md` | The remediation scope decision, domain model, API and provider contract. |
| `docs/FRONTEND_MIGRATION.md` | What the removed frontend knew: API contract, journeys, wording rules, acceptance criteria. |

`docs/planning.md` is an original design **target**, not a description of the
system; much of it is unimplemented.
