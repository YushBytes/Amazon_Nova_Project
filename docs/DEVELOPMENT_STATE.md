# Development state (autonomous execution ledger)

Resumable record of where upgrade work stands. Read this first in every
session, then verify `git status`, then read the current phase in `PROMPTS.md`.
No credentials or private data belong here. Verified phase status lives in
`docs/PHASE_LEDGER.md`; this file holds the working checkpoint.

**Authority.** From 2026-12-19 the owner delegated routine approvals (architecture,
design, commits, pushes, phase acceptance on objective evidence) to the agent.
NOT delegated: paid cloud calls or infrastructure (authorized spend: **$0**),
credential changes, production deployment, destructive operations, repository
settings or visibility, history rewrites.

## Current checkpoint

- **Portfolio closure (2026-12-26).** README rebuilt to the owner's template with
  a demo GIF; `docs/ENGINEERING_OVERVIEW.md` added; stale documents marked
  historical; two folders of outdated screenshots removed (in history at
  `c804024`). Cloud deployment is deferred by the owner. Waiting for approval:
  licence, rename to `NovaFlow`, description and topics, tag `v1.0.0`
  (`docs/LICENSING_AND_VERSIONING.md`).

- **Deployment Stage 2 (2026-12-26): the static portfolio is public** at
  <https://yushbytes.github.io/Amazon_Nova_Project/> ("Try me" at `try.html`).
  GitHub Pages, `pages.yml`, run by hand after a change to `site/`. The
  application is hosted nowhere. Stage 3 (the application) needs the owner's
  explicit go-ahead.

- **"Try me" in the app (2026-12-26, owner request).** It is a section of the
  home page (`/#try`, `frontend/features/sample-review/`), open to anyone with
  no account, replaying the same saved run as `site/try.html`. A test keeps the
  two copies identical. Vitest 308, mocked browser 60 passed.

- **Deployment Stage 1, final acceptance (2026-12-26): done.** Two defects found and fixed (D-015: the suggested correction for a
  moving item followed the background; D-016: images did not build from a
  OneDrive folder). Verdicts: `docs/quality/DEPLOYMENT_READINESS.md`. Stage 2
  followed the same day.

- **"Try me" page (2026-12-26): done, since published.** `site/try.html` replays
  real runs recorded 2026-12-24 (one advert; the blur failed its check, the mask
  passed). Check: `frontend/scripts/check-try.mjs`. Owner decision: open
  sign-up is not needed for the portfolio. cloudflared 2026.12.2 is installed;
  no tunnel has been opened yet. Credentials no longer hold it back.

- **Pre-deployment completion (2026-12-24): done; nothing is deployed.**
  ADR 0033: text probe between samples, invitation-only sign-up in production,
  operator-issued recovery links, `scripts/backup.py`, `scripts/ops_check.py`,
  container limits, bundled fonts. Real recording and portfolio page prepared.
  Evidence: `docs/quality/PRODUCT_QUALITY_REPORT.md` §7 and
  `docs/quality/CAPACITY.md`.
  - Next: the owner checklist in `docs/quality/DEPLOYMENT_READINESS.md`, then
    `docs/operations/DEPLOYMENT_RUNBOOK.md`.

- **Product closure (2026-12-24): implemented and verified locally.**
  ADR 0032 and `docs/quality/PRODUCT_QUALITY_REPORT.md` hold the decisions,
  before/after measurements, test counts and known misses. Public deployment
  stays held; owner items are in `docs/quality/DEPLOYMENT_READINESS.md`.
  - Next: owner review of the running app, then the owner-gated items.

