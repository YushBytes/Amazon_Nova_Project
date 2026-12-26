# CLAUDE.md — NovaFlow / Brand Guardian

Guidance for Claude Code sessions in this repository.

**Read `docs/PROJECT_AUDIT.md` before changing anything.** It is an evidence-based audit completed 2026-10-18 with file:line references for every finding. This file summarises what matters operationally; the audit is the authority.

> **Upgrade program (from 2026-12-13).** NovaFlow is being upgraded into a
> portfolio-grade multimodal GenAI / agentic video-compliance platform. Its
> **upgrade Phase 0 removed the previous frontend** for a complete redesign;
> **upgrade Phase 1 built its replacement foundation** in `frontend/` (landing
> page + live system status) and **upgrade Phase 2 added accounts, server-side
> sessions and the private project workspace** (§11.0.2), following the approved
> root **`DESIGN.md`**, which binds all UI work. Read **§11** for the mandatory
> development rules of the upgrade, and `docs/FRONTEND_MIGRATION.md` for what the old
> frontend knew. The numbered Phases 0–10 elsewhere in this file are the
> *original* roadmap and are historical.
>
> **Owner handbook (from 2026-12-18): `PROMPTS.md`** holds the master prompt,
> acceptance criteria and approval gates for every remaining upgrade phase
> (3-13). Read the current phase's section at every session; it authorizes
> planning only. Verified phase status lives in **`docs/PHASE_LEDGER.md`**.
> **Upgrade Phase 3 (video pipeline)** is accepted locally (CI green on
> `cdcb69b`); **upgrade Phase 4 (brand policies, ADR 0010)** is implemented -
> see §11.0.3-§11.0.4. From 2026-12-19 the owner delegated routine approvals
> (design, commits, pushes, phase acceptance on evidence) to the agent; paid
> cloud use, credentials, deployment and destructive operations are NOT
> delegated. Working checkpoint: **`docs/DEVELOPMENT_STATE.md`**.

Facts below are marked **[VERIFIED]** (proven during the audit) or **[UNVERIFIED]** (read from source but never executed — most of the backend falls here, because required dependencies and AWS credentials were unavailable). Do not upgrade an [UNVERIFIED] claim without running something.

---

## 1. Critical warnings — read first

### 1.1 Repository root — correct now, but a stray Desktop repo still exists **[VERIFIED 2026-10-18, Phase 0]**

```
git rev-parse --show-toplevel  →  C:/Users/ayush/OneDrive/Desktop/Projects/Amazon Nova
```

**[RE-VERIFIED 2026-12-13]** The project now lives at `C:/Users/ayush/OneDrive/Desktop/Projects/Amazon Nova` (it was at `Desktop/Amazon Nova` when this section was first written; the move predates upgrade Phase 0). `git rev-parse --show-toplevel` prints that path, so the project's own `.git` governs it.

The project is a correctly-rooted repository, tracking `origin/main`. The `Amazon_Nova-main/` zip-extraction layer was flattened in Phase 0, so project files sit at the repository root and the root `.gitignore` governs the whole project.

**The original hazard is contained but not gone.** A `git init` had been run in `C:/Users/ayush/OneDrive/Desktop`, and that repository **still exists** — deliberately preserved and untouched: 0 commits, 0 refs, 0 remotes, and roughly 37,400 untracked files including the user's resumes, personal PDFs, and unrelated projects. It was never committed to and never pushed. *(As of 2026-12-13 its continued existence was deliberately **not** re-checked — sessions must not access it — so assume it still exists.)* Working inside the project directory is safe because the nested `.git` takes precedence, but a session whose working directory is the Desktop would still be operating in that repository.

**Therefore, these practices remain mandatory:**
- **Verify `git rev-parse --show-toplevel` before every commit** — it must print the project root, never the Desktop.
- **Stage files explicitly by path.** Never `git add -A`, `git add .`, or `git commit -a`.
- Never commit from, or add a remote to, the Desktop repository.

### 1.2 The remote now holds the full project, and is PUBLIC **[CORRECTED 2026-10-23]**

⚠️ **`YushBytes/NovaFlow` is PUBLIC.** Re-verified 2026-10-23: the
authenticated API reports `private: false`, and unauthenticated probes of both
the API and the HTML page return **HTTP 200**. This section previously stated
the repository was PRIVATE on the strength of a 404 probe in Phase 0; that is
no longer true, however it changed. `main` contains the complete project.

History is linear, with the original commit preserved as its root:

```
e50ed57  docs: audit existing project and define implementation roadmap
7e1649c  chore: recover repository at project root and import project files
e059a9c  Add files via upload          <- original remote commit, preserved
```

Before Phase 0 the remote held only 5 root-level files; `backend/`, `frontend/`, `infra/`, `docs/`, and `frontend_backup/` had never been pushed. Four of those five files remain byte-identical to `e059a9c`; only `.gitignore` was intentionally extended. **Never force-push** — published history must be preserved.

⚠️ **The claim that the hardcoded secret was never publicly exposed no longer
holds.** `backend/auth.py` at commits `7e1649c` and `e50ed57` — both reachable
from HEAD — assigns a 40-character literal to a module-level `SECRET_KEY` that
`jwt.encode`/`jwt.decode` used directly. With the repository public, that value
is world-readable in the history, and history is preserved by policy (never
force-push), so the exposure is permanent.

**What bounds the risk, verified by execution rather than assumed:**
`config._validate_secret` raises `ConfigurationError` for that value, so it is
refused in *every* environment; production **fails closed** when
`JWT_SECRET_KEY` is absent; development generates an ephemeral random key;
`auth.SECRET_KEY` no longer exists. Secrecy is not the control — the value is
*deliberately published* in `config.KNOWN_INSECURE_SECRETS`, which is how a
blocklist works. No `.env` exists, `.env.example` holds an empty placeholder,
and **no deployment definition anywhere sets `JWT_SECRET_KEY`**.

**Repository visibility is decided (owner, 2026-12-13): it stays PUBLIC.**

**Since upgrade Phase 2 browser sessions are not signed at all** (opaque
server-side records, ADR 0007); `JWT_SECRET_KEY` signs only short-lived media
tokens, so the historical value could at most have forged a playback link - and
it is refused everywhere.

**Owner's answers (2026-12-26):** `JWT_SECRET_KEY` was replaced. The owner
chose **not** to revoke the exposed 21st.dev API key; NovaFlow does not use it.
Neither blocks deployment any more; do not ask again. Assessment:
`docs/RELEASE_CHECKLIST.md` §7A.

### 1.3 The Phase 1 critical defects are fixed **[VERIFIED by test]**

Fixed in Phase 2 (`2028dd5`), each with a regression test that was confirmed to
fail beforehand. Kept here so the history is not lost and the patterns are not
reintroduced.

| Former defect | Location | Resolution |
| :-- | :-- | :-- |
| `json` used but never imported at module scope | `backend/analyzer.py` | Module-scope imports added; each frame now reaches exactly one terminal state (`audited` / `audit_failed`), so a failure can no longer read as a clean frame. |
| async `decode_token` called without `await` | `backend/projects.py` | `get_current_user` is async and awaits it; Phase 3 then centralised it in `auth.py`. |
| Remediation returned its input unchanged | `backend/audit_manager.py` *(file deleted in Phase 5)* | The disguised mock was removed in Phase 2; the whole module went in Phase 5. **Phase 8 resolved the scope question** (§9 q4) and built the reviewed proposal workflow; automated image generation is still **not** implemented, and `image_provider.NullImageProvider.generate` raises rather than returning anything. Do not re-add a stub that reports success. |

**Phase 4** connected the pipeline end to end: a validated job state machine,
real extraction/analysis stages, validated model output, and persisted results.
See `docs/PIPELINE_ARCHITECTURE.md`.

**Still true:** the pipeline has never been run against live AWS or Bedrock.
Every external service is mocked in tests, so detection accuracy is
**unmeasured** and no claim is made about it. See §3.

### 1.4 The README was rewritten in Phase 5 **[VERIFIED]**

`README.md` previously claimed LLaVA/Ollama analysis (no such code exists), Nova Act automation (not implemented), MongoDB GridFS as the primary store (orphaned), and Next.js 14 (it is 16.1.6), and published test credentials for users no seed script creates. Phase 5 replaced it with an account of the system that matches the code: the real storage layout, the real route surface, the real setup steps, and an explicit limitations section. The fabricated credentials table is gone.

**`docs/planning.md` is still NOT a description of the system** — it is an unimplemented design target (no Critic, no Step Functions, no HITL). Use `docs/PROJECT_AUDIT.md` for evidence, and note that the audit predates Phase 5, so files it cites as dead may no longer exist.

---

## 2. Verified architecture

### 2.1 Layout

```
Amazon Nova/                         <- project root (flattened in Phase 0; holds .gitignore)
├── backend/          FastAPI API + durable worker, Python modules + tests/
├── frontend/         Next.js frontend (upgrade Phase 1) — see frontend/README.md
├── DESIGN.md         authoritative visual specification (approved 2026-12-13)
├── infra/            CloudFormation storage template + IAM policy template (not deployed)
├── docs/             planning.md (aspirational) + the audit deliverables
└── scripts/          Local setup, model download, smoke and journey checks
```

`frontend_backup/` (72 files) was deleted in Phase 5 after confirming zero references. **`frontend/` (61 tracked files) was deleted in upgrade Phase 0 (2026-12-13)** for a complete redesign; it survives in Git history at `9b99f6a`, and `docs/FRONTEND_MIGRATION.md` preserves its API contract, journeys and acceptance criteria.

**The root prototype is gone (2026-12-22 audit).** `analyzer_nova.py`, the root `prompts.py` and `test_frame.jpg` were removed: the CLI used a raw boto3 client with no timeouts and the unverified InvokeModel body, and is superseded by `python backend/analysis_provider.py IMAGE --bedrock` (Converse, validated). `test_frame.jpg` was a third-party promotional image. History keeps all three (`e059a9c`).

### 2.2 Stack **[VERIFIED from source]**

- **Frontend (upgrade Phase 1):** Next.js 16.5.1 (App Router), React 19.3.1, TypeScript 6.0.3 `strict` (7.x is refused by `eslint-config-next`'s peer range), Tailwind CSS 4.3, Radix UI, `zod/mini` 4.6 (`jitless`, via `lib/zod.ts` only), lucide-react; Vitest + Testing Library; Playwright + axe. ADR 0002. Routes: `/`, `/status` (live health), `/dev/components` (development only). Commands and rules: `frontend/README.md`. *(The dashboard removed on 2026-12-13 was Next.js 16.4.2 / React 19.2.3.)*
- **Backend:** FastAPI 0.168 + Uvicorn, opaque server-side sessions in MongoDB (ADR 0007), PyJWT for media tokens only (python-jose removed in upgrade Phase 2), PyMongo's native `AsyncMongoClient` (Motor removed in upgrade Phase 11, ADR 0017), `boto3`.
- **AI:** Amazon Bedrock. The model is **configurable** via `BEDROCK_MODEL_ID`
  (default `amazon.nova-pro-v1:0`); it was a hardcoded constant until Phase 10.
  *(Docs elsewhere say "Nova 2 Pro"; the code default says `nova-pro-v1:0`. The
  naming question is still open — §9 q6 — but it is no longer a code edit.)*
- **Storage:** S3 for upload staging (`incoming/`, Phase 3, the only browser-writable prefix), finalized source videos (`sources/`), attempt-scoped frame JPEGs (`frames/{id}/a{attempt}/`), agent reels (`raw/`, retired), replacement images (`remediation-assets/`, Phase 9) and reconstructed outputs (`remediated/`, Phase 9) — one bucket named by `S3_BUCKET_NAME`; MongoDB for accounts (`novaflow.users`), video ownership plus upload/job state and the published-result pointer (`novaflow.videos`), **frame results (`novaflow.analysis_frames`, Phase 3, ADR 0009)**, job slots, worker heartbeats, projects and remediation records. DynamoDB `NovaFlowFrames`/`NovaFlowProjects` are **retired** - nothing writes them; definitions stay until an operator records the cutover. ⚠️ **Nothing writes to `sources/` except an upload** — a reconstruction's output is a separate object under its own video id. Local `backend/uploads/` is **read-only legacy** — pre-Phase-4.1 records only; new uploads never land there.
- **Video:** `ffmpeg-python` + the FFmpeg binary, 1 fps extraction.
- **Deploy:** **no deployment definition exists.** The only one, `frontend/amplify.yml` (AWS Amplify), was removed with the frontend. `backend/Dockerfile` exists with no deployment definition. **Two backend processes** now: the API (`uvicorn app:app`) and the worker (`python backend/worker.py`). Both run from the same image; neither has a deployment definition. §9 question 9 is still open.

### 2.3 Storage reality vs. documentation **[VERIFIED]**

The pipeline uses **S3 + DynamoDB** for media and frame metadata. **MongoDB holds user accounts (`novaflow.users`) plus video ownership and job state (`novaflow.videos`) — never video or frame bytes.**

**The second, dead pipeline is gone.** Phase 5 deleted `audit_manager.py`, `verifier.py` and `check_count.py` (the MongoDB/GridFS path): they were unreachable from the API and structurally unrunnable, because they read `meta["gridfs_id"]` and nothing in the repository ever wrote a GridFS frame or a `frame_metadata` document. `backend/tests/test_dependencies.py` now asserts those modules stay deleted and that **no backend module imports `gridfs`**, so the second store cannot reappear unnoticed. Do not reintroduce it without a decision.

### 2.4 Request flow **[VERIFIED — rewritten after Phases 3/4/4.1]**

The original audit's flow diagram described a pre-Phase-3 system (unauthenticated
uploads to local disk, mocked `/submissions`). That is no longer accurate. Current
surface — **50 paths, 55 operations** after upgrade Phase 3 (re-counted from
OpenAPI 2026-12-18; the diagram below predates Phase 3 - the video routes are
in `docs/architecture/API_CONTRACTS.md`; full
inventory in `docs/architecture/API_CONTRACTS.md`):

