# Upgrade phase ledger

The verified status of each upgrade phase (`PROMPTS.md`, phases 0-13). From
2026-12-19 the owner delegated routine phase acceptance to the agent on
objective evidence (`docs/DEVELOPMENT_STATE.md`); live-service verification is
never delegated and is recorded separately.
Evidence labels follow CLAUDE.md §11.6.

| Phase | Status | Accepted commit | Evidence |
| :-- | :-- | :-- | :-- |
| 0 Repository cleanup | Accepted | `9b99f6a` (recovery ref) | CLAUDE.md §11.0 |
| 1 Frontend foundation | Accepted | - | CLAUDE.md §11, CI on GitHub |
| 2 Accounts, sessions, projects | Accepted | `2a4712f` | All nine hosted jobs green: CI run 50290027995, Security run 50290027994 |
| 3 Core video pipeline | **Accepted locally** (delegated, 2026-12-19). Live AWS/Bedrock verification **blocked** (no cloud authorization) | `cdcb69b` | All nine hosted jobs green: CI run 50369404615, Security run 50369404535 (first push `d62a1ee` failed one e2e job on a hard-coded port; fixed in `cdcb69b`) |
| 4 Brand policy engine | **Accepted locally** (delegated). Live Nova judgments **blocked** | `32032c3` | All nine hosted jobs green: CI 50375280561, Security 50375280555 |
| 5 RAG and document intelligence | **Accepted locally** (ADR 0011); **semantic retrieval added 2026-12-21** with a free local embedding model (ADR 0019, `51d1a91`; CI on `023cf2d` all six CI jobs green; Security green from `2cbb07c`) | `43bb1e6` | All nine hosted jobs green: CI 50408839750, Security 50408839700 |
| 6 Agentic AI architecture | **Accepted locally** (ADR 0012) | `22c8539` | All nine hosted jobs green: CI 50411292082, Security 50411292046 |
| 7 Advanced multimodal intelligence | **Accepted locally** for adaptive sampling and audio activity (ADR 0013); **local OCR and English transcription added 2026-12-21** (ADR 0020, `4f1b2b2`; all nine hosted jobs green on `5682731`: CI 50750395400, Security 50750395407) | `6199baf` | All nine hosted jobs green: CI 50413615504, Security 50413615554 |
| 8 Intelligent video remediation | **Accepted locally** (ADR 0014); generated images **blocked** (Nova Canvas paid and unverified) | `fc2880f` | All nine hosted jobs green: CI 50420008180, Security 50420008074 (`eaa991d`/`8b5e1b4` exposed a post-publish cleanup leak; fixed with a `cleanup_pending` sweep) |
| 9 AI verification and evaluation | **Accepted locally** (ADR 0015); real-model evaluation **blocked** (spend) | `af2b8e2` | All nine hosted jobs green: CI 50423077953, Security 50423077948 |
| 10 Reporting and analytics | **Accepted locally** (ADR 0016) | `8f1908f` | All nine hosted jobs green: CI 50425802707, Security 50425802621 |
| 11 Security, scalability, reliability | **Accepted locally** (ADR 0017); manual assistive-technology checks and credential rotation remain owner/blocked | `fff182d` | All nine hosted jobs green: CI 50444245276, Security 50444245341 |
| 12 Production deployment | **Locally achievable criteria met** (images, Compose, smoke, worker recovery, persistence, browser suite on containers, cost model, ADR 0018); **live deployment BLOCKED**: owner authorization, spend ceiling ($0), credential rotation/revocation | `6510b59` (CI 50454808497, Security 50454808557: all nine jobs green; 40 real-backend journeys incl. the quality sweep) | `docs/operations/DEPLOYMENT.md` |
| 13 Release | **Locally achievable criteria met**: source-grounded audit (`docs/RELEASE_AUDIT.md`), README/frontend README reconciled with the code, draft release notes, full matrix via CI. **Owner-only, open:** visual walkthrough approval, license decision, version/tag/GitHub release, manual assistive-technology checks; production blockers as Phase 12 | `9aebb43` (remote `main` verified equal 2026-12-21; CI 50455628238, Security 50455628291: all nine jobs green) | `docs/RELEASE_AUDIT.md` |

