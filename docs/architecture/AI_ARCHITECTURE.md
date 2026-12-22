# AI architecture

> **Historical (Phase 1, 2026-12-13). Superseded.** Most of what this page
> calls missing now exists and is measured: local vision analysis (ADR 0021),
> model-driven planning (0022), semantic retrieval (0019), OCR and
> transcription (0020), tracking (0025), image generation (0026) and real
> evaluation (0024). The `safety.py` and `analyzer_nova.py` rows refer to code
> removed in the 2026-12-22 audit. Current state: `docs/COMPLETION_MATRIX.md`
> and `docs/quality/`.

Status: **Phase 1 audit, 2026-12-13**, at `bb4d48a`. **No model has ever been
invoked by this code.** Every AI path is mock-tested; detection quality is
**unmeasured** and no accuracy claim is made anywhere.

## 1. What is actually implemented

| Capability | Where | State |
| :-- | :-- | :-- |
| Per-frame visual compliance analysis with Amazon Nova Pro | `analyzer.analyze_frame_with_nova` → `bedrock_runtime.invoke_model` | Implemented, mock-tested |
| Model id configuration | `config.load_bedrock_model_id()`, `BEDROCK_MODEL_ID`, default `amazon.nova-pro-v1:0`; validated at startup; recorded on each frame row and job | Implemented, tested |
| Prompt | `backend/prompts.py` `SYSTEM_PROMPT` — one static prompt requesting JSON: `scene_description`, `violations[{category, description, confidence, bounding_box[ymin,xmin,ymax,xmax] 0–1000, risk_level}]`, `recommendation` | Implemented |
| Output validation | `detections.parse_frame_analysis`: extracts the JSON object, validates boxes, keeps a missing confidence **missing** (never defaults to 0) | Implemented, tested |
| Retry / billing control | `BEDROCK_MAX_ATTEMPTS` × `AWS_MAX_ATTEMPTS`; throttles retried with backoff, validation errors fail fast | Implemented, mock-tested |
| Per-frame terminal state | each frame ends `audited` or `audit_failed`; a failure never reads as a clean frame | Implemented, tested |
| Remediation proposals | `remediation.py`: deterministic proposal from a persisted finding, confidence gate (`REMEDIATION_MIN_CONFIDENCE`, 0.8), human approval required | Implemented, tested. **No AI involved.** |
| Image generation | `image_provider.NullImageProvider.generate` **raises**; `nova-canvas` is accepted by config but unimplemented | Deliberately not implemented |
| Verification | `verification.py`: re-analysis of the **output** video through the same pipeline; only it may set `verified` | Implemented, mock-tested |
| Standalone CLI | `analyzer_nova.py` (repo root) + root `prompts.py` (prose prompt, diverges from backend) | Implemented, never run against Bedrock |

### Request shape

```mermaid
sequenceDiagram
    participant W as Worker (analyzer)
    participant B as Bedrock Runtime
    participant P as detections.parse_frame_analysis
    participant D as DynamoDB
    W->>B: invoke_model(modelId, body = system prompt + JPEG frame)
    alt throttled / timeout
        B-->>W: retryable error → backoff, bounded attempts
    else validation error (e.g. on-demand not enabled)
        B-->>W: non-retryable → frame audit_failed
    else ok
        B-->>W: assistant text
        W->>P: parse untrusted text
        P-->>W: FrameAnalysis (invalid boxes dropped, missing fields kept missing)
        W->>D: frame row: audited + detections
    end
```

## 2. What is not AI, or not working

| Surface | Reality |
| :-- | :-- |
| `POST /execute` | **501 Not Implemented** (upgrade Phase 1). It previously called `orchestrator.py`, which planned *browser* steps via a Strands method that does not exist (500 on every call). The module was deleted with the browser-automation scope (ADR 0005). |
| ~~`automation.py` (Nova Act)~~ | **Deleted** (ADR 0005). `nova_act` was never installed, so it ran a mock that reported every action as a success. |
| `POST /projects/{id}/chat` | **501 Not Implemented** (upgrade Phase 1); it used to return a fabricated reply with no model call. |
| `safety.py` (Bedrock Guardrails `apply_guardrail`) | Never imported. Would need `BEDROCK_GUARDRAIL_ID`. |
| Tool calling | **None.** No `toolConfig`, no Converse API use, no function calling anywhere. |
| RAG / embeddings / vector search | **None.** |
| OCR, audio / speech-to-text, object tracking | **None.** Sampling is 1 fps; a violation shorter than ~1 s can be missed. |
| Brand-specific policy | **None.** One static prompt for every customer. |
| Evaluation | **None.** No labelled dataset, no metrics. |

## 3. Current limitations

1. Detection quality is unknown — nothing measured.
2. The prompt is generic ("competitor logos, unsafe items, offensive text") and
   has no access to the customer's brand rules.
3. Frame-independent analysis: no temporal context, no tracking, no audio.
4. `invoke_model` with a hand-built body ties the code to Nova's message
   schema; the Converse API would make the model swappable and enable tool use.
5. Two divergent prompts (root vs backend) still await a decision.

## 4. Integration points for future work

| Future capability | Natural seam in today's code |
| :-- | :-- |
| Brand policy engine (Phase 4) | `prompts.SYSTEM_PROMPT` → a prompt built from a per-project policy; `detections` gains a `policy_id` per finding |
| RAG (Phase 5) | Retrieval happens **before** `analyze_frame_with_nova` (policy context into the prompt) and inside remediation proposal construction |
| Agentic workflows (Phase 6) | `pipeline.run_job` and `remediation_executor` are already explicit, leased, state-machine-driven steps — agents should **call these as tools**, not replace them |
| Multimodal (Phase 7) | `extractor` (audio track, OCR pass per frame), `analyzer` (multi-frame windows) |
| Image generation (Phase 8) | `image_provider` contract already exists; only a verified adapter is missing |
| Evaluation (Phase 9) | `verification.py` already separates `target_resolved`, `policy_passed`, `other_findings` |

## 5. Proposed future architecture (planned, not built)

```mermaid
flowchart TB
    subgraph core["Deterministic core (exists)"]
        job[Job state machine]
        rem[Remediation state machine]
        ver[Verification]
    end
    subgraph agents["Agent layer (Phase 6)"]
        plan[Planner agent<br/>Strands or Converse tool loop]
        tools[Tools: get_findings · retrieve_policy ·<br/>propose_remediation · request_review]
    end
    subgraph knowledge["Knowledge (Phase 5)"]
        docs[Brand guideline docs → S3]
        idx[(Vector index — TBD)]
    end
    plan --> tools
    tools --> job
    tools --> rem
    tools --> idx
    docs --> idx
    rem -->|human approval gate| ver
```

Principles: the model **proposes**, the state machines **decide**, a human
**approves**; agents get narrow, typed tools over existing services; every
model call is configurable, bounded in attempts, and logged by id and count
only.
