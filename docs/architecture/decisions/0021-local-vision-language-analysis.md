# ADR 0021: Local vision-language analysis (hybrid provider)

- Status: **Accepted** (agent, under the owner's 2026-12-21 directive:
  "local-first hybrid AI", $0 additional spend, Amazon Nova preserved).
- Spend: **$0.** Inference runs on the operator's own hardware.

## Context

Every analysis so far came from the scripted test provider, because Amazon
Nova needs paid, unauthorized cloud use. The product had no real model output
anywhere. The owner asked for genuine local inference as the default, with
Nova kept as an opt-in cloud mode.

## Hardware assessed (development host, 2026-12-21)

AMD Ryzen 5 5600H (6 cores / 12 threads, AVX2), 15.3 GB RAM, AMD Radeon
RX 5500M with 4 GB VRAM, 51 GB free disk. Ollama 0.40.22 was already
installed and offloads part of a model to this GPU (Vulkan). There is no
CUDA, so vLLM and CUDA builds of llama.cpp are out.

## Options considered

| Option | Verdict |
| :-- | :-- |
| **Runtime: Ollama** (MIT) | **Chosen.** It was already installed, has a stable HTTP API with JSON-schema constrained output (`format`), uses content-addressed (sha256) model storage, does partial GPU offload on this AMD card, and is one container image in Compose. |
| Runtime: llama.cpp server directly | It is the same engine. It would add a build or binary to manage and a model-file layout to manage by hand. |
| Runtime: vLLM / TGI | They need CUDA, which this host does not have. |
| **Model: Qwen3.5 4B** (`qwen3.5:4b`, Q4_K_M, 3.3 GB, Apache-2.0 per `ollama show --license`) | **Chosen.** It does vision, tools and structured output in one model, so one download serves analysis **and** agent planning. It grounds boxes in a 0-1000 space. It was already on disk, so no new download was needed. |
| Model: LLaVA 7B (`llava:latest`, already on disk) | Rejected **on measurement** (table below). It returned no boxes, invented a weapon in an empty scene, was 2-3x slower, and has no tool calling. |
| Larger VLMs (7B-8B Qwen-VL, Gemma 3 12B) | Not downloaded. They need 6-9 GB of weights on a 15 GB machine that also runs MongoDB, the API, the worker, OCR and Whisper. The 4B model already localizes well. Revisit on a bigger host by setting `LOCAL_VISION_MODEL`; nothing else changes. |

### Measured: same frames, same prompts, same parser

Synthetic 1280x720 frames from `tests/frames.py`. The policy prohibits
"Northwind Cola" and weapons. Hardware as above, with the model warm.

| Frame | qwen3.5:4b | llava 7B |
| :-- | :-- | :-- |
| Rival can, policy | Correct rule id, box **IoU 0.93**, 19.6 s | Correct rule id, **no box**, 56.7 s |
| Plain scene, policy | **No findings**, 8.2 s | **False "gun"**, 41.3 s |
| Rival can, baseline prompt | competitor_branding (box on the printed name, IoU 0.18 vs the whole can), 17.9 s | competitor_branding, no box, 33.2 s |
| "FREE BEER 4 KIDS" sign | prohibited_activity, box on the sign, 14.6 s | prohibited_activity, no box, 32.3 s |
| Real photo (`test_frame.jpg`, 1080x1350) | Team crest box matches the drawn crest (about 5% wide on the left), 35 s cold | not run |

GPU offload measured by `ollama ps`: qwen3.5:4b 62% on the GPU, llava 34%.
This is four frames per model and **not an accuracy benchmark**. The Phase 9
evaluation (`evaluation.py`) measures the chosen model on the labelled
dataset.

## Decision

1. **`OllamaProvider`** in `analysis_provider.py` implements the existing
   `analyze(image_bytes, context) -> Outcome` contract. It uses the same
   prompts, the same `detections.parse_frame_analysis`, the same policy
   compilation and the same failure codes. The pipeline, database, API and
   UI are unchanged apart from labels.
2. **The provider quirk stays in the adapter.** The model returns
   `[x1, y1, x2, y2]` even when asked for `[ymin, xmin, ymax, xmax]`
   (measured: the "sportskeeda" mark came back as x-first). Passing that
   through would draw wrong regions. The adapter therefore rewrites only the
   box wording of the shared prompt to the model's native `bbox_2d` form,
   and converts each box back before parsing. A changed prompt **raises**
   rather than silently asking for the wrong order. Decoding is constrained
   by a JSON schema with the policy's rule ids as an enum, and the parser
   still validates everything.
3. **Provenance.** `model_id` is `name@digest12`, read from the runtime, so a
   re-pulled tag with different weights cannot masquerade as the same model.
   The local frame edge (`LOCAL_VISION_MAX_EDGE`, default 896) is part of the
   reuse fingerprint.
4. **Cost honesty.** Token counts are real and stored. Cost basis is
   `local` with $0 per call, **never** priced at operator-set Bedrock rates.
5. **Default and opt-in.** `ANALYSIS_PROVIDER` defaults to `ollama`.
   `bedrock` (billed) must be named explicitly. `fixture` stays test-only and
   is refused in production.
6. **No silent egress.** `OLLAMA_URL` must be loopback, a private address or
   a single-label service name. A public host needs
   `OLLAMA_ALLOW_REMOTE=true`. Request and response bodies are never logged.
7. **Weights are not in the image or the repository.** The runtime is a
   separate service (the host's Ollama, or the `ollama` Compose service with
   a persistent volume). The operator runs `ollama pull qwen3.5:4b`, and
   Ollama verifies blobs by sha256.
8. **Failure handling.** One retry for transient runtime errors (unreachable,
   5xx, timeout). `MODEL_NOT_FOUND` is permanent. A truncated answer
   (`done_reason=length`) is `TRUNCATED`, never a clean frame. An undecodable
   frame never reaches the model.
9. **Tests.** Deterministic adapter tests run in CI. The
   `requires_local_model` tests run the real model, are **deselected** in CI
   and **fail** locally with `NOVAFLOW_REQUIRE_LOCAL_MODEL=1` if the runtime
   is missing.

## Consequences

- Real findings, boxes and token counts for $0, at 8-35 s per frame on this
  laptop. A one-minute video at 1 fps takes about 10-20 minutes. Adaptive
  sampling and `MAX_FRAMES_PER_VIDEO` bound it, and the UI reports named
  stages, not an ETA.
- A 4B model is weaker than Nova Pro is expected to be. Local results are
  **not** evidence of Nova's accuracy, and the reverse holds too.
- Amazon Nova is unchanged and still not live-verified.
