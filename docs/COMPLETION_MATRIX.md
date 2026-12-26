# NovaFlow completion matrix (2026-12-21, updated after the hybrid local-AI program)

> **Historical.** Current status: [DEPLOYMENT_READINESS](quality/DEPLOYMENT_READINESS.md).

This compares every phase of PROMPTS.md (upgrade Phases 0-13) with the code
and evidence at `main`. **NovaFlow is not fully complete.** Every
engineering item that can be done for free is built and tested. What
remains needs paid services, cloud authorization, credentials or owner
decisions (§4).

> **Update 2026-12-22 (quality audit):** see `docs/quality/README.md`.
> **Current verdicts are in `docs/quality/DEPLOYMENT_READINESS.md`**; the counts
> below are of their date. Changes since this matrix:
> - backend **1,780 passed, 0 skipped** from a clean clone;
> - Vitest **274**;
> - real-v1 brand confusion is mitigated by a close-up second look that
>   shows the brand text read on each finding's crop (item 6);
> - the worker heartbeat and LF checkout defects are fixed;
> - D-008 (slow recovery) was proven to be host sleep; D-014 fixed two
>   CloudFormation deploy blockers (`docs/quality/CLOSURE.md`).

## Categories

| Category | Meaning (labels per CLAUDE.md §11.6) |
| :-- | :-- |
| **A. Verified** | Integration-tested against real local dependencies: MongoDB, FFmpeg, and the local models and engines, in CI and on this host |
| **B. Verified with substitutes only** | Works end to end, but the external service is replaced by a labelled substitute: Moto for S3, or the scripted provider for Amazon Nova |
| **C. Partial** | Built, but part of the requirement is missing |
| **D. Missing** | Not built |
| **E. Blocked externally** | Needs spend, cloud authorization, credentials or an owner decision |

Evidence base at the time of writing: backend **1639 passed, 0 skipped, 0
warnings** with real MongoDB, FFmpeg, OCR, Whisper and embeddings. Vitest
**264**. CI on `5682731` (OCR and transcription): **all nine hosted jobs
green** (CI 50750395400, Security 50750395407). The real-backend browser
journey asserts real OCR, transcription and hybrid retrieval output.

## 1. The ten focus areas