- **Product optimization program (2026-12-23/24): PARTIAL PASS.**
  Public deployment stays held (owner directive).
  - **Built and evidenced:**
    - ADR 0030: listed text checked against OCR; allowed names (set aside,
      never dropped); `GET /videos/{id}/issues`; an issue-first results
      page; report-v2 (summary, issues with evidence, corrections listed
      under their advert).
    - Real-model and scripted evaluation runs are shown apart.
    - The homepage claims are corrected.
    - "Try another correction" after a failed verification.
  - **Measured:**
    - Required text: the model passed 7/12 missing disclaimers; OCR 0/12
      (`text-rules-v1`).
    - Held-out `real-v2` brand precision: 0.72 -> 0.86, recall 1.00 (one
      label corrected openly).
    - qwen3-vl:2b rejected (ADR 0031: 0/24 and 10/24 valid answers, against
      24/24 for the 4B model).
    - Deployment reassessed: zero-cost continuous hosting is not feasible
      on evidence (`docs/operations/DEPLOYMENT_REASSESSMENT.md`).
  - Real-advert validation, with its 7 defects fixed:
    `docs/product/VALIDATION.md`.
  - **Targets not met:**
    - brand precision 0.90 (0.86 measured);
    - 3x speed and 30% lower memory (no model substitution held up).
  - **Not verified this round:**
    - The 2 real image-model tests: only 1.7 GB RAM was free; they need
      about 4 GB. Run them with `IMAGE_MODEL_DIR` set to the downloaded
      model when there is room.
  - **Verified:**
    - Demo profile on rebuilt images: proxy probe 28/28, API audit 52/52.
      The XFF probe was made robust to window boundaries.
    - Real-backend Playwright 40/40 and mocked Playwright 56 (+2 device
      skips).
    - Vitest 296.
  - **Next:**
    - The owner reviews the running app; the local validation account is
      kept for that review; delete it afterwards with a deletion scoped to that one account key (as done for the step-A account).
    - Then the owner-gated deployment items, which are unchanged.

- **Customer-facing UI refinement (2026-12-23): closed.** Internal terms
  (endpoint paths, worker/lease/attempt wording, model digests, raw keys,
  phase labels) removed from app pages; Evaluation keeps its evidence with
  identifiers in a collapsed "Technical details" section; the evaluation API
  stays a server-side allowlist (tested). A real browser run (local model,
  synthetic 4 s clip) found and fixed two backend defects: blur failed on
  thin regions (chroma radius) and the proposal approval misstated its
  severity threshold. Local cost is no longer shown as a priced estimate.
  Verified: backend 1828 passed / 2 skipped (image model not downloaded),
  Vitest 286, mocked Playwright 56 (+2 device skips), real-backend
  Playwright 40/40. Commits `9be6206`, `7483732`, `b5dfd55` (all nine hosted jobs green: CI 51394198765, Security 51394198695). The temporary
  test account and its data were removed from the local stack.

- **Secure hybrid deployment (2026-12-23): implemented and verified LOCALLY;
  not exposed.**
  - ADR 0029: the `compose.demo.yaml` overlay behind the
    `infra/demo/Caddyfile` proxy (loopback 8080 only), production mode,
    `SELF_HOSTED_STORAGE` opt-in, same-origin frontend, 90 MiB uploads;
    `scripts/demo_session.py` (fail-closed); `site/` portfolio;
    `pages.yml` (manual).
  - Evidence is in `docs/operations/DEMO_SESSIONS.md` §Verification record:
    52/52 and 28/28 probes, the real AI journey PASS through the proxy, the
    crawl, accessibility, expiry, wipe and recovery checks.
  - **Waiting on the owner:**
    - credential confirmations;
    - permission to install `cloudflared` (not installed);
    - authorization of the first remote session;
    - enabling GitHub Pages.
  - Oracle is deferred.

- **Quality audit and pre-deployment certification (2026-12-22): complete.**
  Report and verdicts: `docs/quality/README.md`. 12 defects registered;
  fixed: D-002 upload grant, D-003/4/5 false UI claims, D-009/10 dead code
  and stale docs, D-011 worker heartbeat during long jobs, D-012 CRLF on
  Windows clones. D-006 brand confusion is **mitigated** by the close-up
  second look (ADR 0024 addendum). D-008 was closed after the audit: the
  host was asleep (see `docs/quality/CLOSURE.md`). Clean clone from GitHub: 1,780 backend tests
  passed with 0 skipped, the frontend passed, and the Compose stack passed
  the smoke test and the 52/52 probe. Local deployment PASS; public
  deployment blocked on owner actions (`docs/quality/DEPLOYMENT_READINESS.md`).
  Reusable tools: `scripts/audit_api.py`, `frontend/scripts/ui-crawl.mjs`.
  CI on the audited head `1b13f3f`: all nine hosted jobs green (CI 51079392699,
  Security 51079392722), including the real-backend browser test.