## Phase 3 - current evidence (local, 2026-12-19, after the Checkpoint B review)

Review items and their resolutions: `docs/DEVELOPMENT_STATE.md`.

- Backend: 1426 passed, 0 skipped, 1 known warning, with a disposable mongo:7,
  real FFmpeg and `NOVAFLOW_REQUIRE_INTEGRATION=1`; 93% statement+branch
  coverage (1338 on 2026-12-18 before the review added coverage and fixes). Includes real worker
  processes killed and recovered, and the account cap raced across separate
  processes.
- Frontend: 205 unit tests (86.26% statements, 80.47% branches); lint, format, typecheck and build on Node 22
  (Linux) and 24 (Windows); mocked browser 56 passed + 2 documented skips;
  real-backend browser 32 passed (24 Phase 2 + 8 Phase 3 journeys).
- Audits: pip-audit (runtime and dev locks) and npm audit (all and
  production) report no known vulnerabilities; gitleaks clean (working tree
  and 37 commits); actionlint clean.
- Labels: integration-tested locally (MongoDB, FFmpeg, worker processes, Moto
  S3 stand-in); inference **mock-tested only** (fixture provider, SDK-validated
  request shape). **Not live-service verified**: no AWS or Bedrock call has been
  made. Cloud plan: `docs/operations/CLOUD_VALIDATION_PLAN.md` (not authorized).

## Phase 4 - evidence (local, 2026-12-19)

- Backend: 1466 passed, 0 skipped (mongo:7, FFmpeg, REQUIRE_INTEGRATION), 93%
  coverage; includes real-MongoDB publish exclusivity and pinned-version
  pipeline runs (policy changed mid-job, findings cite rule ids, missing
  version fails, baseline unchanged).
- Frontend: lint/format/typecheck clean; Vitest 225 passed (85.39% statements,
  78.94% branches - slightly below Phase 3's 86.26/80.47: Radix Select
  handlers are exercised by the browser journey, not jsdom); mocked
  Playwright 56 passed + 2 device skips; real-backend Playwright 33 passed,
  including create -> publish -> assign -> analyze -> rule-linked findings.
- Measurements: `docs/architecture/PERFORMANCE.md` (prompt growth, query latency).
- Labels: integration-tested locally; inference mock-tested only (fixture
  provider). Not live-service verified.

## Phase 5 - evidence (local, 2026-12-19)

- Backend: 1501 passed, 0 skipped (mongo:7, FFmpeg, REQUIRE_INTEGRATION), 93%;
  real PDFs built at test time (multi-page, scanned, encrypted, damaged);
  real-MongoDB tenant scoping and dedup; retrieval recall@1 6/7 on the
  labelled set, abstention on irrelevant queries.
- Frontend: Vitest 233 (85.11% statements, 78.38% branches); mocked
  Playwright 56 + 2 device skips; real-backend Playwright 34, including upload
  -> worker indexing -> search/abstain -> reader suggestions -> analysis with
  a guideline citation beside the rule.
- Defects found by the browser journey and fixed: BM25 abstained on exact
  matches in one-chunk corpora (added term-coverage relevance); citations
  quoted whole chunks including unrelated/injected text (now the supporting
  sentence).
- Labels: integration-tested locally. No embedding provider; nothing reaches AWS.

## Phase 6 - evidence (local, 2026-12-19)

- Backend: 1514 passed, 0 skipped (mongo:7, FFmpeg, REQUIRE_INTEGRATION):
  full review through real tools and the real pipeline; stale, replayed,
  wrong-hash and cross-account approvals refused; tampered tool/arguments
  refused; step and wait budgets; cancel; lease-expiry recovery; injected
  finding text cannot change the plan; concurrent approvals on real MongoDB.
- Frontend: Vitest 240; real-backend Playwright 35 (journey: upload ->
  start review -> approve analysis -> real worker -> approve proposals ->
  completed, audited run, axe clean).
- Labels: integration-tested locally; analysis via the fixture provider only.
  No model plans anything (by design, ADR 0012).