| # | Capability | Category | Evidence and gap |
| :-- | :-- | :-- | :-- |
| 1 | Multimodal video analysis | **A (local mode); B then E (Amazon Nova)** | **Local:** `qwen3.5:4b` via Ollama is the default provider (ADR 0021), measured on dataset-v2: P/R/F1 0.79 on 43 frames, no false positive on distractors (ADR 0024), and run end to end on the Compose stack (`scripts/local_ai_journey.py`). **Nova:** the adapter is unchanged and contract-tested; no real call has been made (CLOUD_VALIDATION_PLAN.md, $1 ceiling). |
| 2 | Object storage | **A (local SeaweedFS); B then E (Amazon S3)** | SeaweedFS replaces Moto in Compose (ADR 0023). Measured: it enforces POST policies, conditional reads and copies, SigV4 and SSE-S3, and data survives restarts (compose smoke PASS). Amazon S3 is unchanged and not live-verified. |
| 3 | Advanced RAG, embeddings and semantic retrieval | **A** (new, ADR 0019) | Local bge-small-en-v1.5 embeddings at a pinned revision with every file SHA-256-verified, hybrid BM25 plus cosine with reciprocal-rank fusion, tenant filter in the query, abstention, sentence-level citations. Measured: paraphrase recall@1 went from 0/6 (keyword) to 6/6 (hybrid). The real-backend browser journey asserts hybrid ranking. Not built: a vector database (not needed at the current caps), and a paid provider (optional). |
| 4 | OCR and speech transcription | **A** (new, ADR 0020) | Local RapidOCR on every analysed frame, local Whisper base.en transcript, audio rules with phrase checks, and a workspace panel with seek. Real-engine tests on synthetic clips, plus an end-to-end pipeline test. Limits: transcription is **English only**, OCR is not exhaustive, and accuracy on real footage is unmeasured. |
| 5 | AI-generated replacement images | **A (local, verified with real inference)** | LCM Dreamshaper v7 ONNX on CPU (ADR 0026): all files SHA-256-verified; 14/14 tests including real inference; 26-44 s per 512x512 image; peak 5.6 GB (low-memory settings); full generate, preview, approve, build and verify workflow run inside the stack. Limits: cannot render text (garbled lettering); needs about 6 GB free. |
| 6 | Real-model accuracy evaluation | **A (local model; synthetic + small real set); E (Nova)** | Synthetic dataset-v2: semantic detection 33/33, mean IoU 0.48. real-v1 (19 licensed Wikimedia photos, hand-labelled): F1 0.86, mean IoU 0.74, 3/6 decoys falsely flagged. Planner 14/14. OCR CER 0, ASR WER 3% (ADR 0024 with addenda). 2026-12-22: the close-up second look read the true brand on 3/3 spurious findings, but its yes/no judgment was unreliable, so only the reading is shown; precision unchanged. Small sets: indicative only. |
| 7 | Complete agentic AI workflows | **A** | The local model proposes each tool call; deterministic validation (allowlist, typed arguments, preconditions) decides, with up to 2 replans and a rule fallback; approval gates are unchanged (ADR 0022). Verified with the real model: tests, the planner-v1 evaluation, and the end-to-end journey (3 of 3 steps planned by the model). |
| 8 | Video remediation and verification | **A** | Overlay, blur and mask, fixed or tracked (ADR 0025); browser playback copies for unplayable uploads (ADR 0027); verification by real local re-analysis, with the target finding and other findings kept separate. Journey PASS on the rebuilt stack. |
| 9 | Production deployment | **A (local zero-cost); E (public/AWS)** | Compose with real local AI and SeaweedFS; generated secrets; backup and restore **tested** (MongoDB counts identical, encrypted media read back); smoke kill/restart PASS; resource bounds (ADR 0028). LOCAL_DEPLOYMENT.md. |
| 10 | Final portfolio release | **C (release-ready, owner-gated)** | README, draft v0.9.0 notes, demo script, screenshots, accessibility record (0 axe violations; keyboard, forced colours, text spacing and reflow checked), Apache-2.0 text and NOTICE prepared in docs/proposed/, dependency licence scan. Owner: credentials, licence adoption, tag, screen-reader pass, recorded demo. |

## 2. Phase by phase against PROMPTS.md

| Phase | Requirement highlights | Status |
| :-- | :-- | :-- |
| 0 Cleanup | Old frontend removed, knowledge preserved | **A** |
| 1 Frontend foundation | Next.js + design system, live status | **A** |
| 2 Accounts, projects | Opaque sessions, CSRF/Origin, revisioned private projects | **A** |
| 3 Core video pipeline | Upload to S3, durable job, FFmpeg, Nova, findings, workspace | **A** for local parts (MongoDB, FFmpeg, worker kill and recover). **B** for S3 and Nova. Real end-to-end cloud acceptance: **E** |
| 4 Brand policies | Versioned rules, pinning, per-rule outcomes, editor | **A** with the scripted model. Audio rules now have deterministic phrase checks (ADR 0020) |
| 5 RAG | Ingestion, tenant-filtered retrieval, citations, abstention, suggestions; embedding provider | **A**. The provider is now local and free (ADR 0019). A paid provider is optional |
| 6 Agentic | Typed tools, persisted runs, budgets, approvals, recovery, UI timeline | **A** (deterministic planner). Model-driven planning: **E**/owner decision |
| 7 Multimodal | Adaptive sampling, scene changes, OCR, audio, coverage, timeline | **A**. OCR and English transcription are built (ADR 0020). Multilingual speech: **D** |
| 8 Remediation | Evidence-linked edits, approval, separate output, limits visible | **A** for overlay, blur and mask. Generated replacement images: **D/E** (Canvas EOL). Motion tracking: **D** |
| 9 Verification and evaluation | Re-analysis, verdicts, dataset, metrics, dashboard | **B**. Real-model metrics: **E** |
| 10 Reports | Snapshots, analytics, CSV, print to PDF | **A** |
| 11 Hardening | Shared limits, backpressure, observability, load and fault tests | **A**. Credential rotation and manual accessibility checks are owner items |
| 12 Deployment | Compose, images, topology, cost model | Local **A**. Live: **E** |
| 13 Release | Audit, docs, walkthrough, licence, tag | **C**. Owner items open |