- **Phase 3:** accepted locally; CI green on `cdcb69b`. Live AWS: blocked.
- **Phase 4:** accepted locally; all nine hosted jobs green on `32032c3`
  (CI 50375280561, Security 50375280555). Live Nova: blocked.
- **Phase 5:** accepted locally; all nine hosted jobs green on `43bb1e6`
  (CI 50408839750, Security 50408839700). Embedding provider: owner decision.
- **Phase 6:** accepted locally; all nine hosted jobs green on `22c8539`
  (CI 50411292082, Security 50411292046).
- **Phase 7:** accepted locally; all nine hosted jobs green on `6199baf`
  (CI 50413615504, Security 50413615554). OCR/transcription: owner decision.
- **Phase 8:** accepted locally; all nine hosted jobs green on `fc2880f`
  (CI 50420008180, Security 50420008074). Known debt: remediation routes
  return untyped dicts (client validates at runtime).
- **Phase 9:** accepted locally; all nine hosted jobs green on `af2b8e2`
  (CI 50423077953, Security 50423077948).
- **Phase 10:** accepted locally; all nine hosted jobs green on `8f1908f`
  (CI 50425802707, Security 50425802621).
- **Phase 11:** accepted (`fff182d`, all nine hosted jobs green).
- **Phase 12:** locally achievable criteria met (see DEPLOYMENT.md §1, §5):
  both images build, Compose stack healthy, smoke with `docker kill` recovery
  and restart persistence PASS, 39/39 real-backend browser journeys against
  the containers, quality sweep added (two UI defects fixed). Also: flaky
  landing tests root-caused (Playwright webServer rebuilt `.next` under a live
  server -> HTTP 500) and fixed by holding :3000 during the build;
  MAX_QUEUED_JOBS made atomic (old check admitted 12/5 across processes).
  Live deployment BLOCKED (authorization, $0, credentials).
- **Host constraint (2026-12-19):** drive C: is nearly full (about 0.1 GB
  free after the owner approved clearing npm/pip/uv caches); a full disk made
  Docker's VM read-only earlier. Avoid image rebuilds until space is freed;
  the Compose stack is stopped (volumes kept).
- **Phase 13:** release audit done (`docs/RELEASE_AUDIT.md`); READMEs reconciled.
- **2026-12-21 (owner request "complete remaining free work"):** Phase 13
  ledger push recorded (`fd7116d`); semantic retrieval (ADR 0019) and local
  OCR + English transcription + audio phrase rules (ADR 0020) built and
  integration-tested; gitleaks false positives on public model digests
  allowlisted by exact value (`2cbb07c`). Completion matrix:
  `docs/COMPLETION_MATRIX.md`; deployment options with official prices:
  `docs/operations/DEPLOYMENT_OPTIONS.md`. Nova Canvas is EOL (2026-09-30);
  App Runner is closed to new customers (2026-04-30).