## Phase 7 - evidence (local, 2026-12-19)

- Measured on an annotated clip: fixed 1 fps (4 frames) misses a 0.4 s
  event; adaptive (6 frames, +2 scene changes) samples it. Audio activity
  matches ground truth (2.0 s sound, 2.0 s silence +-0.25 s).
- Backend 1523 passed (mongo, FFmpeg). Frontend Vitest 244; real-backend
  Playwright 36 including an adaptive-worker journey (coverage statement,
  timeline, axe clean).
- Not built: dedicated OCR and speech transcription (no local tool;
  Textract/Transcribe are paid). Stated in the product.

## Phase 8 - evidence (local, 2026-12-19)

- Backend 1531 passed (mongo, FFmpeg): edit validation and revision binding,
  blur/mask builds verified by pixels with the source byte-identical, overlay
  without an image refused at route and repository, preview, queue
  regression.
- Frontend Vitest 251; real-backend Playwright 37 incl. propose -> mask ->
  preview -> save -> approve revision -> real worker build -> output playback
  -> verdict (verification_failed with the scripted provider: honest).
- Three defects found by that journey, fixed (ADR 0014).

## Phase 9 - evidence (local, 2026-12-19)

- Verification: same-policy pinning, inconclusive on policy change or an
  unexamined window, rule/IoU-aware matching, provenance
  (`test_verification_evidence.py`).
- Evaluation: deterministic real runs over dataset-v1 with the scripted
  provider (dev P 33.3% n=9, R 30.0% n=10; test P/R 20.0% n=10) - harness
  numbers, not a model benchmark (`test_evaluation.py`, 10).
- Backend 1550 passed with mongo; Vitest 255; real-backend Playwright 38
  (evaluation dashboard; verdict evidence in the correction journey).

## Phase 10 - evidence (local, 2026-12-19)

- `test_reports.py` (16): exact aggregation against seeded results, snapshot
  immutability and hashing, CSV formula escaping and no tokens, privacy,
  UTC day bucketing and range limits, bounds.
- Real-backend journey: analyse -> generate report -> CSV downloaded by the
  browser and inspected -> analytics table, axe clean.
- Backend 1566 passed (mongo), 93%; Vitest 260; mocked Playwright 56 + 2
  device skips; real-backend Playwright 39.

## Phase 11 - evidence (local, 2026-12-19)

- Shared rate limits (fake + real MongoDB concurrency: exactly 10 of 30),
  degraded fallback, production guard; backpressure 503 with Retry-After;
  request ids and JSON logs; Motor -> PyMongo async; FastAPI 0.168.3 with
  zero test warnings; pip-audit clean on both locks.
- Load: p50/p95/p99 at concurrency 1 and 20 (ADR 0017); fault: MongoDB
  outage -> readiness 503, liveness 200, sign-in 503, recovery 2.5 s.

## Outstanding blockers (all phases)

- Owner: rotate any environment's historical `JWT_SECRET_KEY`; revoke the
  exposed 21st.dev key (blocks production deployment).
- Phase 3 full cloud-operational acceptance needs an authorized real S3 +
  Bedrock run.
- ~~Phase 5 embedding provider~~ resolved by ADR 0019 (local, free).
- ~~Phase 7 OCR/transcription~~ resolved by ADR 0020 (local, free; English
  speech only).
- Phase 8: generated replacement images need a paid provider; Nova Canvas
  reached end of life on 2026-09-30 (docs/COMPLETION_MATRIX.md §3).
- Phase 9: authorize (or not) a real Nova evaluation run (paid; ~37 frames
  per split at the verified prices, well under $1) to replace scripted
  numbers with model measurements.
- Manual screen-reader, Windows High Contrast, real zoom and text-spacing
  checks remain undone.
- The consolidated owner list is docs/COMPLETION_MATRIX.md §4; costed
  deployment options are in docs/operations/DEPLOYMENT_OPTIONS.md.

## Hybrid local-AI program (2026-12-21)

Owner directive: local-first hybrid AI, $0 additional spend, AWS mode
preserved. Commits from `badb2f5` to `83b2299`, all pushed.