```
Browser (:3000)
  ├─ POST /auth/signup|login ──► MongoDB novaflow.users (Argon2id, rate-limited)
  ├─ GET  /auth/me
  ├─ POST /upload-reel ───────► S3 sources/{id}/source.{ext} + ownership record
  ├─ POST /analyze/{id}[/retry] ► job queued DURABLY, then the API is done
  │                               (a separate worker process claims and runs it)
  ├─ GET  /health/live|ready|worker ► probes; live touches no dependency
  ├─ GET  /jobs/{id} ─────────► job state, stage, counts
  ├─ GET  /violations/{id} ───► DynamoDB NovaFlowFrames (paginated)
  ├─ GET  /submissions ───────► the caller's own videos
  ├─ GET  /uploads/{file}?access_token=… ► S3 stream, scoped media token
  ├─ /remediations/* (11 operations) ► propose, review, decide, build, check
  │        POST /{id}/asset   attach an owner-supplied replacement image
  │        POST /{id}/execute build a NEW output video from it (Phase 9)
  │        GET  /{id}/status  state + the OUTPUT's analysis + any verdict
  │        GET  /{id}/output  a short-lived scoped playback URL
  │        ⚠ /execute from `approved` with no asset is still 503: no image
  │          provider exists, and the record is left `approved`, not failed.
  ├─ /auth/* (8 operations) ► sign-up/in/out, session, me, password,
  │        revoke-others. HttpOnly cookie session + CSRF token (ADR 0007)
  └─ /projects (7 operations, MongoDB, private, revisioned - ADR 0008)
           the old marketplace paths answer 410 endpoint_retired

  ⚠ POST /execute — 501 Not Implemented (upgrade Phase 1). It used to call
                    Strands `Agent.run`, which does not exist (500 on every
                    call); browser automation left the scope (ADR 0005).
  ⚠ POST /projects/{id}/chat — retired (410) with the marketplace in upgrade
                    Phase 2. It once returned a FABRICATED "AI" reply.
```

