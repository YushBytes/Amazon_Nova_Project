# NovaFlow completion matrix (2026-12-21)

This compares every phase of PROMPTS.md (upgrade Phases 0-13) with the code
and evidence at `main`. **NovaFlow is not fully complete.** Every
engineering item that can be done for free is built and tested. What
remains needs paid services, cloud authorization, credentials or owner
decisions (§4).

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
| 1 | Real Amazon Nova multimodal analysis | **B, then E** | Bedrock Converse adapter, strict parsing, usage and cost accounting, policy prompts and reuse fingerprints are built and tested with the scripted provider. The request shape is checked against botocore only. **No real Nova call has ever been made**, so accuracy and real token counts are unmeasured. Needs: CLOUD_VALIDATION_PLAN.md, at most $0.07 against a $1 ceiling. |
| 2 | Real AWS S3 integration | **B, then E** | Presigned POST, finalize, versioned reads, SSE, lifecycle and the CloudFormation template are built and tested against Moto. Moto enforces neither POST policies nor copy conditions, so the S3 security behaviour is **unverified**. Needs: the same validation run. |
| 3 | Advanced RAG, embeddings and semantic retrieval | **A** (new, ADR 0019) | Local bge-small-en-v1.5 embeddings at a pinned revision with every file SHA-256-verified, hybrid BM25 plus cosine with reciprocal-rank fusion, tenant filter in the query, abstention, sentence-level citations. Measured: paraphrase recall@1 went from 0/6 (keyword) to 6/6 (hybrid). The real-backend browser journey asserts hybrid ranking. Not built: a vector database (not needed at the current caps), and a paid provider (optional). |
| 4 | OCR and speech transcription | **A** (new, ADR 0020) | Local RapidOCR on every analysed frame, local Whisper base.en transcript, audio rules with phrase checks, and a workspace panel with seek. Real-engine tests on synthetic clips, plus an end-to-end pipeline test. Limits: transcription is **English only**, OCR is not exhaustive, and accuracy on real footage is unmeasured. |
| 5 | AI-generated replacement images | **D, then E** | Owner-supplied overlay, blur and mask corrections are **A** (real FFmpeg pixels). **No generator exists.** Nova Canvas, the planned provider, **reached end of life on 2026-09-30**. Candidates are in §3. Each is paid, or needs a GPU, and needs a schema verified against official docs. |
| 6 | Real-model accuracy evaluation | **C, then E** | The harness, dataset-v1 (8 synthetic clips), IoU and temporal matching, precision/recall/F1 and the dashboard are built. Only the scripted provider has been run, and its numbers are **not** model accuracy. Needs: about 37 Nova frames of spend (well under $1) and an owner decision on a licensed or real annotated dataset. |
| 7 | Complete agentic AI workflows | **A for the bounded design; C against the literal prompt** | A durable, leased, approval-gated multi-step workflow over real tools: inspect, analyse, retrieve guidelines, propose, plan verification. Action-hash approvals and budgets. The planner is **deterministic** by decision (ADR 0012). PROMPTS.md expects model-proposed tool calls validated at the boundary, and **no model chooses tools**. A Nova tool-use planner is paid; a local LLM planner needs a model choice. Both are owner decisions. |
| 8 | Video remediation and verification | **A (corrections); B (verification)** | Proposals, edits, approval of an exact revision, real FFmpeg overlay, blur and mask output as a separate video with the source unchanged, and re-analysis of the output with the pinned policy. Verification verdicts use the scripted provider until item 1 runs. Tracking across frames is a fixed window. Automatic motion tracking is **D**. |
| 9 | Production deployment | **C (local), then E** | Hardened images, Compose stack, smoke test with `docker kill` recovery, and the real-backend browser suite against containers. **No live deployment.** Three costed options are in DEPLOYMENT_OPTIONS.md. Free engineering left: a production Compose override with TLS (Option B) and infrastructure-as-code for ECS (Option C). Neither can be verified without a host. |
| 10 | Final portfolio release | **C, then E** | Release audit, README, draft notes and CI evidence exist. Waiting on the owner: walkthrough approval, licence, version/tag/release, manual assistive-technology checks. |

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

1. **Credentials (blocks any deployment):** rotate `JWT_SECRET_KEY` wherever
   the historical literal was ever used, and revoke the exposed 21st.dev API
   key. Confirm both.
2. **Spend authorization for the cloud proof (Option A):** an AWS account
   with Nova access in us-east-1, a least-privilege principal, an AWS
   Budget alert, and approval of CLOUD_VALIDATION_PLAN.md with its **$1
   ceiling**. Worst case $0.07.
3. **Evaluation spend:** about 37 Nova frames on dataset-v1, under $1. Say
   whether a licensed real-footage dataset should be sourced.
4. **Default model (§9 q6):** choose between Nova Pro v1, Nova Lite v1 and
   Nova 2 Lite after step 3.
5. **Deployment choice:** Option A ($0/month), B (about $45 to $78/month
   plus inference) or C (about $198 to $219/month plus inference), with a
   monthly ceiling.
6. **Generated replacement images:** whether to pursue a paid
   inpainting-capable provider now that Nova Canvas is retired.
7. **Agent planning:** keep the deterministic planner, or fund a
   model-driven planner.
8. **Release:** walkthrough approval, licence choice, version/tag/GitHub
   release, and manual screen-reader, High Contrast and zoom checks.