## 3. Options investigated for what is still missing

| Gap | Free or local | AWS-native | Recommendation |
| :-- | :-- | :-- | :-- |
| Real Nova analysis | None: a local vision LLM such as a Qwen-VL class model would be a *different model*, so it is not Nova verification | Bedrock Nova Pro v1 / Lite v1 / Nova 2 Lite (prices in DEPLOYMENT_OPTIONS.md §0) | Run CLOUD_VALIDATION_PLAN.md (at most $0.07), then compare models with the harness |
| Real S3 | MinIO or LocalStack enforce more than Moto, but they are still emulators, not AWS evidence | One private bucket, deleted after the test | Run with the Nova validation (under $0.01) |
| Generated images | Stable Diffusion inpainting runs locally but needs a GPU and multi-GB models, and is impractical on this CPU host | Nova Canvas: **EOL**. Nova 2 Omni: image output at $0.044 per 1K output image tokens, inpainting support **unverified**. Stability AI image services on Bedrock: availability and price **not verified here** | Owner decision. Verify an inpainting-capable Bedrock model and its schema from official docs first. Overlay, blur and mask stay the working path |
| Real-model accuracy | n/a (needs the real model) | Bedrock calls over dataset-v1 | Authorize about $1. A licensed real-footage set is an owner decision |
| Model-driven agent planning | A local LLM through a runtime such as Ollama: a new provider, a several-GB model, CPU-slow | Nova tool use through Converse, per-token | Keep the deterministic planner, which is safer and free. Add model proposals only with an owner decision and a budget |
| Multilingual speech | Whisper small/medium multilingual (larger, untested) | Amazon Transcribe, $0.006 per minute | Owner decision on languages |
| Motion tracking | OpenCV trackers (CSRT/KCF) are free and would need validation | Rekognition Video, $0.10 per minute | A future slice: free but sizeable |

## 4. Remaining owner actions and authorizations

1. **Credentials: answered 2026-12-26.** `JWT_SECRET_KEY` was replaced. The
   owner chose not to revoke the exposed 21st.dev key, which NovaFlow does
   not use (docs/security/AUTHENTICATION.md §7).
2. **Spend authorization for the cloud proof (Option A):** an AWS account
   with Nova access in us-east-1, a least-privilege principal, an AWS
   Budget alert, and approval of CLOUD_VALIDATION_PLAN.md with its **$1
   ceiling**. Worst case $0.07.
3. **Evaluation spend:** 43 Nova frames on dataset-v2 (the same set the local
   model was scored on, ADR 0024), well under $1. Say
   whether a licensed real-footage dataset should be sourced.
4. **Default model (§9 q6):** choose between Nova Pro v1, Nova Lite v1 and
   Nova 2 Lite after step 3.
5. **Deployment choice:** Option A ($0/month), B (about $45 to $78/month
   plus inference) or C (about $198 to $219/month plus inference), with a
   monthly ceiling.
6. ~~Generated replacement images~~ resolved: local generation is verified
   with real inference (ADR 0026), and no spend is needed.
7. ~~Agent planning~~ resolved: the local model plans, validated by fixed
   rules (ADR 0022). Funding Nova planning stays optional.
8. **Release:**
   - Approve and record the walkthrough (docs/DEMO_WALKTHROUGH.md).
   - Adopt the licence: move docs/proposed/LICENSE and NOTICE to the root.
   - Approve the v0.9.0 tag and GitHub release.
   - Do a screen-reader pass and real High Contrast theme check
     (docs/ACCESSIBILITY_CHECKS.md lists what was automated).