**Every route that touches user data requires a valid server-side session (and,
for POST/PATCH, a trusted Origin plus the session's CSRF token) and an ownership
check.**
Unauthorized access returns **404, not 403**, so ids cannot be enumerated.

### 2.4.1 Frontend surface — HISTORICAL (removed 2026-12-13)

> **There is no frontend now.** This subsection describes the client that was
> removed in upgrade Phase 0. It is kept because its *rules* (no fabricated
> panels, no control wired to `POST /execute`, capabilities that do not exist
> are stated as unavailable) bind the replacement. Full detail:
> `docs/FRONTEND_MIGRATION.md`. File references below (`frontend/README.md`, etc.) exist
> only in Git history at `9b99f6a`.

Three routes only — `/`, `/login`, and the generated `/_not-found`. The shell
at `/` switches views in client state, so no view below it is deep-linkable.

| View | Endpoints it calls | Role |
| :-- | :-- | :-- |
| `/login` | `POST /auth/login`, `POST /auth/signup` | public |
| Dashboard | `/upload-reel`, `/analyze/{id}`, `/analyze/{id}/retry`, `/jobs/{id}`, `/violations/{id}` | agent |
| Your Videos | `/submissions` | agent, client |
| Audit detail | `/jobs/{id}`, `/violations/{id}`, `/analyze/{id}`, `/analyze/{id}/retry` | agent, client |
| Compliance Log | `/submissions` | agent, client |
| Infrastructure | `/health/worker` | agent |
| Account | `/auth/me` (via the auth context) | agent, client |

**Every fabricated panel was removed in Phase 7**, each with a regression
test asserting the specific invented strings cannot return. The worst was
`ProjectDetailView`'s unconditional "AUDIT PASSED / verified by NovaFlow
Neural Agent #xyz / Compliance & quality standards met" card, rendered for
every video regardless of job state — a direct violation of the rule in §5
that an incomplete or failed analysis must never be labelled compliant.
`frontend/README.md` lists all of them.

Three panels now state that a capability does not exist rather than
simulating it: custom audit instructions / brand rules (the route behind it,
`POST /execute`, returns placeholder text — §9 q7), account management (no
endpoint exists; signing out does not revoke the token), and per-worker
telemetry (`/health/worker` infers from the queue; it does not contact the
worker). **Do not wire a control to `POST /execute`** — it answers 501 until Phase 6.

Not deep-linkable views, a detail view that loads once instead of polling, and
client-side-only search over the already-fetched list are known limitations —
see `frontend/README.md` "Known limitations".

### 2.5 Known architectural inconsistencies **[VERIFIED]**

- **Bounding-box schemas (partly resolved):** `backend/prompts.py` uses `bounding_box: [ymin,xmin,ymax,xmax]` and the (now removed) frontend consumed that array form (`HUDView.tsx`), so it is the contract. The `box_2d` variant died with `audit_manager.py`; `detections.parse_frame_analysis` still tolerates it on input. ⚠️ `.agent/skills/video-audit/SKILL.md` still documents `{x,y,width,height}` + `timestamp_ms` and **is wrong** — correcting it is Phase 10.3.
- ~~**Bucket mismatch**~~ **RESOLVED in Phase 5.** `infra/init_s3.py` and `infra/iam_policy.yaml` — which created and granted the unused `brand-guardian-*` buckets — were deleted. `infra/cloudformation/storage.yaml` is now the only provisioning path and provisions the bucket the code actually uses, and `infra/iam_policy_least_privilege.json` is the only policy. It covers DynamoDB.
- ~~**Env var collision**~~ **RESOLVED in Phase 5.** `MONGO_URI` died with `audit_manager.py`; `MONGODB_URL` is the only connection-string variable, and a test asserts no module reads the old name or hardcodes a connection string.
- ~~**`requirements.txt` omissions**~~ **RESOLVED in Phase 2**; every direct import is declared and pinned, and `test_dependencies.py` asserts it. Phase 5 removed `Pillow`, whose only importer was the deleted `audit_manager.py`. ⚠️ Phase 8 did **not** re-add it: nothing builds an inpainting mask, because no provider consumes one. **A real image provider must re-add and pin it** — see `docs/REMEDIATION.md` §6 step 3.

---

## 3. Commands

### Verified working **[VERIFIED 2026-10-20, Phase 5]**

A `.venv` exists at the repository root with the backend dependencies installed.
Use the venv interpreter for the backend. Frontend commands (Node
`^22.22.2 || ^24.15.0 || >=26.0.0`, 24 recommended; run in
`frontend/`; measured 2026-12-14 in upgrade Phase 2):

```bash
npm ci
npm run lint && npm run format:check && npm run typecheck
npm test                        # Vitest: 274 tests (2026-12-22 audit)
npm run test:e2e                # Playwright, backend MOCKED: 56 passed, 2 skipped (device-specific)
npm run test:e2e:integration    # Playwright vs the REAL backend: 32 passed - Phase 3 adds Moto, the
                                #   fixture provider and worker processes (README walkthrough env) (API on :8000 with
                                #   raised per-address limits + an API on :8001 whose MongoDB
                                #   is unreachable; exact commands in README "Tests")
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run build   # required for build AND start
```

```bash
git rev-parse --show-toplevel                      # ALWAYS run before committing
python -m py_compile backend/*.py scripts/*.py

# Install / resync the venv from the hashed universal lock (ADR 0004;
# update procedure: docs/security/DEPENDENCY_SECURITY.md §7):
uv pip sync -p .venv/Scripts/python.exe backend/requirements-dev.lock
#   or without uv: ./.venv/Scripts/python.exe -m pip install --require-hashes -r backend/requirements-dev.lock

# Backend tests — measured 2026-12-13 (upgrade Phase 1 backend corrections):
#   PRE-DEPLOYMENT (2026-12-24): 1909 backend passed, 0 skipped;
#   Vitest 306.
#   PRODUCT CLOSURE (2026-12-24): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1886 passed, 0 skipped; Vitest 300;
#   integration Playwright 40.
#   QUALITY AUDIT (2026-12-22, clean clone, Python 3.11): with a disposable
#   mongo:7 AND NOVAFLOW_REQUIRE_INTEGRATION=1 1780 passed, 0 skipped
#   (MONGODB_TEST_URL must name a database, e.g. .../novaflow_pytest).
#   UPGRADE PHASE 12 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1577 passed, 0 skipped, 0 warnings.
#   UPGRADE PHASE 11 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1574 passed, 0 skipped, 0 warnings, 92%.
#   UPGRADE PHASE 10 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1566 passed, 0 skipped, 93% coverage.
#   ⚠ Restart `next start` after `npm run build`: a running server keeps
#   the old chunk manifest and changed pages fail to load.
#   UPGRADE PHASE 9 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1550 passed, 0 skipped.
#   UPGRADE PHASE 8 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1531 passed, 0 skipped.
#   UPGRADE PHASE 7 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1523 passed, 0 skipped.
#   UPGRADE PHASE 6 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1514 passed, 0 skipped.
#   UPGRADE PHASE 5 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1501 passed, 0 skipped, 93% coverage.
#   ⚠ Run pytest in a shell WITHOUT the local stack's env (S3_BUCKET_NAME
#   etc.): sourcing it makes 28 upload tests fail on bucket names.
#   UPGRADE PHASE 4 (2026-12-19): with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1466 passed, 0 skipped, 93% coverage.
#   UPGRADE PHASE 3 (2026-12-19, after the Checkpoint B review): without
#   MONGODB_TEST_URL 1370 passed, 56 skipped; with a disposable mongo:7 AND
#   NOVAFLOW_REQUIRE_INTEGRATION=1 1426 passed, 0 skipped, 1 warning, 93%
#   coverage. Why 1416 -> 1338 -> 1426: docs/DEVELOPMENT_STATE.md item 1.
#   UPGRADE PHASE 2 (2026-12-15): without MONGODB_TEST_URL 1368 passed,
#   48 skipped; with a disposable mongo:7 1416 passed, 0 skipped, 1 warning,
#   93% coverage - on Windows and Linux (Docker), Python 3.11 and 3.14.
#   Upgrade Phase 1 figures:
#   without MONGODB_TEST_URL: 1233 passed, 29 skipped, 1 warning
#   with a disposable mongo:7: 1262 passed, 0 skipped, 1 warning, 93% coverage
#   (39 requires_mongodb + 46 requires_ffmpeg all passed). 1260 (before the
#   2 review-route tests) on Windows 3.11/3.14 and Linux (Docker) 3.11/3.14,
#   each installed from the lock.
#   The 1 warning is FastAPI 0.146.0 importing a deprecated OpenTelemetry
#   module (docs/security/DEPENDENCY_SECURITY.md §5) - not our code.
# Upgrade Phase 0 baseline: 1218 passed / 29 skipped; 1247 with mongo:7.
# Earlier note (Phase 10): 1212 passed, 26 skipped in 53.10s
#   The 26 remaining skips ALL need MONGODB_TEST_URL. A skip is NOT a pass.
#   FFmpeg 9.0.1 is now installed on this host, so the 29 formerly-skipped
#   FFmpeg tests RUN: 46 are marked requires_ffmpeg today (the file grew in
#   Phase 9.1). Before Phase 9.1 this read 1111 passed / 55 skipped, where
#   the 55 were 26 MongoDB + 16 extraction + 13 reconstruction.
./.venv/Scripts/python.exe -m pytest backend/tests -q
./.venv/Scripts/python.exe -m pytest backend/tests -m requires_ffmpeg -q   # 46 tests

# Coverage (Phase 10.1; pytest-cov is in requirements-dev.txt)
cd backend && ../.venv/Scripts/python.exe -m pytest tests -q \
    --cov=. --cov-branch --cov-report=term-missing      # 90% statements
```

The removed frontend's 391 Vitest tests and 52 Playwright tests went with it
(2026-12-13). Their acceptance criteria are in `docs/FRONTEND_MIGRATION.md` §4.

### Requires prerequisites this host lacks **[UNVERIFIED]**

```bash
cd backend && uvicorn app:app --host 0.0.0.0 --port 8000   # needs MongoDB + AWS
pytest -m requires_mongodb                                 # needs MONGODB_TEST_URL

# CLI utilities — require the FFmpeg binary, which IS now installed here
# (9.0.1), but these entry points still need AWS credentials and a reachable
# MongoDB, so they remain unverified end to end.
cd backend && python extractor.py <video.mp4>   # probe + extract locally (Phase 3: no AWS)
cd backend && python migrate_frames.py --verify  # legacy DynamoDB frame rows (read-only)
# analyzer.py and video_stitcher.py were DELETED in upgrade Phase 3 (ADR 0009).
cd backend && python recover_jobs.py            # dry run; --apply to requeue
cd backend && python worker.py                  # the durable worker
cd backend && python worker.py --status         # queue depth; needs MongoDB
```

### Does not exist **[VERIFIED 2026-10-23]**

- ~~**No CI.**~~ **ADDED in Phase 10.2.** `.github/workflows/ci.yml`
  (backend on Python 3.11/3.14 with FFmpeg and a MongoDB service) and
  `.github/workflows/security.yml` (pip-audit, gitleaks over the full history
  and working tree). **[VERIFIED 2026-12-13 via `gh run list`]** both have run
  on GitHub Actions; CI on `9b99f6a` (run 41297828697) passed including Python
  3.11 and the MongoDB tests. The frontend/Playwright CI jobs and the `npm
  audit` job were **removed with the frontend** in upgrade Phase 0 — the
  scheduled `npm audit` had been failing since 2026-11-23 on new Next.js
  advisories. **Upgrade Phase 1 restored them** for the new frontend
  (`frontend` on Node 22/24, mocked `e2e`, `e2e-integration` against a real
  backend + MongoDB, and a blocking `npm audit --omit=dev`) — validated locally
  with actionlint; not yet run on GitHub until the Phase 1 push.
- ~~**No end-to-end test exists.**~~ **Upgrade Phase 1** added Playwright
  journeys for `/` and `/status` and **one test against a live local backend**
  (`e2e/integration/real-backend.spec.ts`, health endpoints only). There is
  still **no end-to-end test of the analysis pipeline**, and none against real
  AWS or Bedrock.
- **No backend linter or type checker is configured** — no `pyproject.toml`,
  `setup.cfg`, `.flake8`, ruff or mypy config. `requirements-dev.txt` holds
  pytest, pytest-asyncio, httpx and pytest-cov. **Do not claim a Python lint or
  type pass: there is no tool to run.** `python -m py_compile` and
  `pytest --cov` are the only Python-side checks that exist.
- `cfn-lint` is not installed, so `infra/cloudformation/storage.yaml` has only
  ever been validated structurally offline (YAML parse, resource types, and
  Ref/GetAtt/Condition resolution). `aws cloudformation validate-template` is an
  AWS API call and has not been run.

When a phase adds tests, run them and **quote the real output**. Never write "tests pass" without it.

### Environment on this machine **[VERIFIED 2026-10-23]**

Python 3.14.6 in `.venv` (Dockerfile targets 3.11 — mismatch) · Node v24.18.1 · npm 11.16.0 · Docker 29.8.0 · git 2.51.0 (`core.autocrlf=false` set locally) · gh 2.97.0 as `YushBytes` · **FFmpeg 9.0.1 INSTALLED** (`ffmpeg` and `ffprobe` both on PATH, gyan.dev essentials build) · **no MongoDB running by default** — Docker Desktop (29.8.0) can provide a disposable `mongo:7` container when started · no frontend.

⚠️ **That is this development host, not a deployment claim.** FFmpeg is a
**runtime prerequisite** of `extractor.py` and `reconstruction.py`: without the
binary, extraction and reconstruction fail at the subprocess boundary, which
is why `RECONSTRUCTION_ENABLED` exists and should be set false on a host that
lacks it. **No production or container environment has been verified to have
FFmpeg** — `backend/Dockerfile` has never been deployed (§9 question 9), and
nothing here says otherwise. Installing it locally only means the
`requires_ffmpeg` tests now run *here*.

---

## 4. Environment variables

**Names only — never write values into any file, commit, or report.** No `.env` exists on disk. `.env.example` at the repository root is the placeholder template; copy it to `.env` (git-ignored) and fill it in.

Security configuration (Phase 3, all via `backend/config.py`):

| Name | Required? | Default |
| :-- | :-- | :-- |
| `JWT_SECRET_KEY` | **Yes in production** (≥ 32 chars and ≥ the hash size; blocklisted placeholders rejected). Signs media tokens only | ephemeral random key in development |
| `NOVAFLOW_ENV` | No | `development` |
| `JWT_ALGORITHM` | No | `HS256` (HS256/384/512 only) |
| `SESSION_IDLE_MINUTES` / `SESSION_ABSOLUTE_MINUTES` | No | `1440` / `10080` (24 h idle, 7 days absolute; `ACCESS_TOKEN_EXPIRE_MINUTES` was removed in Phase 2) |
| `PROJECT_STORE_CUTOVER` | **Yes in production** (`none` or `verified`; refuses to start otherwise) | `none` in development |
| `RATE_LIMIT_PASSWORD` | No | `5/minute;20/hour` |
| `LOGIN_FAILURES_PER_ACCOUNT` | No | `10/15 minutes` (moving window, not a lockout) |
| `CORS_ALLOWED_ORIGINS` | No (set it in production) | `http://localhost:3000`; `*` rejected |
| `EXPOSE_API_DOCS` | No | `false` in production |
| `MAX_UPLOAD_BYTES` | No | `104857600` (100 MiB) |
| `ALLOWED_VIDEO_EXTENSIONS` | No | `mp4,mov,avi,webm,mkv` |
| `SELF_HOSTED_STORAGE` | No | `false`: production refuses `S3_ENDPOINT_URL`. `true` (ADR 0029, demo profile) allows a private-host endpoint and an https/loopback public endpoint |
| `S3_BUCKET_NAME` | **Yes in production** (Phase 5; validated against the S3 naming rules) | `novaflow-media` in development — a placeholder nobody owns, and **refused in production** |

Pre-existing application configuration:

| Name | Read at | Default in code |
| :-- | :-- | :-- |
| `AWS_REGION` | `aws_resources.aws_region()` only | `us-east-1` (falls back to `AWS_DEFAULT_REGION`) |
| `DYNAMODB_TABLE_NAME` | `aws_resources.frames_table_name()` only | `NovaFlowFrames` |
| `DYNAMODB_PROJECTS_TABLE` | `aws_resources.projects_table_name()` - read only by `migrate_projects.py` since Phase 2 | `NovaFlowProjects` |
| `MONGODB_URL` | `db.py` | `mongodb://localhost:27017` |
| `REMEDIATION_ENABLED` | `config.load_remediation_enabled()` | `true` (`false` makes every `/remediations` route 404) |
| `REMEDIATION_IMAGE_PROVIDER` | `config.load_remediation_image_provider()` | `none` (`nova-canvas` is accepted but **unimplemented**; anything else fails at startup) |
| `REMEDIATION_MIN_CONFIDENCE` | `config.load_remediation_min_confidence()` | `0.8` — the first code to read the figure `docs/planning.md` has specified since Phase 1 |
| `MAX_REMEDIATIONS_PER_VIDEO` | `config.load_max_remediations_per_video()` | `200` |
| `RECONSTRUCTION_ENABLED` | `config.load_reconstruction_enabled()` | `true` — **needs the FFmpeg executable**; set false without it |
| `RECONSTRUCTION_TIMEOUT_SECONDS` | `config.load_reconstruction_timeout_seconds()` | `300` |
| `REMEDIATION_WINDOW_SECONDS` | `config.load_remediation_window_seconds()` | `1.0` |
| `MAX_REMEDIATION_ASSET_BYTES` | `config.load_max_asset_bytes()` | `8388608` (8 MiB) |
| `REMEDIATION_LEASE_SECONDS` | `remediation_repo.execution_lease_seconds()` | `600` |
| `VERIFICATION_POLICY` | `config.load_verification_policy()` | `target_only` (`clean_output` also valid; anything else fails at startup) |
| `MONGODB_DB_NAME` | `db.py` | `novaflow` |
| `JOB_LEASE_SECONDS` | `video_repo` | `300` |
| `RECOVER_JOBS_ON_STARTUP` | `app.py` | `true` |
| `JOB_EXECUTION_MODE` | `config.load_job_execution_mode()` | `worker` in production, `inline` in development |
| `WORKER_POLL_INTERVAL_SECONDS` | `worker` | `5` |
| `WORKER_RECOVERY_INTERVAL_SECONDS` | `worker` | `60` (0 disables) |
| `WORKER_SHUTDOWN_GRACE_SECONDS` | `worker` | `30` |
| `RETRY_BACKOFF_SECONDS` / `_CAP_SECONDS` | `pipeline.retry_delay_seconds` | `30` / `600` |
| `READINESS_TIMEOUT_SECONDS` | `app.py` health probes | `3` |
| `AWS_CONNECT_TIMEOUT_SECONDS` / `AWS_READ_TIMEOUT_SECONDS` / `AWS_MAX_ATTEMPTS` | `aws_clients.client_config()` | `10` / `60` / `3` |

⚠️ **`AWS_MAX_ATTEMPTS` and `BEDROCK_MAX_ATTEMPTS` multiply.** Their product is the worst-case model invocations for one frame, and every attempt is billed. Raise one, not both.
| `API_URL` | `app.py:82` | `http://localhost:8000` |
| `BEDROCK_MODEL_ID` | `config.load_bedrock_model_id()` | `amazon.nova-pro-v1:0` — **set a regional inference profile (`us.amazon.nova-pro-v1:0`) where on-demand access is unavailable**, or real analysis fails with a non-retryable `ValidationException` on every frame. Validated at startup; each frame row and job records the id used. |
The three `NEXT_PUBLIC_*` variables (`NEXT_PUBLIC_API_URL`,
`NEXT_PUBLIC_MAX_UPLOAD_BYTES`, `NEXT_PUBLIC_ALLOWED_VIDEO_EXTENSIONS`) were
read only by the removed frontend and were **removed from `.env.example`** with
it (2026-12-13). ⚠️ Lesson to carry forward: any client-side upload limit only
*mirrors* `MAX_UPLOAD_BYTES` / `ALLOWED_VIDEO_EXTENSIONS`; narrowing the server
limits without updating the client's makes the UI advertise a limit the server
refuses. See `docs/FRONTEND_MIGRATION.md` §5.

AWS credentials come from the boto3 default chain, not from these variables. The JWT signing key is read from `JWT_SECRET_KEY`; it is no longer in the source.

**Storage contract (Phase 5).** Every AWS resource name resolves in exactly one place, `backend/aws_resources.py`, and the bucket resolves further into `config.load_s3_bucket()`. A second `os.getenv("S3_BUCKET_NAME", ...)` anywhere, or a second hardcoded `novaflow-media`, is a regression — `test_no_module_reimplements_the_bucket_fallback` fails on it. The table defaults are legitimate because they are the names `infra/cloudformation/storage.yaml` actually creates; the bucket default is not, because bucket names are globally unique, which is why production requires it explicitly. **There is no local-disk fallback for new uploads in any environment.**

`.gitignore` correctly covers `.env*`. **Never commit a `.env`.** When reporting, name variables and redact values.

---

## 5. Security posture

**Phase 3 and Phase 3.5 (2026-10-19) hardened this area. Full detail: `docs/SECURITY_AUDIT.md`; operator procedures: `docs/SECURITY_OPERATIONS.md`.**

**No live secrets exist in the repository** [VERIFIED] — pattern scans over the working tree and each phase diff found no AWS key ids, credentialed connection strings, API keys, or tokens, and no `.env` is on disk. A full Git-history scan is still outstanding (release checklist 2A.60).

### Conventions you must follow

- **Never hardcode a secret.** All security configuration is read through `backend/config.py`. There is no `auth.SECRET_KEY` any more, and a test asserts it never comes back.
- **`JWT_SECRET_KEY` is required in production.** `NOVAFLOW_ENV=production` without a valid key raises `ConfigurationError` and the app refuses to start. In development an ephemeral random key is generated per process, so local work needs no setup but playback links do not survive a restart (sessions do: they are server-side records).
- **Known-insecure values are blocklisted.** `config.KNOWN_INSECURE_SECRETS` permanently rejects the secret that used to be hardcoded, plus common placeholders, in every environment. Do not remove entries from that list.
- **Passwords use Argon2id** via `argon2-cffi`. Call `auth.hash_password` / `auth.check_password`; never add another hashing path. Legacy SHA-256 records migrate transparently on successful login.
- **Length policy belongs on signup, not login.** `SignupRequest` enforces a minimum; `LoginRequest` deliberately does not, or pre-existing accounts with short passwords would be locked out.
- **Roles come from stored account data, never from a request.** `config.VALID_ROLES` is the whole model (`client`, `agent`). Public signup always assigns `config.DEFAULT_SIGNUP_ROLE`; a `role` field in the body is ignored. The agent role is granted only by an operator updating MongoDB directly — there is no API for it by design.
- **Protect new routes with the shared dependencies** in `auth.py`: `Depends(get_current_user)` for authentication (it also enforces the CSRF token on unsafe methods), `Depends(require_roles("agent"))` for role limits. Do not write a per-router copy, and never accept a session credential any other way (ADR 0007).
- **Never weaken the session checks.** Validity (revoked, absolute expiry, idle window, `auth_epoch`) is checked in code on every request; the TTL index is cleanup only. A change that invalidates credentials (password, sign-out-others) must increment `auth_epoch` with a conditional write. `docs/security/AUTHENTICATION.md` §3 states exactly what revocation guarantees.
- **Never store the raw session token, log it, or expose it to JavaScript.** Only its SHA-256 digest is stored; the CSRF token stays in browser memory.
- **Argon2 work runs in the thread pool** (`hash_password_async` / `check_password_async` in routes). A synchronous hash in an async route stalls every request; a test proves it does not.
- **Check ownership for anything user-owned.** Use `app.require_video_owner` for videos; for projects put the predicate in the query (`project_repo.readable_by`, and `owner` on every write) and mutate only through `project_repo.conditional_update` (owner + lifecycle + revision). A missing ownership record is a **denial**, not a pass. Return **404, not 403**, so endpoints cannot be used to enumerate ids.
- **Never interpolate a client-supplied filename into a path.** `app._safe_extension` validates against an allowlist and the stored name is always server-generated (`vid_<8 hex>.<ext>`); the original survives only as display metadata.
- **Never return exception text to a client.** The catch-all handler in `app.py` logs the traceback and returns a flat `{"detail": "Internal server error"}`. Catch `BotoCoreError`/`ClientError` around AWS calls and return a generic 502.
- **Never log a password, hash, token, signing key, or model analysis body.** Log counts, ids, and exception *types*. Tests assert this.
- **Never put a secret in a `NEXT_PUBLIC_*` variable** — those are compiled into the browser bundle and are public.
- **A job is `completed` only when analysis finished AND its results were persisted.** Never set that state from anywhere but `pipeline.run_job`'s final transition, and never infer it on the client. An empty detections list means nothing unless `job.state === "completed"` - that distinction is the whole point of the state machine.
- **A reconstructed output is a first-class video record** (Phase 9), with its own `video_id`, owner and `s3_key` under `remediated/`. That is what lets the existing pipeline analyse it and the existing playback route serve it with no special case. ⚠️ **Never write a reconstruction over its source**: the key is built from a freshly minted output id, `reconstruction.reconstruct` refuses if asked to write over its own input, and a test asserts the source object's bytes are unchanged after a run.
- **Only `verification.py` may set `verified` or `verification_failed`** (Phase 9), and only from the OUTPUT video's **persisted** analysis with at least one audited frame. A completed job that audited nothing, a failed job, a job still running, and a storage failure reading the results are each explicitly NOT evidence — they produce `pending`/`inconclusive`, never a pass. **Never use the original video's analysis as evidence about the output.**
- **Keep the three verification facts apart** (Phase 9): `target_resolved`, `policy_passed` and `other_findings` answer different questions, and `null` for the first two means "no verdict", not `false`. "The logo is gone" is not "the video is fine".
- **Reconstruction refuses rather than guesses.** No bounding box, a malformed or too-small region, a timestamp past the clip's duration, or a zero-length window each fail terminally with a safe message. Never invent a region, a default window, or a whole-frame fallback.
- **Call it a scaled overlay, never seamless.** It conceals the approved region with hard edges; it does not inpaint, match grain, or track motion. A frontend test asserts "seamless" and "inpaint" never appear.
- **Never collapse the remediation states into one flag** (Phase 8). `proposed` is not approved, `approved` is not generated, `asset_ready` is not a changed video, `applied` is not compliant. **Only `verified` may be called compliant**, and it is reachable only from `verifying` — i.e. only after a completed re-analysis whose persisted results support the claim. `remediation_repo.view` answers this once in `is_compliance_claim`; never re-derive it from the state string. A `verification_failed` record is NOT clean.
- **Do not add a Nova Canvas adapter without verifying the payload schema** against authoritative Bedrock documentation (§9 q4, `docs/REMEDIATION.md` §6). `image_provider.NullImageProvider.generate` raises and never returns an image; a provider that returned its input, a placeholder, or a fabricated success would reintroduce the exact defect Phase 2 removed. A test is named for it.
- **Treat provider output as untrusted.** `image_provider.validate_image_bytes` derives the content type from the bytes and ignores the provider's declaration; a 2xx response is not evidence of an image.
- **Re-read and re-fingerprint a finding before acting on a remediation.** A proposal addresses a finding positionally and a re-analysis overwrites the frame row, so a stale proposal must become `superseded` rather than be approved or executed.
- **Add new job states to `job_state.py`'s transition table**, not as free-text. `video_repo.transition` validates every move and is conditional on the current state, which is what prevents two workers advancing one job.
- **Report named stages, never percentages.** The frame total is unknown until extraction finishes, so any earlier percentage is invented.
- ⚠️ The four **Frontend:** rules below were written for the removed client; the **rules bind the replacement**, but the files they name (`app/lib/jobs.ts`, `app/lib/api.ts`) exist only in history. `docs/FRONTEND_MIGRATION.md` §3 restates them.
- **Frontend: derive every status from `app/lib/jobs.ts`** (Phase 7). `verdictFor` is the single place that decides whether an audit may be described as clean, and it refuses to for any state but `completed`. Four views share it; a view that re-derives a verdict locally is how the unconditional "Audit Passed" card happened. `jobStateOf` reads an unrecognised status as `uploaded` — the state that claims the least — rather than rendering it raw.
- **Frontend: a missing model field stays missing.** `formatConfidence` returns null when the model reported no confidence, and the UI prints "Not reported". A rendered `0%` asserts certainty the model never expressed. Same for `risk_level`: an unrecognised value is shown verbatim, never mapped to a severity it may not mean.
- **Frontend: never log a request URL.** `app/lib/api.ts` carries the same rule as `backend/logging_setup.py` — a playback URL has a media token in its query string, so a logged target leaks a credential to the browser console. Errors carry a status and a message.
- **Frontend: never auto-retry an upload or an analysis start.** A repeated upload stores a second copy; a repeated analysis bills the model again per frame. Retry is always an explicit user action. Polling is scheduled only after the previous request settles, so requests cannot overlap.
- **Treat model output as untrusted.** Parse it through `detections.parse_frame_analysis`. A missing confidence or an invalid box must stay absent rather than being defaulted - a fabricated `0.0` is worse than nothing.
- **A pipeline stage must raise, not return `None`, on failure.** `extractor.ExtractionError` messages are shown to the video's owner, so they must carry no path, bucket, or exception text.
- **Media access uses a scoped token.** A browser `<video>` element cannot send an `Authorization` header, so `GET /uploads/{file}` takes a short-lived token (`MEDIA_TOKEN_TTL_MINUTES`, default 15) bound to one `video_id`. Session tokens and media tokens are not interchangeable.
- **Never log a full URL or request target.** Playback URLs carry a token in the query string. `backend/logging_setup.py` redacts sensitive query values on the request-emitting loggers; if you add a logger that prints a URL, register it there. Log `request.url.path`, never `request.url`.
- **Build every boto3 client through `aws_clients`** (Phase 6). A bare `boto3.client(...)` has no timeout, and an unbounded call keeps a dead-in-the-water worker heartbeating so its job is never recovered — the timeout is what makes the lease mean anything. `test_no_module_builds_an_unconfigured_boto3_client` fails on a direct call.
- **Classify a failure before retrying it.** Only a failure that could succeed later is retryable: a timeout, a throttle, an unreadable frame table. A missing object, an over-size object, or an unreadable video is deterministic and must fail immediately — retrying bills three times for the same answer. `source_store` carries an explicit `retryable` flag set **at each raise site**, never inferred from the message.
- **A retry must set a backoff.** `video_repo.schedule_retry` sets `not_before`; without it the worker reclaims the job on its next poll and spends the whole attempt budget within seconds of a blip. The recovery sweep skips a job whose `not_before` is in the future, so one failure cannot increment `attempt` twice.
- **Never make `/health/live` depend on an external service.** If it did, a brief MongoDB outage would fail every replica's liveness probe and get them all restarted — turning degradation into guaranteed downtime. Readiness is where dependencies belong, each under a finite timeout.
- **Rate-limit new credential-style endpoints** by adding a rule in `rate_limit.build_credential_rules`. Use middleware, not a route decorator: a decorator runs after request validation, so a malformed body bypasses the counter entirely (measured, see `rate_limit.py`). Counters are per-process.
- **Never trust `X-Forwarded-For`** unless `TRUSTED_PROXY_COUNT` is set to the real proxy depth; read the chain from the right, never the client-controlled left.
- **Database initialization must stay non-destructive.** `backend/db_init.py` detects duplicates before creating a unique index, reports counts only (never usernames), and skips rather than failing. Never delete or merge accounts to make a migration succeed.
- **Usernames are matched exactly.** Do not add trimming or case-folding on read: existing `" alice"` / `"Alice"` records would become unreachable. New signups reject surrounding whitespace instead.

### Known remaining gaps

- ~~**Rate limiting is per-process.**~~ **Shared since upgrade Phase 11** (`shared_limits.py`, MongoDB, production default); the per-account login-failure budget is shared too. Fixed windows allow up to 2x a limit across a boundary.
- ~~**No token revocation.**~~ **Fixed in upgrade Phase 2** (ADR 0007): server-side sessions revoke on logout, password change and sign-out-others; a request already authorized when revocation commits may still finish. No email service, so no verification, email change or password reset.
- **Media tokens travel in URLs.** Redacted from this process's logs, but still reach browser history, `Referer`, and any proxy/CDN log — which this application cannot redact.
- ~~**Analysis runs in an in-process `BackgroundTasks` worker**~~ **ADDRESSED in Phase 6.** Execution moved to a separate polling worker (`backend/worker.py`) over the MongoDB `videos` collection, which was already a durable queue (conditional claim, lease, fencing token, bounded attempts). Acceptance is a database write made **before** the API responds, so an accepted job survives an API restart, and recovery sweeps run inside every worker on an interval rather than only at API startup. Remaining honest limits: delivery is **polled, not pushed** (default 5s); execution is **not at-most-once**, so an interrupted job re-runs from the start and re-bills Bedrock for frames already analysed; with every worker down nothing sweeps until one starts; and there is **no backpressure** — `/health/worker` exposes queue depth but nothing throttles on it. **No worker has run against real infrastructure and no process has been SIGKILLed** — crash recovery is verified as logic, not observed behaviour.
- ~~**Source videos live on the application host's local disk**~~ **FIXED in Phase 4.1** — they are in S3 under `sources/`, which is what lets any worker on any host run any job.
- **Frame sampling is 1 fps**, so a violation visible for under ~1 second can be missed.
- ~~**There is no brand-rule configuration**~~ **Upgrade Phase 4 added versioned brand policies** (ADR 0010); audio rules are stored but not checked, and there is still no legal/regulatory evaluation.
- **Pre-Phase-3 uploads have no ownership record** and are therefore inaccessible. The uploader was never recorded, so it cannot be recovered from the data. Options in `docs/SECURITY_OPERATIONS.md` §6.
- **AWS hardening is a template, not applied.** `infra/iam_policy_least_privilege.json` still has `${PLACEHOLDER}` values an operator must substitute, and `infra/cloudformation/storage.yaml` — which does express the bucket hardening (public-access block, SSE-S3, versioning, TLS-only policy, lifecycle) — **has never been deployed**. The bucket naming conflict was resolved in Phase 5 (§2.5), but nothing in AWS has been verified.
- ~~**Real-MongoDB integration tests are unverified.**~~ **Executed** in CI against a `mongo:7` service since `9b99f6a` (run 41297828697), and locally in upgrade Phase 0 against a disposable container (see §11). Run `pytest -m requires_mongodb` with `MONGODB_TEST_URL` set to a disposable database.
- Upload validation does **not** prove a file is a safe video; there is no content scanning.
- **Hiding a frontend control is not authorization.** Role-based navigation is presentation only; the backend remains the sole authority, and Phase 7 added tests that say so explicitly so the nav filter is never mistaken for an access check.

When working in this repo: never print a secret value, never commit one, and if you find one, report its **file and variable name** with the value redacted and recommend rotation — do not delete user files or change cloud permissions yourself.

---

## 6. Phase workflow — mandatory rules

Work proceeds phase by phase per `docs/IMPLEMENTATION_ROADMAP.md`. Every session must follow these:

1. **Work only on the current assigned phase.** Do not pull work forward, even when it looks trivial.
2. **Inspect the relevant existing code before modifying it** — the file and its callers.
3. **Preserve working behavior.** Avoid rewrites. Do not replace a working component because another technology is available.
4. **Implement real functionality.** Never present a mock, hardcoded value, or silent fallback as genuine AI output. Two patterns are the ones to never reintroduce: a function that returns its input unchanged while the caller records success (was `audit_manager.remediate_frame`, deleted in Phase 5), and a stub that returns `"Mock Response"` as if it were a plan (was `orchestrator.py`, deleted in upgrade Phase 1 with the browser-automation scope; `/execute` now answers 501). A third, `projects.ai_chat`'s fabricated "AI detected minor lighting issues" reply, was replaced by a 501 in upgrade Phase 1. If something cannot be implemented, leave it visibly unimplemented and say so.
5. **Write or update tests for every meaningful change.**
6. **Run relevant tests, lint, type checks, and builds** when applicable.
7. **Review the final diff** for regressions, secrets, generated files, and accidental changes.
8. **Report exact verification results and remaining blockers**, quoting real command output.
9. **Never mark an acceptance criterion complete without evidence.** "The code exists" is not evidence.
10. **Do not begin the next phase** until the current one is reviewed and explicitly accepted.
11. **Commit and push at each phase checkpoint**, subject to §7.
12. **Never force-push, amend published history, commit credentials, or silently overwrite unrelated changes.**

### Current phase status

Original-roadmap Phases 0 through 10.4 are **complete, committed, and pushed** (Phase 10 landed in `ea5b1c0` and `9b99f6a`; corrected 2026-12-13 — this line previously said Phase 10 was uncommitted). **Upgrade Phase 0** (2026-12-13) is described in §11.

| Phase | What landed |
| :-- | :-- |
| 0 | Repository correctly rooted, flattened, private, tracking `origin/main`. |
| 1 | Evidence-based audit and roadmap. |
| 2 | The four critical defects fixed, each with a regression test. |
| 3 / 3.5 | Authentication, authorization, ownership, upload handling; rate limiting, safe DB init, media-token log redaction, least-privilege IAM template. |
| 4 | End-to-end pipeline and job state machine. |
| 4.1 | Durable S3 source storage, worker leases, crash recovery, CloudFormation storage template. |
| 5 | Dead code removed, storage configuration reconciled to one contract, README rewritten. |
| 6 | Durable worker process, AWS client timeouts, retry classification with backoff, health/readiness probes, Scan replaced by Query on the request path. |
| 7 | Frontend connected to real compliance data; every fabricated panel removed; findings rendered for the first time; accessibility, TypeScript and API-layer cleanup. |
| 8 | Reviewed remediation workflow: proposal, owner approval, staleness detection, confidence gating, provider contract with a truthful unavailable state. **No image generated, no video modified.** |
| 9 | End-to-end correction from an owner-supplied image: validated asset storage, FFmpeg overlay reconstruction into a **new** video, output validation, re-analysis through the existing pipeline, and evidence-based verification. **Still no image generation; the original upload is never modified; FFmpeg was unavailable locally so its real-binary tests are skipped.** |
| 9.1 | FFmpeg 9.0.1 installed, so the real-binary tests ran for the first time. Three genuine defects fixed: an undecodable image made FFmpeg **block** for the full 301s timeout and that timeout was classified retryable; every happy-path image fixture in the suite was itself that undecodable payload; and `fake_s3` left three modules pointing at a real boto3 client, so 9 extraction tests called real AWS. Suite: 1169 passed / 26 skipped in 54.51s, down from 969s. |
| 10.1 | Playwright introduced (52 tests, 5 journeys) plus 18 backend tests for the `recover_jobs` dry-run boundary and 4 for a crash the browser found. Coverage measured: backend 90% statements, frontend 96.59%/89.78% branch. |
| 10.2 | CI and security workflows added (never yet run remotely). `next` 16.1.6 -> 16.4.2 clears a CRITICAL advisory; the **shipped** npm tree is now at 0 vulnerabilities. Full git-history gitleaks scan: 15 commits, no leaks. Three Python advisories assessed as present-but-not-exploitable. |
| 10.3 | `.agent/skills/video-audit/SKILL.md` corrected (it documented a bounding-box schema and a `timestamp_ms` field the code never used); README test/version/CI claims corrected; §9 q5 resolved. |
| 10.4 | Release checklist assessed against evidence; readiness recommendation recorded. |

**Phase 5 detail.** Deleted: the orphaned MongoDB/GridFS pipeline (`audit_manager.py`, `verifier.py`, `check_count.py`), `debug_probe.py`, `aws_config.py`, `frontend_backup/` (72 files), the stray `frontend/Video Compliance Dashboard/`, the orphan `/agents` and `/logs` duplicate routes, `infra/init_s3.py`, and `infra/iam_policy.yaml` — 82 files. `S3_BUCKET_NAME` is now required in production and validated; `MONGO_URI` and `Pillow` are gone with their only consumer. Regression tests assert the deleted modules stay deleted, that nothing imports `gridfs`, and that nothing reimplements the bucket fallback.

**Phase 7 detail.** Six views audited against the real route surface and
rewritten where they claimed more than the backend said. Removed: the invented
agent cluster and its metrics (`AgentsView`), the fabricated physical-security
"incidents" (`LogsView`), the unconditional "Audit Passed" card and its
companion fake telemetry (`ProjectDetailView`), the "VERIFIED" badge keyed to
a status the API never returns plus the LLaVA/Act-Agent filter tabs and the
"Post to Social" action (`ClientPortal`), the "Commander Niru" account screen
and the fake header indicators (`page.tsx`), the MDN placeholder video and the
"Network/Nodes" gauges (`HUDView`), and the false SHA-256/AES-256 footer and
non-functional role selector (`/login`). Added: `app/lib/jobs.ts` as the
single source of status and verdict wording, `app/components/ViolationList.tsx`
so a finding's description, severity, confidence, timestamp and frame are
visible at all (they previously existed only as half-second bounding-box
overlays), `app/components/ui/Feedback.tsx` for consistent loading/empty/error/
unavailable states, client-side upload validation against the configured
limits, abort-on-unmount throughout, and 189 new frontend tests. The API
client is now the only module reading `NEXT_PUBLIC_API_URL`. **No backend file
was modified** — `git diff` touches `frontend/`, the two READMEs, `.env.example`
and this file only.

**Phases 5 through 9 did NOT make the application production-ready.** Phase 5 made the architecture coherent; Phase 6 made job execution durable and removed a real class of data loss. Everything still open in §5 "Known remaining gaps" stands, and **nothing has ever run against real AWS or Bedrock** — no worker has run against real infrastructure and no process has been SIGKILLed, so crash recovery is verified as logic, not as observed behaviour.

**Phase 6 detail.** Execution split into two processes: the API queues durably and returns; `backend/worker.py` polls, claims under a lease, and runs. The durable queue is the existing MongoDB `videos` collection — **no SQS, no new AWS resource, no new IAM permission** (`docs/PIPELINE_ARCHITECTURE.md` §8.6 records why SQS was rejected). Also added: `backend/aws_clients.py` so every boto3 client has a finite timeout and a bounded retry budget (only `source_store` had one before); retryable-vs-permanent failure classification with exponential backoff via `not_before`; `/health/live`, `/health/ready` and `/health/worker`; and the per-video frame read moved from a full-table `Scan` to a key-based `Query`. The API response contract is unchanged in both execution modes, and a test asserts it.

**Phase 8 detail.** Resolved §9 q4 (see above) and built the review workflow
that question was blocking. New modules: `remediation_state.py` (12 states and
a validated transition table), `remediation.py` (proposal construction from a
persisted finding, fingerprinting, the confidence gate), `remediation_repo.py`
(MongoDB `remediations`, conditional owner-scoped writes), `image_provider.py`
(the provider contract plus `NullImageProvider`), `remediation_routes.py`
(7 routes), and `ownership.py` — `app.require_video_owner` moved there so the
new router reuses the ONE ownership check instead of a second copy (`app.py`
now delegates; external behaviour unchanged).

Also: `GET /violations/{id}` gained `detection_index` per detection (additive;
a test asserts the existing keys are unchanged), because `/violations`
flattens detections across frames so a client cannot otherwise address a
finding. `db_init` creates the new indexes non-destructively. A real bug was
found and fixed in the process: the analyzer stores bounding boxes as
`Decimal`, which `detections.BoundingBox.parse` rejects (it accepts only
int/float, because its input is model JSON) — so reading a stored box back
silently dropped it. `remediation._normalised_box` converts first.

**Phase 9 detail.** Resolved §9 q3 (see above). New modules:
`remediation_assets.py` (sniffed, bounded asset storage under a new private
prefix), `reconstruction.py` (one FFmpeg overlay pass; audio copied, duration
and dimensions preserved, output probed before anything trusts it),
`remediation_executor.py` (the claimed, leased service layer), and
`verification.py` (the only module that may set `verified` /
`verification_failed`, and only from the OUTPUT's persisted analysis).

Extended: the state machine gained `reconstructing` and the
`approved → asset_ready` edge; `remediation_repo` gained claim/lease/fencing
mirroring `video_repo`; `worker.py` drains the remediation queue in the same
loop and sweeps three recovery cases; `source_store.verify_key_belongs_to`
accepts two prefixes per video id (the invariant it protects is unchanged —
*the key names **this** video*); `aws_resources` gained
`remediation-assets/` and `remediated/`, with matching IAM and CloudFormation
lifecycle rules; four new routes (`/asset`, `/execute`, `/status`, `/output`).

~~⚠️ **FFmpeg was not installed on the development host**~~ **RESOLVED in
Phase 9.1.** FFmpeg 9.0.1 was installed and
`test_integration_ffmpeg_reconstruction.py` now **runs** — 25 tests, 25
passed. A real video *has* now been built by this code, and the overlay was
verified by sampling actual pixels: inside the window the region centre moved
from the source's `(253,253,0)` to `(219,38,38)`, the painted colour; before
the window, after it, and outside the region, the pixels are unchanged. The
source file is byte-identical afterwards (SHA-256 compared), and the output's
dimensions, duration (delta 0.000s) and audio stream are preserved.

**Phase 9.1 detail.** Installing FFmpeg exposed three real defects, each now
fixed with a regression test proven to fail without its fix:

| Defect | Where | Fix |
| :-- | :-- | :-- |
| An undecodable image made FFmpeg **block**, not fail. `-loop 1` on a padded PNG header consumed the full `RECONSTRUCTION_TIMEOUT_SECONDS` — measured at **301s** — and `_run` classifies a timeout as `retryable`, so all 3 attempts were spent on bytes that can never work. | `reconstruction.reconstruct` built the filter graph without ever probing the asset. | `probe_image` is now called **before** the graph is built. Refusal in ~0.1s, `retryable=False`, no partial output. `remediation_assets.validate_asset_bytes` independently probes at upload. |
| The test suite's `PNG` fixture *was* that payload — `b"\x89PNG\r\n\x1a\n" + b"\x00" * N` — so the whole remediation workflow was exercised with a file nothing could decode. | `test_remediation_execution.py`, `test_remediation_routes.py`, `test_reconstruction.py` | `conftest.real_png()` builds a genuine 16x16 PNG from `zlib`+`struct` (stdlib only, no Pillow, no committed binary); `conftest.real_jpeg()` is a real 224-byte JPEG. |
| **The suite made real AWS S3 calls.** `fake_s3` patched only `source_store._client`, but `analyzer`, `extractor` and `video_stitcher` bind `s3_client` at module scope. 9 extraction tests attempted a real `PutObject`, failing on `InvalidAccessKeyId`. Hidden for as long as those tests always skipped. | `tests/conftest.py` | The fixture now imports those three modules and binds the fake into each. `test_the_fake_s3_fixture_binds_every_module_scope_client` asserts it. **No charge was incurred and no object was written, but the suite had left the machine.** |

Also fixed: `test_a_short_ffmpeg_timeout_is_reported_not_hung` patched
`subprocess.Popen.wait` globally, which broke the ffprobe call that runs
*first* — it asserted a timeout it had never actually induced. The patch is
now scoped to the extraction process.

⚠️ **Still true after Phase 9.1:** no image is generated (the provider still
raises), the original upload is never modified, the overlay is a
**concealment** with hard edges — never call it seamless — and **nothing has
run against real AWS or Bedrock**. The 26 MongoDB integration tests remain
unexecuted.

~~**Phase 10 has not been started.**~~ *Stale — Phase 10 is committed (see the table above).*

⚠️ **Nothing in Phase 8 generated an asset or modified a video, and no code
path can.** `docs/REMEDIATION.md` §8 lists the four things Phase 9 must build,
in order, before any record may move to `verified`.

*Historical (the frontend has since been removed):* Deferred out of Phase 7: frontend views are not URL-addressable
(the shell switches views in client state), the audit detail view loads once
rather than polling, search and filtering are client-side over the
already-fetched list, there is still no end-to-end test from login to review
and no CI (Phase 10), and `.agent/skills/video-audit/SKILL.md` still documents
the wrong bounding-box schema (§2.5, Phase 10.3).

---

## 7. Git safety rules

- **Verify `git rev-parse --show-toplevel`** is the project root before every commit. See §1.1.
- **Stage explicitly by path.** Never `git add -A` / `git add .` — the stray Desktop repository still exists (§1.1).
- Read `git status` and `git diff --cached` before committing.
- `git fetch` and inspect remote state before pushing. On conflict, **stop and report** — never force.
- **Never force-push.** The remote's published history (rooted at `e059a9c`) must be preserved; local `main` descends from it, so a normal fast-forward push works.
- If a push fails for auth/network/permission reasons, **preserve the local commit** and report the exact error. Never claim work was pushed when it was not.
- Do not create another GitHub repository. Do not delete branches or rewrite history.
- `.gitattributes` sets `* text=auto eol=lf` (2026-12-22 audit, D-012): text is checked out with LF on every platform, so a fresh Windows clone passes `format:check`. The committed evaluation records under `docs/evaluation/` (and `backend/evaluation/real-v1.json`) are `-text` and stay byte-exact. Binary assets are declared binary.

---

## 8. Conventions

Observed in the existing code, for consistency. Several are **bad practices the roadmap replaces** — flagged as such; do not propagate them into new code.

**Backend (Python)**
- 4-space indent; module-level constants in `SCREAMING_SNAKE_CASE`; `load_dotenv()` at module top.
- boto3 clients are built at module scope — convenient for CLI use, but it makes testing harder and means no shared timeout config. New code should accept an injected client.
- Each pipeline module has an `if __name__ == "__main__":` CLI block with `sys.argv` parsing. Keep this; it is genuinely useful.
- `logging` is used throughout. **Use `logging` in new code.** (`safety.py`, the last `print()` user, was removed as dead code in the 2026-12-22 audit.)
- ⚠️ **Bare `except Exception` that logs and continues** is still common in the older modules, and was the direct cause of the §1.3 defects being silent. **Catch specific exceptions and record a terminal failure state.**
- Raw exception strings are **no longer** returned to clients: `app.py` has a catch-all handler returning a generic 500, and AWS errors become a generic 502. Keep it that way.
- Pydantic `BaseModel` for request/response schemas — follow this, and extend it to **validating AI model output**, which is currently unvalidated everywhere.

**Frontend (TypeScript/React) — HISTORICAL.** These describe the client removed on 2026-12-13. The replacement's conventions are set in Phase 1 under the rules in §11; the *principles* below (one API client, no `any`/`@ts-ignore`/browser modals, shared accessible feedback states, four states per data view, abort on unmount) are carried forward.
- Next.js App Router; `"use client"` on interactive components; default exports for components.
- Tailwind utility classes with a `cn()` helper. ~~Duplicated in four components~~ **RESOLVED in Phase 7** — `app/lib/utils.ts` is the only definition; import it.
- CSS custom properties for theming in `app/globals.css` (`--background`, `--primary`, `--accent`, `--critical`) — well structured; keep it.
- ~~`process.env.NEXT_PUBLIC_API_URL` inline at each call site~~ **RESOLVED in Phase 7.** `app/lib/api.ts` is the only module that reads it, and every request goes through that file's `requestJson` helper. Do not call `fetch` from a component.
- ~~**`any` types**~~ and ~~**`alert()` for errors**~~ were already gone before Phase 7; Phase 7 also removed the last non-null assertions, by making `isRenderableDetection` a type predicate that narrows `bounding_box`. **Do not reintroduce `any`, a browser modal, or `@ts-ignore`.**
- **Use the shared feedback primitives** in `app/components/ui/Feedback.tsx`: `LoadingPanel`, `EmptyState`, `ErrorBanner`, `UnavailablePanel`, `StatusBadge`. They encode the accessibility rules so a view cannot forget them — an error is `role="alert"`, a loading placeholder is labelled and `aria-busy`, and a status badge always carries a word so colour is never the only signal. "Nothing yet", "something went wrong" and "this is not built" are three different components on purpose.
- **Every data-backed view needs four states**: loading, empty, error (with a retry where the action is safe), and loaded. A view that renders nothing on an empty list is a defect — that was the old asset grid.
- **Abort on unmount.** Each view creates an `AbortController`, passes `signal` through the API client, and guards `setState` with a `cancelled` flag. ⚠️ In `HUDView` the abort is deliberately on a separate unmount-only effect, *not* the polling effect's cleanup: that cleanup also runs the moment the job turns terminal, which is exactly when the results fetch starts.

---

## 9. Unresolved questions

These block specific phases. Do not decide them unilaterally.

1. ~~Delete the dead MongoDB/GridFS pipeline?~~ **RESOLVED in Phase 5 — deleted**, per the recommendation recorded here. A regression test keeps it deleted.
2. ~~Keep MongoDB for users, or consolidate onto DynamoDB?~~ **Direction accepted 2026-12-13 (ADR 0006), implementation scheduled:** MongoDB is the system of record; **projects move to MongoDB in upgrade Phase 2**; per-frame results stay in DynamoDB until Phase 3 measures real requirements. Nothing has been migrated yet.
3. ~~Is video **reconstruction** in release scope?~~ **RESOLVED in Phase 9 — in scope, built from an owner-supplied replacement image, as a localized overlay over the approved region.** Decision record: `docs/REMEDIATION.md` §9. The output is a **new** video with its own id under `remediated/`; the original upload is never modified. ⚠️ It is a *concealment*, not a repair — hard edges, no grain matching, no motion tracking — and `reconstruction_method` is reported as `scaled_overlay` so nothing downstream can read more into it. **Never describe it as seamless.** Left open deliberately: chained corrections (a second remediation rebuilds from the original, not the first output) and promoting an output to replace its source.
4. ~~Is **remediation** (Nova Canvas) in release scope?~~ **RESOLVED in Phase 8 — in scope as a reviewed proposal workflow; automated image generation is NOT implemented.** Full decision record and rationale: `docs/REMEDIATION.md`. In short: the Canvas request schema could not be verified from anything in this repository (botocore types `InvokeModel.body` as an opaque blob — verified; the deleted `audit_manager.remediate_frame` admitted in its own comment that the schema was unconfirmed), and the roadmap forbids guessing a provider wire format. So Phase 8 built the proposal/approval lifecycle, the provider interface with its error contract, and a provider that truthfully reports itself unavailable. ⚠️ **Do not add a Canvas adapter without first verifying the payload schema against authoritative Bedrock documentation**, and do not re-add a mock: `test_remediation_provider.py` asserts the shipped provider raises rather than returning an image.
5. ~~Which bounding-box schema is canonical?~~ **RESOLVED in Phase 10.3 —
   the array form, `bounding_box: [ymin, xmin, ymax, xmax]`, normalized
   0-1000.** Verified end to end: `backend/prompts.py` requests it,
   `detections.BoundingBox.parse` validates it (and tolerates the legacy
   `box_2d` key and an explicit-keys object on *input* only),
   `GET /violations/{id}` returns it, and `HUDView.tsx:446-449` consumes it.
   `.agent/skills/video-audit/SKILL.md` documented `{x, y, width, height}` and
   a non-existent `timestamp_ms`; it was **wrong** and has been corrected.
   A box's width and height are differences between edges, never elements.
6. Correct model ID — `amazon.nova-pro-v1:0`, or a "Nova 2 Pro" id? Docs and code
   disagree. **Partially addressed in Phase 10:** the id is now configurable
   (`BEDROCK_MODEL_ID`, validated at startup, recorded on every frame row and
   job), so changing it is an operator action rather than a code edit, and a
   regional inference profile can be supplied where on-demand access is
   unavailable. **Still open:** which id this product should ship as its
   default. That needs confirmation against the Bedrock model catalogue for
   the target account and region — do not guess it.
7. ~~Is Nova Act / browser automation in scope at all?~~ **RESOLVED in upgrade Phase 1 — out of scope** (owner decision, ADR 0005). `automation.py` and `orchestrator.py` were deleted (a test keeps them deleted); `POST /execute` answers 501 until the Phase 6 agent layer exists. **Kept:** `strands-agents` (1.69.0, unimported until Phase 6) and `backend/safety.py` (its Bedrock Guardrails check is generic; its browser-specific `intercept_action` is inert). `backend/s3_trigger.py`, an unreferenced Lambda stub with no deployment definition, is unrelated to this decision and was not touched.
8. ~~Are the `brand-guardian-*` buckets in `infra/` intentional, or leftovers?~~ **RESOLVED in Phase 5 — leftovers.** No application code has ever read them. The two files that created and granted them (`infra/init_s3.py`, `infra/iam_policy.yaml`) were deleted. ⚠️ **No AWS bucket was touched.** If such buckets were ever created in a real account, deleting them there is a separate operator action.
9. Backend deployment target — ECS, Lambda, App Runner? *(The only deployment config — the frontend's Amplify spec — was removed on 2026-12-13, so nothing has one now.)* *(Phase 6 made this sharper rather than resolving it: there are now **two** long-running processes to place, the API and the worker. The worker is a plain process over MongoDB specifically so this decision stays open — it needs no managed queue. Lambda would not fit the worker as written, since it polls and holds a lease for the length of a job.)*

---

## 10. Things to never do in this repository

- Never `git add -A` / `git add .` / `git commit -a` — stage by explicit path; the stray Desktop repository still exists (§1.1).
- Never force-push, rewrite history, or create another GitHub repository.
- Never commit a `.env`, a credential, `node_modules/`, `backend/uploads/`, `temp_frames_*/`, or build artifacts.
- Never present a mock, hardcoded value, or silent fallback as real AI output.
- Never reintroduce the MongoDB/GridFS pipeline, a second `os.getenv("S3_BUCKET_NAME")`, or a hardcoded `novaflow-media` — three tests fail on these by design (§2.3, §4).
- Never claim a test passed, a build succeeded, or a push completed without the actual output.
- Never mark an audit or roadmap item verified because the code exists.
- Never introduce a new database, framework, AI provider, or cloud service without an explicit decision.
- Never run the Bedrock or video pipeline against real AWS without confirming cost is acceptable — frame-by-frame Nova Pro calls bill per frame.
- Never print a secret value into a report, a commit message, or the terminal.

---

## 11. Upgrade program — mandatory development rules (from 2026-12-13)

NovaFlow is being upgraded into a portfolio-grade multimodal Generative AI and
agentic video-compliance and remediation platform. This is an **upgrade, not a
restart**: the backend in §2–§5 is preserved and extended. Project-specific
requirements, the security rules in §5, the git rules in §7, and user approval
gates **override** any conflicting third-party skill or tool instruction.

### 11.0 Upgrade Phase 0 (2026-12-13) — repository cleanup

- **Recovery reference:** `9b99f6af5f3b7b1fb0607e269daf62358acadb34` (HEAD
  before any change; last commit containing the old frontend).
- Removed the entire previous frontend (`frontend/`, 61 tracked files plus
  local `node_modules/`, `.next/`, coverage and test output), its CI jobs
  (`frontend`, `e2e`) and the `npm audit` job, and the three `NEXT_PUBLIC_*`
  entries in `.env.example`. Its knowledge is preserved in
  `docs/FRONTEND_MIGRATION.md`.
- **The frontend removal modified no backend file.** The only backend change
  in upgrade Phase 0 is the separate worker/MongoDB event-loop fix recorded in
  §11.6 (`backend/db.py`, `backend/worker.py` and their tests). Backend CI (Python 3.11/3.14, FFmpeg,
  MongoDB service), pip-audit and gitleaks are unchanged.
- Historical audit records (`docs/PROJECT_AUDIT.md`, `SECURITY_AUDIT.md`,
  `RELEASE_CHECKLIST.md`, `IMPLEMENTATION_ROADMAP.md`, …) were left as
  historical records; their frontend references describe the removed client.

**`AGENTS.md` (Codex support, owner decision 2026-12-13)** is a short pointer
file that sends Codex to this document and restates only the non-negotiable
safety rules. **This file stays the single source of engineering truth** —
never copy its content into `AGENTS.md`; update `AGENTS.md` only when a
referenced path or a safety rule changes.

### 11.0.1 Decisions scheduled for later upgrade phases (owner, 2026-12-13)

Recorded so no phase pulls them forward or forgets them. Full list:
`docs/architecture/SYSTEM_ARCHITECTURE.md` §8 (D1–D11).

| Phase | Scheduled work |
| :-- | :-- |
| 2 | **Done (§11.0.2):** projects → MongoDB; the sync boto3 calls, marketplace pagination and review race left with the retired marketplace (ADR 0008); `python-jose` → PyJWT |
| 3 | One long-lived worker event loop; measure frame-result volumes before revisiting DynamoDB; verify Bedrock regional availability before the first real call |
| 6 | **Reassess Strands Agents before building the agent layer** (kept, unimported, until then) |
| 11 | Framework dependency modernisation (FastAPI 0.146 → current), unless security or compatibility forces it earlier |
| — | Nova Act / browser automation: **permanently out of the current product scope** (ADR 0005) |

~~The one test-run warning (FastAPI importing a deprecated OpenTelemetry
module)~~ is **gone since upgrade Phase 11** (FastAPI 0.168.3): fixed by the
upgrade, never suppressed. Keep it that way — no `filterwarnings` entries.

### 11.0.2 Upgrade Phase 2 (2026-12-14) - accounts, sessions, project workspace

Implemented through Checkpoint B; **not yet committed or accepted.**

- **Auth:** ADR 0007. Opaque sessions in `novaflow.sessions` (digest only),
  HttpOnly `SameSite=Strict` host-only cookie, 24 h idle / 7 d absolute, security
  epoch, Origin guard + session CSRF token, 503 (not 401) when MongoDB is down.
  Email sign-up with generated `usr_<hex>` account keys; legacy username sign-in.
  `docs/security/AUTHENTICATION.md`, `THREAT_MODEL.md`.
- **Projects:** ADR 0008 + `docs/architecture/PROJECT_PERSISTENCE.md`. MongoDB,
  private, keyset pagination, escaped search, revisioned conditional writes,
  archive/restore, no permanent delete; marketplace paths answer 410.
  `backend/migrate_projects.py` (dry run by default) - **no real migration run**.
- **Frontend:** sign-in/up, dashboard, projects list/detail/settings, account
  settings; TanStack Query keyed per account; nonce CSP on every page
  (`proxy.ts`); generated API types (`backend/export_api_types.py`, ADR 0003
  amendment).
- **Defects found and fixed on the way:** Argon2 blocked the event loop;
  HS384/512 accepted keys shorter than the hash; header overflow at 320 px (a
  Badge's `inline-flex` beat `hidden`); tab panel `aria-controls` pointed at
  nothing; programmatically opened dialogs lost focus on close; mocked e2e
  responses lacked `Access-Control-Allow-Credentials`. Final review added: the
  session query's focus re-check never fired (`staleTime: Infinity` with
  `refetchOnWindowFocus: true`), so a revocation elsewhere went unnoticed; a
  session ending mid-page now shows "Your session ended"; anonymous visitors are
  no longer re-checked on focus; the type generator now fails on unsupported
  shapes (and types upload parts as `Blob`); `PROJECT_STORE_CUTOVER` blocks a
  production start without a declared cutover; sidebar rows reflow under WCAG
  1.4.12 text spacing.
- **Still open:** manual screen-reader, Windows High Contrast, real browser
  zoom and text-spacing tests; credential rotation/revocation (owner);
  distributed rate limiting (Phase 11); ESLint 10 peer mismatch; FastAPI /
  OpenTelemetry warning (Phase 11).

### 11.0.3 Upgrade Phase 3 (2026-12-18) - core video pipeline

Checkpoint A approved M1-M9 with safeguards; implemented locally, **not yet
committed or accepted**. Authoritative docs: `docs/architecture/VIDEO_PIPELINE.md`,
`VIDEO_UPLOADS.md`, ADR 0009, `docs/operations/CLOUD_VALIDATION_PLAN.md`.

- **Frame results in MongoDB** (`frame_store.py` is the only reader/writer),
  keyed (video, attempt, frame); `published_attempt` moves only in the fenced
  completed transition. **Never read an unpublished attempt as the result.**
  `analyzer.py` and `video_stitcher.py` are deleted and test-guarded.
- **Uploads**: presigned POST to `incoming/`, finalize = HEAD + copy to the
  server-only `sources/` key + read-back; every source read is pinned
  (`source_store.identity_kwargs`). Moto does NOT enforce policies or copy
  conditions (measured) - never treat it as AWS evidence.
- **Pipeline**: async `run_job_async`; independent lease monitor (renewal,
  lost claim, cancel, archive); FFmpeg supervised without pipes; Bedrock
  **Converse** (`analysis_provider.py`) with SDK retries off; strict parsing;
  usage/stopReason recorded; reuse only by full input fingerprint from
  unpublished attempts; atomic per-account job slots (`job_slots.py`).
- **Worker**: one asyncio loop, heartbeats in `worker_heartbeats`, upload sweep.
- **Fixture provider** (`ANALYSIS_PROVIDER=fixture`) and `S3_ENDPOINT_URL` are
  refused in production; fixture output is labelled "Test provider - not
  Amazon Nova" in API and UI. Never present it as model output.
- **Routes**: project-scoped `/projects/{id}/videos`, `/videos/*`; the six
  id-only routes answer 410. CORS now allows DELETE (found by the browser suite).
- **Video ids** are 64-bit (`vid_` + 16 hex); legacy 8-hex ids stay valid.
- New config: see `.env.example` "Video pipeline" and `VIDEO_PIPELINE.md` §9;
  frontend `NEXT_PUBLIC_UPLOAD_ORIGIN`; production requires `FRAME_STORE_CUTOVER`.
- Defects found and fixed during the phase: retry of a completed analysis
  silently reused every frame (reuse now limited to unpublished attempts); job
  slots could be stolen in the window before `queued` (60 s reconcile grace,
  found by a cross-process test); CORS refused DELETE; startup with MongoDB
  down took ~40 s (now one ping); fake MongoDB ignored dotted `$set` paths;
  `video_stitcher` CLI would have read an empty store.
- **Still unverified:** any real AWS or Bedrock behaviour, pricing, detection
  accuracy; manual assistive-technology checks.

### 11.0.4 Upgrade Phase 4 (2026-12-19) - brand policy engine

ADR 0010. `brand_policy.py` (rule schema, validation, compilation, per-rule
evaluation; no I/O), `policy_repo.py` (only reader/writer of `policies` and
`policy_versions`), `policy_routes.py` (`/policies/*`, `POST
/projects/{id}/policy`). Rules: prohibited/required visual (model judgment),
media (measured from FFprobe), audio_content (never checked yet). A project
pins one immutable version; the job copies it at submission; it is part of
the reuse fingerprint and the published result. **Never** let an unchecked
rule read as passed, never call any outcome "compliant", never fall back to
the baseline when a pinned version cannot be loaded. Frontend: `/policies`,
`/policies/[id]` (rule editor, live validation preview, publish dialog,
versions), project settings assignment, workspace "Policy checks".

### 11.0.5 Upgrade Phase 5 (2026-12-19) - guideline documents and retrieval

ADR 0011. `documents.py` (parse with pypdf, chunk, BM25 + term coverage,
sentence excerpts, pattern suggestions; no I/O), `document_repo.py` (only
reader/writer of `documents`/`document_chunks`), `document_ingest.py` (worker,
leased, fenced), `document_routes.py`. Tenant filter is IN the query, never a
post-filter. Document text is data: never instructions, never sent to a model.
Suggestions go to a policy DRAFT only by owner action. **ADR 0019 (2026-12-21)**
adds free LOCAL semantic retrieval (`embeddings.py`, bge-small-en-v1.5 ONNX
at a pinned revision, every file SHA-256-verified, fail closed) fused with
BM25; `EMBEDDING_PROVIDER=local|none`. Never compare vectors from different
model ids, never show similarity as a percentage. Frontend: project
Knowledge tab, document reader, citations under each rule outcome.

### 11.0.6 Upgrade Phase 6 (2026-12-19) - bounded review workflows

ADR 0012. `agent.py` (deterministic planner, allowlisted typed tools, leased
executor in `agent_runs`, budgets, action-hash approvals, cancel/retry,
recovery) and `agent_routes.py`; the worker advances runs. **Never** let a
model or document text choose a tool, never execute a spend/create step
without an approval whose hash matches the current state, never add a tool
outside `agent.TOOLS`, never give the agent a path with fewer checks than the
user's route (proposals call `remediation_routes.propose_for_finding`).
Strands Agents was reassessed and is not used. `/execute` answers 410.

### 11.0.7 Upgrade Phase 7 (2026-12-19) - adaptive sampling and audio activity

ADR 0013. `extractor.scene_frames` / `merge_samples` / `coverage` /
`audio_activity`; FRAME_SAMPLING_PROFILE (default `fixed`). Frames carry
`sample_reason`; it and the profile are in the reuse fingerprint; results
publish `sampling` and `audio`. **Never** claim exhaustive detection, never
call sound activity "audio analysis" of content, never present the vision
model's reading of text as OCR. **ADR 0020 (2026-12-21)** adds LOCAL OCR
(RapidOCR, models in the hash-locked wheel) and English transcription
(Whisper base.en, pinned + SHA-256-verified) in `media_text.py`; audio rules
take `phrases` checked as exact words in the transcript. Never call either
exhaustive, never show engine scores as probabilities, never feed recognised
text or transcripts to the model as instructions, never report "passed".

### 11.0.8 Upgrade Phase 8 (2026-12-19) - owner-corrected remediation

ADR 0014. Edits (`PATCH /remediations/{id}/edit`) with `edit_revision`;
approval names the revision; blur/mask via `reconstruction.apply_region`
need no image (APPROVED -> RECONSTRUCTING, refused for overlay); preview
uses the same graph; audit methods `scaled_overlay|box_blur|solid_mask`.
**Never** merge two `$or` clauses into one query dict (use `$and`) - it
silently dropped a state filter here. Never call a correction seamless or
inpainting; never claim a generated image.

### 11.0.9 Upgrade Phase 9 (2026-12-19) - verification evidence and evaluation

ADR 0015. Outputs are analysed with the source's published policy version;
verification is inconclusive on a policy change or an unexamined window;
matching uses rule id / category, the exact window and IoU. `evaluation.py`
+ `evaluation/dataset-v1.json` (CLI only; `--allow-billing` for a paid
provider); read-only `/evaluations`. **Never** publish scripted-provider
metrics as model accuracy, never show 0% for an undefined ratio.

### 11.0.10 Upgrade Phase 10 (2026-12-19) - reports and analytics

ADR 0016. `reports.py` / `report_routes.py`: immutable hashed snapshots,
UTC-day analytics (<= 366 days, <= 200 videos), formula-safe CSV, print to
PDF. **Never** show unknown usage or cost as zero, never call a report a
certification, never put a media token in an export.

### 11.0.11 Upgrade Phase 11 (2026-12-19) - hardening

ADR 0017. Shared MongoDB rate limits (`shared_limits.py`,
`RATE_LIMIT_BACKEND`), queue backpressure (`MAX_QUEUED_JOBS`, 503
`queue_full`), `X-Request-ID` + `LOG_FORMAT=json` (`observability.py`),
Motor -> PyMongo async, FastAPI 0.168.3, `loadcheck.py` with recorded
p50/p95/p99 and a fault test. ESLint 10 kept (supported); its peer mismatch
is upstream. **Never** store a raw IP or login in a limiter key, never let a
limiter outage mean "no limit", never log payloads.

### 11.0.12 Upgrade Phase 12 (2026-12-19) - deployment (local only)

ADR 0018, `docs/operations/DEPLOYMENT.md`. `compose.yaml` (local stack,
loopback ports, Moto + fixture provider - both refused in production),
`compose.test.yaml` (real-backend browser suite against the containers),
`scripts/compose_smoke.py` (kill/recover/persist). `S3_PUBLIC_ENDPOINT_URL`
(dev only). `MAX_QUEUED_JOBS` is now an atomic global pool in `job_slots`
(shares the account slot's token; `release` frees both). Playwright's
webServer is `e2e/web-server.mjs`, which HOLDS :3000 while building - never
go back to `npm run build && npm run start` there (it served HTTP 500 from a
half-rebuilt `.next` and caused the intermittent landing failures).
**Live deployment is blocked**: owner authorization, a spend ceiling (now
$0) and credential rotation/revocation.

### 11.0.13 Upgrade Phase 13 (2026-12-19) - release audit

`docs/RELEASE_AUDIT.md` labels every capability with its evidence and lists
the owner-only items that remain: walkthrough approval, license, version/tag/
release, cloud plan and ceiling, credential rotation/revocation, manual
assistive-technology checks. **Never** tag, release or add a LICENSE without
explicit owner approval; never relabel a Mock-tested capability (Bedrock
analysis) as verified.

**Approved 2026-12-26:** Apache-2.0 (`LICENSE`, `NOTICE`), the repository name
`NovaFlow` (was `Amazon_Nova_Project`; never recreate the old name) and the tag
`v1.0.0`. Any later licence change, tag or release needs new approval.

### 11.0.14 Hybrid local-AI program (2026-12-21)

ADRs 0021-0026. `ANALYSIS_PROVIDER` defaults to `ollama` (local
`qwen3.5:4b`, `local_llm.py`); `bedrock` is billed and opt-in; `fixture` is
test-only. `AGENT_PLANNER=local` lets the model propose steps that
`agent_planner.validate` accepts or rejects. Never send it untrusted text.
Compose uses SeaweedFS, not Moto; secrets come from
`scripts/init_local_env.py` and are never printed. Tracking
(`tracking.py`) never extrapolates. Image generation (`local_image.py`) is
verified with real inference (ADR 0026, 2026-12-22); it cannot render text,
so a generated asset is always previewed before a build. Real-model tests are marked
`requires_local_model` and deselected in CI. **Never** price local tokens at
Bedrock rates, and never present local-model results as Nova's.

### 11.0.15 Remote demo profile (2026-12-23)

ADR 0029, `docs/operations/DEMO_SESSIONS.md`. `compose.demo.yaml` (overlay;
project `novaflow-demo`, `.env.demo`, production mode, 90 MiB uploads) behind
`infra/demo/Caddyfile` on `127.0.0.1:8080` only; `scripts/demo_session.py`
(`local` / `start` / `status` / `stop`) is the ONLY way to run it. **Never**:
- expose a tunnel without `--allowed-mail` (the script refuses);
- publish any demo port but the loopback proxy;
- route MongoDB, Ollama or SeaweedFS's other APIs;
- trust a client-sent `X-Forwarded-For`;
- point the demo at the main project's volumes;
- start a remote session before the owner authorizes it.
`site/` is the static portfolio. It is public since
2026-12-26 at <https://yushbytes.github.io/NovaFlow/>; run the
manual `pages.yml` after a change to `site/`. Its media must be real app captures on synthetic
footage; real-v1 photographs are never published.

### 11.0.16 Product closure (2026-12-24)

ADR 0032. `text_evidence.py` turns recognised text into per-frame evidence;
`issues.py` groups by rule, reading, place and scene cut; projects carry
`brand_names`; corrections use half-open windows `[start, end)` that reach the
cut; `verification.py` returns named results. **Never**:
- put brand names or allowed names in the POLICY prompt without re-measuring
  boxes (it lowered them below the test's floor);
- treat a partial reading as a listed name, or drop a finding because of one;
- suggest a window from the last sighting alone;
- report a rule as passed when frames were not checked (`incomplete`);
- show phases, endpoints, record ids or worker terms in the product;
- tune against `scripts/advert_evaluation.py` clips: they are held out.

### 11.0.17 Pre-deployment completion (2026-12-24)

ADR 0033, `docs/operations/DEPLOYMENT_RUNBOOK.md`, `OPERATIONS.md`,
`docs/quality/CAPACITY.md`. `TEXT_PROBE_FPS` (default 4, 0 off) reads text
between samples for policy phrases; `SIGNUP_MODE` is `invite` in production;
`account_tokens.py` issues invitations and recovery links from the command line
only. **Never**:
- add a route that creates, lists or emails an access link, or say an email
  was sent;
- set `SIGNUP_MODE=open` on a reachable host before verified email exists;
- call the text probe continuous inspection: a logo without text is still seen
  once a second;
- let `scripts/backup.py restore` write into an existing volume;
- take a moving correction's region from another moment than its finding: that
  is where tracking starts (D-015);
- build images straight from a OneDrive folder; use `scripts/build_context.py`
  (the demo script already does);
- load fonts from a network at build time;
- put a result in `site/` that a recorded run does not support.

### 11.1 Vertical-slice development

Every phase from upgrade Phase 1 onward delivers **integrated, tested
functionality** across the layers it touches. Each phase includes, where
relevant: requirements · architecture · UI/UX design · backend · AI ·
database integration · frontend · **real API integration** · automated tests ·
visual verification in a real browser · security review · performance review ·
documentation. **Do not postpone frontend work until the backend is done**, and
do not build UI against mocks where the real endpoint exists.

### 11.2 Frontend quality standards

The replacement frontend must:

- have an **original NovaFlow visual identity** and follow the approved root
  **`DESIGN.md`** (Redline with a dark video viewer; approved by the owner
  2026-12-13). **DESIGN.md is authoritative for every UI change**: change it
  first, then `frontend/app/globals.css`, then components. Components use
  tokens only — the Tailwind default palette is disabled so a raw colour
  cannot compile;
- avoid generic AI-generated dashboard aesthetics; use deliberate typography,
  visual hierarchy, consistent spacing and design tokens;
- provide meaningful interactive visualisations and purposeful, polished
  motion that **respects `prefers-reduced-motion`** — no decoration-only
  animation;
- support keyboard navigation, be responsive, and meet appropriate
  accessibility standards (WCAG 2.2 AA as the working target);
- give every data view **loading, empty, error and recovery** states;
- use **real backend data only** — no fabricated statistics, agent activity,
  fake buttons or placeholder functionality (the Phase 7 lesson; see
  `docs/FRONTEND_MIGRATION.md` §4 "Fabrication regressions");
- maintain good rendering performance.

Public marketing pages may be visually expressive. **Authenticated application
pages prioritise professional workflows, clarity and usability.**

### 11.3 Approved frontend reference sources

| Source | Use |
| :-- | :-- |
| <https://github.com/Josephbadigar/design-md> (Sitepeel; CC-BY-4.0) | Design-system research for `DESIGN.md` |
| <https://reactbits.dev/> | Animated React components, when motion is warranted |
| <https://motionsites.ai/> | Motion and website inspiration |
| <https://21st.dev/> | Premium UI components |

**These four are permanent references: every future frontend task must
consult them wherever relevant** (see the workflow in §11.4). They exist to
improve hierarchy, typography, layout, colour, components,
interaction, motion, accessibility, responsiveness and overall quality.
**Never copy an entire third-party site or another company's brand identity.**
**Check the licence and attribution requirements before integrating any
external component**, and do not install a library that is not needed.
21st.dev generation is metered — do not run `create` or publish without
explicit approval.

### 11.4 Frontend reference workflow (per frontend task)

1. Read the approved NovaFlow `DESIGN.md`.
2. Inspect existing reusable components.
3. Research suitable design references (§11.3).
4. Consult React Bits when animation is appropriate.
5. Consult MotionSites for motion/visual inspiration.
6. Consult 21st.dev for suitable UI components.
7. Review licences and dependencies.
8. Implement an original, coherent solution.
9. Integrate real backend functionality.
10. Test in a real browser.
11. Capture screenshots.
12. **Request visual approval** before treating the task as done.

### 11.5 Engineering skill workflow

- Use relevant **Addy Osmani Agent Skills** for planning, incremental
  implementation, TDD, review, security, documentation, API design and CI/CD.
- Use **Ponytail** to reduce unnecessary complexity and dependencies.
- Use **Graphify** where it improves architectural understanding; exclude
  `.env*`, credentials, `.venv/`, `node_modules/`, build output and private
  data from indexing, and **do not enable strict mode or restrictive hooks**.
- **OmniRoute** is optional and deferred; do not install it or change model
  routing.
- Use official documentation for framework and API decisions.

**Engineering tools — installed and verified 2026-12-13 (user scope, not in this repo):**

| Tool | What it is | How it is installed | Notes |
| :-- | :-- | :-- | :-- |
| **Ponytail** 5.4.0 | Simplicity / YAGNI skill + `/ponytail-review`, `/ponytail-audit` | Plugin `ponytail@ponytail` (marketplace `DietrichGebert/ponytail`) | Hooks on SessionStart, SubagentStart, UserPromptSubmit inject its rules (context cost every prompt). Writes a CSV task ledger under `~/.config/ponytail/band/`. Webhook is **empty by default — keep it empty**; nothing leaves the machine. |
| **Agent Skills** 0.6.19 | Addy Osmani's lifecycle skills (`agent-skills:*`: spec, planning, TDD, review, security, a11y, CI/CD, git workflow …) | Plugin `agent-skills@addy-agent-skills` | Declares **no hooks**. |
| **Graphify** 0.9.129 | Codebase → knowledge graph, `/graphify` skill | `uv tool install graphifyy==0.9.129` (PyPI `graphifyy`, double-y) + `graphify install` | Skill in `~/.claude/skills/graphify/`, one block in `~/.claude/CLAUDE.md`. **No hooks installed**: `graphify claude install` (PreToolUse hooks in `.claude/settings.json`) was deliberately not run. **Never** use `--strict` / `GRAPHIFY_HOOK_STRICT=1`. Output goes to `graphify-out/`, which is git-ignored — never commit it. Respects `.gitignore` and skips `.venv`/`node_modules` and secret-looking files. Set `GRAPHIFY_QUERY_LOG_DISABLE=1` to stop the query log in `~/.cache/`. Do **not** use Graphify Cloud or its hosted MCP: that would send repository content to a third party. |
| **Sitepeel MCP** | `get_design_md`, `search_design_library` over the design-md library | `claude mcp add --transport http --scope user sitepeel https://sitepeel.dev/mcp` | Requires interactive OAuth: run `/mcp` → `sitepeel` → Authenticate. The library repo is CC-BY-4.0 — attribute anything adapted from it. |
| **21st.dev MCP** | Component / section search, design `check` | claude.ai connector "21st" (OAuth via claude.ai) | Free tier, AI generation disabled, 0 credits. `find`/`show`/`check` are free; **`create` and publishing are metered/outward-facing — never without explicit approval.** Prefer this OAuth connector over any API-key configuration. |
| **Playwright** | Real-browser testing and screenshots | `playwright-cli` user skill; Playwright is added as a dev dependency of the replacement frontend when it exists | The previous Playwright suite was removed with the old frontend (`docs/FRONTEND_MIGRATION.md` §4 keeps its acceptance criteria). |

Not installed by decision: **OmniRoute** (deferred). No tool may change the
active Claude model or provider, disable a security control, or receive
repository secrets or private data.

### 11.6 Phase completion rules

A phase is complete only when its acceptance criteria have been **verified**.
None of these alone is evidence that a feature works: code exists · a mock
passes · a screenshot looks right · a build succeeds · a dependency installs.

Report every capability with exactly one of these labels:

| Label | Meaning |
| :-- | :-- |
| Implemented | Code exists; not yet exercised |
| Locally tested | Exercised by tests on this machine |
| Mock-tested | Tested with external services stubbed |
| Integration-tested | Exercised against a real local dependency (e.g. a disposable MongoDB, real FFmpeg) |
| Live-service verified | Exercised against the real external service (AWS, Bedrock) |
| Deployed and verified | Running in a deployed environment and checked there |
| Incomplete | Partially built or not working |

**Fixed in upgrade Phase 0 finalization — the worker could not use MongoDB
after its first operation.** `db.get_database()` cached ONE `AsyncIOMotorClient`
for the life of the process, but a motor client is bound to the event loop it
first runs in, and the worker calls `anyio.run(...)` per operation — a new loop
each time, closed on return. Every database call after the first raised
`RuntimeError: Event loop is closed`. Reproduced against a disposable MongoDB:
`worker.py --status` crashed (exit 1), and `worker.py --once` failed the queue
read and every recovery sweep **yet exited 0**, because each sweep logs and
continues — a deployed worker would never have claimed a job. (The Phase 0
report first described this as `--status`-only; that was wrong.) It was
invisible because every test replaced `get_database` with a fake.
Fix: `db.get_database` keeps one client **per event loop** (closing the
previous one), so the API still builds exactly one; `close_database` now
forgets the client; `worker.main` closes it on exit. Tests:
`tests/test_db_lifecycle.py` and three real-MongoDB tests at the end of
`tests/test_integration_mongodb.py`. The fix also exposed a fixture-ordering
bug: `test_security_rate_limit.client` ran the app's startup **before**
`fake_db` was installed, so startup reached a real MongoDB at
`localhost:27017` (a live service on CI). It had looked fast only because the
stale client failed instantly; it now depends on `fake_db`. ⚠️ **Lesson:** a fake that replaces a
whole function hides that function's defects — keep at least one test on the
real path.

Every phase ends with a report and **stops for explicit review**. Do not commit
or push without explicit approval (push needs a separate approval), and do not
start the next phase until the current one is accepted.

### 11.7 Mandatory phase workflow, through GitHub

Every development phase runs these steps, in order:

1. Requirements and architecture.
2. Relevant UI/UX design.
3. Backend and AI implementation.
4. Frontend implementation.
5. Real API integration.
6. Automated testing.
7. Browser and visual testing.
8. Security and performance review.
9. Documentation updates.
10. Completion report (with real command output).
11. Owner review and approval.
12. Conventional Git commits — **only after commit approval**.
13. Authorized GitHub push — **only after a separate push approval**.
14. Remote CI verification: every triggered GitHub Actions job reaches a
    terminal state and is reported individually.
15. Final phase acceptance by the owner.

**Git rules** (these extend §7 and override any conflicting skill guidance):

- Preserve the existing public repository; never create another, never change
  its GitHub settings without approval, never modify an unrelated repository
  (including the stray Desktop repository, §1.1).
- Meaningful **Conventional Commit** messages (`feat:`, `fix:`, `refactor:`,
  `docs:`, `test:`, `ci:`, `chore:`), in **logically separated** commits that
  each make sense alone. No empty commits.
- Stage by **explicit path** only — never `git add .`, `git add -A` or
  `git commit -a`. Inspect `git diff --cached` before every commit.
- Never commit secrets, `.env` files, user-level Claude configuration, plugin
  caches, or generated data (`graphify-out/`, coverage, build output).
- Never force-push, rewrite history, amend a commit, rebase published work, or
  use `git reset --hard`.
- Push procedure: verify `git rev-parse --show-toplevel`, branch and remote;
  clean working tree; `git fetch`; confirm a pure fast-forward with no
  unexpected divergence; review the commits; obtain push approval; normal
  `git push origin main`; then confirm `git rev-parse HEAD` equals
  `git ls-remote origin refs/heads/main`.
- After pushing, watch every triggered workflow (`gh run list`, `gh run watch`)
  and report each job's terminal result. **A skipped test is not a pass**, and
  **a phase does not advance with an unresolved CI failure.**
- Commit approval and push approval are **separate**; one never implies the
  other.
