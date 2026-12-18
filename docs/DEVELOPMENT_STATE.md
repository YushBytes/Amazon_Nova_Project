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

- **Phase:** 3 - core video pipeline. Checkpoint B review items 1-8 resolved
  (2026-12-19); full local matrix green; committing and pushing next.
- **Next action:** commit Phase 3 in the planned commits, push, watch the nine
  hosted jobs, record the SHA here and in `PHASE_LEDGER.md`, then start Phase 4
  (`PROMPTS.md` "Phase 4 - Custom brand policy engine").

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

- Rotate any environment's historical `JWT_SECRET_KEY`; revoke the exposed
  21st.dev key. Production deployment is blocked until both are confirmed.
- Authorize (or not) the Phase 3 cloud smoke test
  (`docs/operations/CLOUD_VALIDATION_PLAN.md`, ceiling proposal $1). Until then
  inference is mock-tested only and S3 behaviour is Moto-tested only.
- Manual screen-reader / High Contrast / zoom checks are not done.

## Local stack (development host, not a deployment)

mongo:7 `nf-mongo-p3` on :27018; Moto on :5055 (bucket `novaflow-local`); API
:8000 (raised login/signup rate limits) and :8001 (unreachable MongoDB);
`next start` on :3000. Environment in `$TEMP/nf_env.sh` (values never
recorded here).
