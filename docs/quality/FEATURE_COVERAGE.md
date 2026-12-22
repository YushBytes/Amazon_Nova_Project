# Feature inventory and test traceability (quality audit, 2026-12-22)

Every user-facing capability is listed with the evidence that exercises it.
Labels follow `CLAUDE.md` §11.6:

- **Mock** - tested with external services stubbed;
- **Integ** - against a real local dependency (MongoDB, FFmpeg, SeaweedFS,
  Ollama);
- **Stack** - through the running Compose stack over HTTP or in a real
  browser;
- **Live** - against the real cloud service.

Nothing in this table is Live, because no AWS or Bedrock call was made.

Test counts are `def test_` functions per file. Parametrised cases make the
collected total larger: 1,718 collected without MongoDB, plus 61 that need
it.

| Area | Capability | Backend tests | Frontend / browser | Stack evidence (this audit) | Label |
| :-- | :-- | :-- | :-- | :-- | :-- |
| Accounts | sign-up, sign-in, sign-out, session, password change, sign-out-others | `test_security_auth` (73), `test_security_signup_roles`, `test_integration_phase2` | `auth.spec.ts`, `journeys.spec.ts`, `real-backend.spec.ts` | `scripts/audit_api.py`: cookie flags, 401 without a session, no enumeration, password change ends other sessions, logout | Stack |
| | rate limiting (shared, MongoDB) | `test_security_rate_limit` (28), `test_shared_limits` | - | probe: 429 after repeated failed logins | Stack |
| | CSRF + Origin guard | `test_security_auth`, `test_security_routes` | - | probe: missing token and foreign Origin refused | Stack |
| Projects | create, rename (revisioned), search, paginate, archive, restore | `test_projects_routes` (35), `test_migrate_projects` | `projects.test.tsx`, `journeys.spec.ts` | probe: 409 on stale revision, literal search (`.*` finds nothing), 400 on a bad cursor, markup stored literally | Stack |
| | cross-tenant isolation | `test_projects_routes`, `test_security_routes` | - | probe: 404 for 12 foreign-resource operations | Stack |
| Policies | rules, validation, publish, immutable versions, assignment | `test_brand_policy`, `test_policy_routes`, `test_pipeline_policies` | `policies` tests, `videos.spec.ts` | probe: invalid rule reported; v1 unchanged after a draft edit; foreign policy 404 | Stack |
| Guidelines (RAG) | PDF ingest, chunking, BM25 + local embeddings, citations | `test_documents`, `test_document_routes`, `test_embeddings` (+ real model `test_embeddings_model`) | knowledge tests | probe: non-PDF refused, malformed PDF ends `failed`, foreign search 404; earlier `local_ai_journey.py` | Integ / Stack |
| Videos | presigned upload, finalize, size and type checks | `test_video_uploads` (37), `test_source_store` | `videos.spec.ts` | probe: bad extension, over-size declaration, **oversized body refused by storage (D-002, fixed)** | Stack |
| | playback copy, scoped media tokens | `test_playback`, `test_security_media_tokens` (26) | - | probe: traversal refused; a token for one video cannot fetch another | Stack |
| Analysis | durable queue, leases, retries, recovery | `test_job_queue_and_worker` (41), `test_pipeline_state`, `test_pipeline_attempts`, `test_recover_jobs_cli`, `test_worker_processes` | - | `scripts/compose_smoke.py` (see PERFORMANCE_AND_RELIABILITY.md) | Integ / Stack |
| | frame extraction, adaptive sampling, audio activity | `test_extractor`, `test_adaptive_sampling` (FFmpeg) | - | journeys | Integ |
| | local vision model (Ollama) | `test_local_analysis` (36; 3 real-model) | - | real-v1 + synthetic evaluation (AI_EVALUATION.md) | Integ |
| | close-up second look (new) | `test_local_analysis` (5 new) | `videos.test.tsx` | real-v1 run with the shipped code | Integ |
| | OCR, ASR, phrase rules | `test_media_text` (24) | - | earlier real-engine runs (ADR 0020) | Integ |
| | Amazon Nova (Bedrock) | `test_analysis_provider` (22) | - | **not run: paid, not authorized** | Mock |
| Agents | bounded workflows, approvals with hash binding, local planner | `test_agent_workflows`, `test_agent_planner` (+ real planner eval 14/14) | workflow tests | probe: foreign video workflow 404 | Integ |
| Remediation | propose, edit, approve, overlay/blur/mask, reconstruct | `test_remediation_*` (235 total), `test_reconstruction` (49), `test_integration_ffmpeg_reconstruction` (25) | `videos.spec.ts` | earlier `local_ai_journey.py` journey 3 | Integ |
| | local image generation | `test_image_generation` (12; real-model 14/14 in ADR 0026) | - | `scripts/image_generation_journey.py` (earlier round) | Integ |
| Verification | output re-analysis, evidence rules | `test_verification` (35), `test_verification_evidence` | - | journeys 3-4 | Integ |
| Tracking | Median Flow | `test_tracking` (11) | - | ADR 0025 measurements | Integ |
| Reports | snapshots, CSV (formula-safe), analytics | `test_reports` | `videos.spec.ts` (report + CSV) | probe: foreign report 404; load test on analytics | Stack |
| Evaluation | read-only evaluation pages | `test_evaluation` | evaluation tests | crawl | Stack |
| Health | live / ready / worker | `test_job_queue_and_worker`, `test_observability` | `status.spec.ts` | probe: all three healthy | Stack |
| UI | every route at four viewports, no console/page/request errors | - | 274 Vitest, Playwright mocked + integration | `frontend/scripts/ui-crawl.mjs`: 60 page visits, 0 problems | Stack |
| Accessibility | axe, keyboard, forced colours, text spacing, 320 px | - | `a11y-manual-checks.mjs`, Playwright axe | earlier round: 0 axe violations on 15 pages | Stack |
| | screen reader, genuine Windows High Contrast | - | - | **not performed** | Incomplete |

## Gaps that remain

- **Amazon Nova / Bedrock**: Mock only. This is an owner decision (cost).
- **Manual assistive technology** (NVDA/Narrator, real High Contrast):
  not performed.
- **Real AWS** (S3, IAM, CloudFormation): never deployed. SeaweedFS stands
  in for S3 locally (`scripts/s3_conformance.py`).