| Milestone | ADR | Evidence |
| :-- | :-- | :-- |
| Local vision-language analysis (default provider) | 0021 | real-model tests; CI green on `7aa7ba9` |
| Model-driven workflow planning | 0022 | 26 tests (3 real); planner-v1 14/14 final |
| Persistent local storage (SeaweedFS) | 0023 | conformance probe; compose smoke PASS with the real model |
| Real-model evaluation | 0024 | docs/evaluation/*.json |
| Automatic region tracking | 0025 | 11 tests; IoU 0.996 |
| Local replacement-image generation | 0026 | **implemented; real-model verification pending** (download) |
| End-to-end on the stack | - | scripts/local_ai_journey.py PASS twice; screenshots in Git history at `c804024` |

## Final engineering closure (2026-12-21)

| Item | Result |
| :-- | :-- |
| Image generation | Implemented; **real verification blocked** (download stopped twice by host memory protection, poor bandwidth). ADR 0026 status update. |
| Browser playback | H.264/AAC copies for unplayable uploads (ADR 0027); plays and seeks in Edge |
| Spoken phrases | Deterministic normalization (ADR 0020 addendum), 19 cases |
| Real evaluation | real-v1, 19 licensed photographs: F1 0.86, IoU 0.74, 3/6 decoys flagged (ADR 0024) |
| Localization | local-box-v3: synthetic IoU 0.377 -> 0.48, real 0.61 -> 0.74 |
| Resources | ADR 0028: adaptive context window, keep_alive, duplicate-frame reuse, recovery hints |
| Frontend review | 15 pages in Edge, 0 axe WCAG 2.2 A/AA violations, no 200%-zoom overflow |
| Deployment | journey PASS on the rebuilt stack; backup and restore tested |
| Release prep | RELEASE_NOTES (draft v0.9.0), LICENSING_AND_VERSIONING, DEMO_WALKTHROUGH; no tag |

## Release closure (2026-12-22)

| Item | Result |
| :-- | :-- |
| Image generation | **Verified**: model downloaded and checksummed; 14/14 tests including real inference; 26-44 s per image; peak 5.6 GB (low-memory setting); full workflow in the stack (`850d8fd`) |
| Accessibility | Keyboard, forced colours, text spacing and reflow checked; video focus ring and title tooltips fixed (`61f839c`) |
| Credentials | Exact owner steps: docs/operations/OWNER_CREDENTIAL_ACTIONS.md (not confirmed) |
| Licence | Apache-2.0 text and NOTICE prepared (docs/proposed/); dependency scan recorded; not adopted |
| Release | Draft v0.9.0 notes; **no tag** |

## Product closure (2026-12-24)

| Item | Result |
| :-- | :-- |
| Owner's advert | Three true issues with exact times; can and claim corrected and verified, frame by frame |
| Held-out adverts (10 clips, 2 runs) | Precision 0.85 -> 1.00, recall 0.92 unchanged; model calls 62 -> 30 |
| Correction and verification | Windows reach the scene cut; named outcomes; 8/8 verdicts correct |
| Product pages | Phase wording, ids and endpoints removed; axe at 3 widths |
| Evidence | docs/quality/PRODUCT_QUALITY_REPORT.md, ADR 0032 |
| Not done | Public deployment, credential confirmation, licence, tag (owner) |

## Pre-deployment completion (2026-12-24)

| Item | Result |
| :-- | :-- |
| Photographs (42, licensed) | Repeated: precision 0.86, recall 1.00, same verdict on every picture |
| Held-out adverts | 12 of 12 found, 0 false alarms; the half-second claim, missed before, prompted the text probe and is no longer unseen evidence |
| Access | Invitations and recovery links, single-use, stored as digests; verified on the production-mode stack |
| Operations | Backup, restore of data **and media**, health check, log rotation, memory limits |
| Deliverables | Recording with captions, portfolio page, runbook, capacity report, portfolio notes |
| Not done | Publishing the page, opening a tunnel, any host, credential confirmation, licence, tag (owner) |
