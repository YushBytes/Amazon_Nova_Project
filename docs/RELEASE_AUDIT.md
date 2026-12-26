# Release audit (upgrade Phase 13) — 2026-12-19

> A dated record. Current verdicts and counts:
> [DEPLOYMENT_READINESS](quality/DEPLOYMENT_READINESS.md).

Scope: every advertised capability, checked against the code and its evidence.
Labels follow CLAUDE.md §11.6. **No capability is Live-service verified or
Deployed and verified**: no AWS, Bedrock or Atlas call has ever been made
(authorized spend: $0).

Evidence base:
- Backend: 1577 tests with a real MongoDB, FFmpeg and Moto; 0 skipped, 0
  warnings.
- Frontend: Vitest 260; mocked browser 56 passed and 2 skipped
  (device-specific); real-backend browser 40 (CI run 50454808497).
- Compose: smoke test with crash recovery (DEPLOYMENT.md §1).
- CI: all nine hosted jobs green on `6510b59`.

## Capabilities

| Capability | Label | Evidence / limit |
| :-- | :-- | :-- |
| Accounts, server-side sessions, CSRF, revocation | Integration-tested | Real MongoDB; journeys 1-5, CSRF journeys. No email service. |
| Private projects (revisioned, archive/restore) | Integration-tested | Journeys 1-4, search/sort/pagination journey. |
| Direct-to-S3 upload, finalize, ownership | Integration-tested against Moto | Moto enforces no POST policy, so S3 behaviour is unverified. |
| Durable worker, leases, crash recovery | Integration-tested | Killed host worker in the browser suite; `docker kill` in the Compose smoke test. |
| Frame analysis via Bedrock Converse | **Mock-tested** | Scripted fixture provider, labelled "Test provider - not Amazon Nova". Request shape checked against botocore's model only. Accuracy is unmeasured. |
| Adaptive sampling, audio activity | Integration-tested | Real FFmpeg; Phase 7 journey. Not exhaustive; not audio content analysis. |
| Versioned brand policies, per-rule outcomes | Integration-tested (fixture model) | Phase 4 journey. Visual outcomes are model judgments. |
| Guideline retrieval (BM25 + local embeddings, citations, suggestions) | Integration-tested | Real model (ADR 0019); paraphrase recall@1 0/6 -> 6/6 on the fixture; Phase 5 journey asserts hybrid ranking. |
| On-screen text (OCR) and English transcription | Integration-tested | Real RapidOCR and Whisper on synthetic clips and through the pipeline (ADR 0020); Phase 7 journey. Not exhaustive; accuracy on real footage unmeasured. |
| Audio rules (phrases in the transcript) | Integration-tested | Exact-word matching; never "passed" (ADR 0020). |
| Bounded review workflows with approvals | Integration-tested | Phase 6 journey; action-hash approvals. |
| Owner-approved corrections (overlay, blur, mask) | Integration-tested | Real FFmpeg pixels; Phase 8 journey. A concealment, never inpainting. No image generation. |
| Verification of corrected outputs | Integration-tested (fixture model) | Phase 9 journey; inconclusive on a policy change or an uncovered window. |
| Evaluation harness | Locally tested | Scripted provider only; its numbers are NOT model accuracy. |
| Reports, analytics, CSV, print to PDF | Integration-tested | Phase 10 journey; formula-safe CSV. |
| Shared rate limits, atomic backpressure | Integration-tested | Cross-process tests on real MongoDB (exactly 10/30; exactly 5/12). |
| Request ids, JSON logs, health probes | Integration-tested | Fault test: readiness 503 and liveness 200 during an outage. |
| Responsive / accessible UI | Integration-tested (automated) | Every page at 320/768/1280 px, axe WCAG 2.2 AA clean. **No manual screen-reader, High Contrast or real-zoom test.** |
| Local Docker deployment | Integration-tested | Images build, non-root, loopback ports; smoke PASS. |
| Production deployment | **Incomplete (blocked)** | Plan and cost model only (DEPLOYMENT.md). |

## Release blockers and owner decisions

1. **Credentials: answered 2026-12-26.** `JWT_SECRET_KEY` was replaced. The
   owner chose not to revoke the exposed 21st.dev key (accepted risk; NovaFlow
   does not use it).
2. **Cloud authorization:** an approved plan, a spend ceiling and the first
   measured Bedrock calls (CLOUD_VALIDATION_PLAN.md). Until then accuracy,
   cost per frame and S3 policy enforcement are unverified.
3. **Default model id (§9 q6):** Nova Pro v1 is Active, with an EOL stated
   only as "no sooner than 12/4/2025". Choose and evaluate the shipping
   default.
4. **License / CONTRIBUTING:** not added; this needs the owner's license
   decision. The repository is public with no license, so all rights are
   reserved by default.
5. **Manual accessibility checks:** screen reader, Windows High Contrast and
   real browser zoom.
6. **Visual walkthrough approval:** the owner reviews the current UI; the CI
   artifacts and `snap()` screenshots are the starting point.
7. **Version, tag and GitHub release:** only on explicit owner approval. Draft
   notes are below.

No release-blocking *code* defect is known. The two UI defects the quality
sweep found are fixed (`fecd627`).

## Draft release notes (not published)

**NovaFlow 1.0.0 (draft)**: a multimodal video-compliance workspace, verified
locally with substitutes for every paid service.

- Accounts with server-side sessions; private projects.
- Direct-to-S3 uploads analysed by a durable, crash-recovering worker.
- Versioned brand policies with per-rule outcomes and cited guideline passages.
- Bounded, human-approved review workflows.
- Owner-approved corrections (overlay, blur, mask) and evidence-based
  verification of the corrected output.
- Immutable report snapshots and analytics.
- Shared rate limits, atomic backpressure, request correlation.
- A one-command local Docker stack.

Known limits: no live AWS/Bedrock run yet; detection accuracy unmeasured;
English-only transcription; no image generation (Nova Canvas is retired); 1 fps baseline sampling; manual
assistive-technology checks pending.