- **2026-12-21 HYBRID AI PROGRAM (owner directive "hybrid AI and zero-cost
  autonomous completion", $0 spend, routine approvals delegated).** Host:
  Ryzen 5 5600H, 15.3 GB RAM, RX 5500M 4 GB (Vulkan via Ollama 0.40.22),
  about 51 GB free on C:. Model: `qwen3.5:4b` (Apache-2.0, already pulled)
  for vision AND planning; `llava:latest` measured and rejected (ADR 0021).
  Milestones:
  1. DONE `badb2f5`/`7aa7ba9`: local VLM provider `ollama` is the default
     (ADR 0021); CI + Security green (50792481747 / 50792481750).
  2. DONE `4029dee`: model-driven planner `AGENT_PLANNER=local` (ADR 0022).
  3. DONE `33fb521`: SeaweedFS persistent storage in Compose (ADR 0023),
     scripts/init_local_env.py, s3_conformance.py; compose smoke PASS with
     the real model (kill/recover + restart of every stateful service).
  4. DONE `1b590d7`: optical-flow tracking for corrections (ADR 0025).
  5. PARTIAL `d1b9bae`: local LCM image generation implemented + contract
     tests (ADR 0026); REAL-MODEL VERIFICATION PENDING - Hugging Face
     throughput on this host fell to 30-650 KB/s; the 4.1 GB download
     (scratchpad pfetch.py, parallel ranges, SHA-256 checked) was still
     running. Next: when ~/novaflow-models/lcm-dreamshaper-v7-onnx verifies,
     run `NOVAFLOW_REQUIRE_LOCAL_MODEL=1 pytest tests/test_image_generation.py`
     with IMAGE_MODEL_DIR set, record latency in ADR 0026, flip its status.
  6. DONE `e61ee45`/`40b52f5`: dataset-v2 + planner-v1 + engine suite;
     first real results (ADR 0024): P/R/F1 0.79, planner 13/14 -> 14/14,
     OCR CER 0, ASR WER 3%, tracking IoU 0.92-0.996.
  7. IN PROGRESS: README/landing copy done (`d1b9bae`); scripts/local_ai_journey.py
     end-to-end run on the stack; screenshots via headless Playwright
     (two Chrome profiles connected, so the extension needs a person to pick).
  CI: all six CI jobs + Security green on `40b52f5` (CI 50803518020).
  Real-model tests: `NOVAFLOW_REQUIRE_LOCAL_MODEL=1 pytest -m requires_local_model`
  (deselected in CI).
- **2026-12-21 FINAL CLOSURE** (owner directive "final engineering closure"):
  playback copies (ADR 0027), phrase normalization (ADR 0020 addendum),
  resources (ADR 0028), real-v1 evaluation + local-box-v3 (ADR 0024),
  0-violation frontend review in Edge, backup/restore tested, draft
  release notes, licence recommendation, demo script. Image generation
  still unverified: see ADR 0026 status update for the exact resume
  commands (parts kept under ~/novaflow-models/.../text_encoder/model.onnx.parts).
- **2026-12-22 RELEASE CLOSURE:** image generation verified with real
  inference (ADR 0026); accessibility checks and fixes
  (docs/ACCESSIBILITY_CHECKS.md); owner credential guide; Apache-2.0 prepared
  in docs/proposed/; v0.9.0 notes drafted. Engineering is complete for local
  mode.
- **Next action:** owner-only items only (COMPLETION_MATRIX §4). Do not tag
  or release without approval.

## Phase 5 plan (RAG and document intelligence) - decided 2026-12-19

Spend authorized: $0, so the working path must be free and local; paid
providers are optional adapters, off by default, and their activation is an
owner-only action.

- Parsing: `pypdf` 7.4.1 (BSD-3, pure Python) for PDF text with page numbers;
  `.txt`/`.md` as one page each. Encrypted PDFs refused; scanned pages with no
  text layer reported as "no extractable text" (no OCR - stated in the UI).
  Bounds: 10 MiB, 300 pages, 2,000 chunks per document.
- Storage: S3 `documents/{project}/{doc}/source` (Moto locally); MongoDB
  `documents` (state machine queued -> parsing -> indexed | failed, version,
  sha256 for dedup per project) and `document_chunks` (owner, project,
  document, version, page, offsets, text, term counts).
- Ingestion is durable: the API stores bytes + a queued record; the worker
  claims and parses (same claim/lease pattern as remediation).
- Retrieval: Okapi BM25 in pure Python over chunks selected by
  `{owner, project_id, current version}` IN THE QUERY (tenant filter before
  scoring, never post-filter). Bounded top-k (<= 8), relevance threshold,
  abstain when nothing clears it. Embedding adapter interface with
  `none` (default) and an optional Titan Text Embeddings V2 adapter verified
  against AWS docs, disabled unless configured (paid).
- Product integration: project Knowledge tab (library, upload progress,
  statuses, reader with page passages, search preview), deterministic rule
  suggestions from imperative guideline sentences ("must not", "never", ...)
  that the owner reviews and adds to a policy DRAFT (never auto-published),
  and guideline citations attached per rule in the published analysis
  result (retrieved with the rule text; no model call).
- Evaluation: labelled retrieval cases over fixture guidelines (recall@k,
  abstention), injection fixtures (document text is data, never instructions).

## Phase 4 decisions (ADR 0010)

- Policies + immutable versions in MongoDB; publish = conditional claim of n+1
  then insert; no delete; archive refused while pinned.
- Rule kinds: prohibited/required visual (model), media (deterministic,
  FFprobe), audio_content (stored, never checked until Phase 7).
- Rules compiled as a JSON data block in a fixed template
  (`policy-template-v1`), bounded to 30 rules / 14,000 characters.
- Project pins `{policy_id, version}`; `pipeline.submit` copies it to the job;
  the worker loads that version; it is part of the reuse fingerprint.
- Assignment is `POST /projects/{id}/policy` (CORS allowlist unchanged).

## Phase 3 Checkpoint B review - resolutions

1. **Backend tests 1416 -> 1338 -> 1426.** Nine files (327 tests) covered the
   deleted DynamoDB analyzer, stitcher, the synchronous pipeline and the
   multipart upload route; 207 new tests and +42 in modified files replaced
   them. Per-file reconciliation found seven gaps (parser edge cases, legacy
   playback/source paths, startup recovery, inline dispatch, completion-write
   and frame-storage failures, no analysis text in logs, a 500 instead of 503
   on a store outage during submission). All seven are now tested; the 503
   and a 409 `source_unavailable` for legacy local-only records were real
   defects and are fixed. Now 1426 passed, 0 skipped, 93% coverage.
2. **`analyzer.py` / `video_stitcher.py`.** No remaining importer (Dockerfile,
   CI, `s3_trigger.py`, infra checked). Reconstruction uses `reconstruction.py`
   (Phase 9 overlay), not the stitcher. The single-image CLI was ported as
   `python analysis_provider.py IMAGE [--bedrock]` (fixture by default; the
   Bedrock flag is billed). Stale docstrings corrected.
3. **Job slots past the 60 s grace.** Was a real over-admission window: a
   submission stalled beyond the grace could lose its slot and still queue.
   Fixed with token fencing (`job_slots` docstring): reconciliation revokes on
   the video record before deleting; the queued write requires
   `slot_revoked != token`. Tested on fake and real MongoDB (stalled
   submission, crashed submitter, long-running job never revoked).
4. **S3 contracts.** Verified from AWS docs (VIDEO_UPLOADS.md §3); the copy now
   also sends `IfNoneMatch: *` (write-once final key, idempotent retry).
   POST-policy page text could not be retrieved - recorded as unverified.
5. **Frontend coverage:** 86.26% statements, 80.47% branches (205 tests).
   Agent-performed screenshot review fixed: empty state rendered under the open
   upload panel; retry offered for a permanently invalid file; no message when
   the browser cannot play a file. "Skip to content" in full-page captures is a
   focus artefact of the capture, not a layout defect.
6. **Cloud plan:** pricing verified from the AWS Price List API ($0.0008 /
   $0.0032 per 1K tokens, Nova Pro on-demand, us-east-1, published
   2026-12-11). Worst case for the 10-request smoke test <= $0.07. **Not
   authorized; not executed.**
7. **Commits:** see the PHASE_LEDGER entry for the SHAs once pushed.
8. **Git:** local main == origin/main == `91432fc` before the Phase 3 commits;
   no divergence; all work preserved.

## Evidence (2026-12-19, local)

- Backend: 1426 passed, 0 skipped, 1 known warning, 93% (Windows, Python
  3.14, mongo:7, FFmpeg, `NOVAFLOW_REQUIRE_INTEGRATION=1`).
- Frontend: lint, format, typecheck, build clean; Vitest 205 passed; mocked
  Playwright 56 passed + 2 device skips; real-backend Playwright 32 passed.

## External blockers / owner-only actions

- Credentials answered 2026-12-26: `JWT_SECRET_KEY` replaced; the owner chose
  not to revoke the 21st.dev key (unused by NovaFlow). Do not ask again.
- Authorize (or not) the Phase 3 cloud smoke test
  (`docs/operations/CLOUD_VALIDATION_PLAN.md`, ceiling proposal $1). Until then
  inference is mock-tested only and S3 behaviour is Moto-tested only.
- Manual screen-reader / High Contrast / zoom checks are not done.

## Local stack (development host, not a deployment)

mongo:7 `nf-mongo-p3` on :27018; Moto on :5055 (bucket `novaflow-local`); API
:8000 (raised login/signup rate limits) and :8001 (unreachable MongoDB);
`next start` on :3000. Environment in `$TEMP/nf_env.sh` (values never
recorded here).
