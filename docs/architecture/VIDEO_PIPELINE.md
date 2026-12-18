# Video pipeline (upgrade Phase 3)

The authoritative description of the project-scoped video pipeline. Where it
disagrees with `docs/PIPELINE_ARCHITECTURE.md` (Phases 4-6), this document wins:
that file still describes the DynamoDB frame store and the `/jobs`, `/violations`
routes, which are retired. Uploads: `VIDEO_UPLOADS.md`. Storage decision: ADR 0009.

## 1. Model

```
project (projects) 1──* video (videos: identity, owner, upload, job, lease, published pointer)
                                  1──* attempt ──* frame row (analysis_frames)
```

- A video belongs to one project (`project_id`), or none for a pre-Phase-3
  upload; the owner may move an unassigned video into one of their active
  projects once (`POST /videos/{id}/project`, a single conditional write).
- Videos are private to the uploader. An assigned legacy agent can read a
  project but sees none of the owner's videos and can mutate nothing.
- The video document stays the durable job record (queue, claim, lease, fence).

## 2. Lifecycles

```
upload:  pending ─► finalizing ─► complete        (cancelled / expired / failed)
job:     uploaded ─► queued ─► extracting ─► analyzing ─► completed
                       │           │             │
                       └───────────┴─────────────┴─► failed | cancelled
         failed/cancelled/completed ─► queued      (explicit retry, bounded by MAX_ATTEMPTS)
         extracting/analyzing ─► queued            (recovery after a lapsed lease)
```

`extracting` covers fetch, ffprobe validation and extraction. Progress shown to
a user is measured only: frames finished out of frames extracted, both read
from the job record; before extraction finishes there is no fraction.

## 3. Execution (`pipeline.run_job_async`)

1. Claim `queued -> extracting` under a lease (`claim_id` is the fencing token).
2. A **lease monitor** task renews the lease every lease/3 seconds for the whole
   job and, every 2 seconds, checks in one read whether the claim is still ours,
   whether cancellation was requested and whether the project is still active.
   Any of those sets a stop event.
3. Fetch the finalized source (pinned read), record its SHA-256; ffprobe with a
   time limit; refuse over-long, over-large or unreadable input permanently.
4. Extract with the real FFmpeg into files (no pipes), scaled to
   `FRAME_MAX_EDGE`, under a deadline and the stop event - FFmpeg is killed when
   either fires.
5. Store frame JPEGs under `frames/{vid}/a{attempt}/` and register each row with
   its **input fingerprint** (§6).
6. `extracting -> analyzing`; analyse frames with bounded concurrency
   (`ANALYSIS_FRAME_CONCURRENCY`, default 2), each frame written once
   (conditional on `pending_audit`).
7. Publish: only if every frame of the attempt is `audited`, the fenced
   `analyzing -> completed` write sets `published_attempt` and a frozen
   `published` summary (provider, model, prompt, counts, usage). Superseded
   attempts are then deleted. The job slot is released.

Retryable failures (throttling, timeouts after the per-frame budget, storage
blips) requeue with exponential backoff, keeping the job slot. Permanent ones
fail. Partial analysis is a failure, never `completed`.

## 4. Cancellation and archive

- **Queued:** cancelled at once (conditional write), slot released.
- **Running:** `cancel_requested` is set; the worker stops at the next stage or
  frame boundary and moves the job to `cancelled`. FFmpeg is killed; a model
  request already in flight **completes and is billed**, and its result is never
  published. Cancelling a Python thread is not treated as stopping it.
- **Archiving a project:** new uploads, finalization, analysis and retries
  answer 409 `project_archived`. A queued job is cancelled when a worker claims
  it; a running job stops at its next boundary (at most the in-flight frames,
  `ANALYSIS_FRAME_CONCURRENCY`, are billed after the archive). Results stay
  readable; restoring the project re-enables everything.
- A cancelled or failed re-run never replaces the published result; the UI says
  which attempt is shown.

## 5. Worker (`backend/worker.py`)

One `asyncio.run` loop, one MongoDB client, one job at a time per process
(scale by running more processes). FFmpeg, S3 and Bedrock run in threads with
their own timeouts. Each loop iteration writes a heartbeat to
`worker_heartbeats`; `/health/worker` reports `live_workers` from those. The
recovery interval also runs the upload sweep and the Phase 9 remediation sweeps.
On SIGTERM the current job gets `WORKER_SHUTDOWN_GRACE_SECONDS`, then its task is
cancelled (stop event set, FFmpeg killed) and the lease lapses for recovery.
Verified with real processes: `tests/test_worker_processes.py` (SIGKILL mid-job,
recovery by a second process; two concurrent workers never run a job twice).

## 6. Recovery reuse and its identity

Execution is at-least-once. To limit duplicate spend after an interruption, a
frame is reused - not re-billed - only when an **unpublished, newer** attempt
holds a validated `audited` row with the same fingerprint, a SHA-256 over:
finalized source ETag/VersionId and SHA-256, the frame's own bytes, number and
timestamp, sampling and preprocessing settings, extractor version, provider,
model or inference profile, prompt and policy versions, inference
configuration, and finding-schema version. Reused rows carry
`reused_from_attempt` and `provider_calls = 0`; failed, truncated, filtered or
malformed results are `audit_failed` and never reused. An explicit retry of a
**completed** analysis re-analyses every frame (reuse is not a cache).

## 7. Amazon Nova contract (`backend/analysis_provider.py`)

- Bedrock **Converse**, `modelId` = `BEDROCK_MODEL_ID` (default
  `amazon.nova-pro-v1:0`; geo profiles `us.`/`eu.`/`apac.`). One image (JPEG
  bytes) + the versioned prompt (`prompts.PROMPT_VERSION = baseline-v1`), system
  prompt, `inferenceConfig {maxTokens: 1000, temperature: 0}` - AWS recommends
  greedy decoding for structured output. Request shape verified against the
  installed botocore model with `Stubber`.
- SDK retries are off for this client; `BEDROCK_MAX_ATTEMPTS` (3) is the whole
  per-frame request budget. Throttling/5xx/timeouts are retried with backoff;
  validation/access errors fail at once.
- `stopReason` `max_tokens`, `content_filtered`, `guardrail_intervened`,
  `malformed_model_output` -> the frame fails (never parsed into fewer findings).
- `usage.inputTokens/outputTokens` are summed per frame, including rejected
  responses (they were billed). A timed-out request has unknown usage and makes
  cost "unknown".
- Content in the frame is untrusted: the prompt says so, the model has no tools,
  and output is validated (`detections.parse_frame_analysis`, strict: no
  `violations` list -> malformed).
- `ANALYSIS_PROVIDER=fixture` replays scripted Nova-shaped JSON through the same
  parser for development and tests; refused in production; labelled "Test
  provider - not Amazon Nova" in the API and every UI surface showing results.

**Not verified against the real service:** model behaviour, regional access,
quotas, pricing. See `docs/operations/CLOUD_VALIDATION_PLAN.md`.

## 8. Findings contract (`findings-v1`)

`GET /videos/{id}/findings` returns the published attempt only, paged by frame
(cursor = last frame number; following it returns every finding), filterable by
`category` and `severity`. Each finding: `finding_id` (`attempt:frame:index`),
`frame_number`, `detection_index`, `timestamp` (sampling time), `category` (the
model's words), `category_key` (one of the four baseline categories or `other`),
`description`, `severity` (high/medium/low or absent - never defaulted),
`model_confidence` (the model's own, uncalibrated figure; never shown as a
percentage), `bounding_box` `[ymin, xmin, ymax, xmax]` in 0-1000 or absent (never
invented), the frame's pixel size and a media-token frame URL. At most 25
findings per frame; the excess is discarded and counted.

## 9. Limits and cost controls (defaults)

| Setting | Default | Why |
| :-- | :-- | :-- |
| `MAX_UPLOAD_BYTES` | 100 MiB | bounds storage and transfer |
| `MAX_VIDEO_DURATION_SECONDS` | 60 | with 1 fps, bounds model calls per video |
| `FRAME_SAMPLE_FPS` | 1 | prior behaviour; misses sub-second violations |
| `MAX_FRAMES_PER_VIDEO` | 120 | hard cap on billed frames |
| `FRAME_MAX_EDGE` | 1280 px | Nova rescales to ~896 px anyway; bounds payload and image tokens |
| `MAX_VIDEO_DIMENSION` | 4096 | resource-exhaustion bound |
| `FFPROBE_TIMEOUT_SECONDS` / `FFMPEG_TIMEOUT_SECONDS` | 30 / 300 | no unbounded subprocess |
| `MAX_ACTIVE_JOBS_PER_ACCOUNT` | 3 | atomic job slots (unique index), across API processes |
| `ANALYSIS_FRAME_CONCURRENCY` | 2 (max 4) | parallel requests per job |
| `BEDROCK_MAX_ATTEMPTS` / `BEDROCK_MAX_OUTPUT_TOKENS` | 3 / 1000 | exact per-frame request and output bounds |
| `MAX_ATTEMPTS` (job) | 3 | bounded retries per video |

Worst case per video at defaults: 120 frames × 3 requests = 360 model requests
(practically 60 × 1 for a clean 60-second clip). Cost is shown only when an
operator sets `BEDROCK_PRICE_INPUT_PER_1K` / `_OUTPUT_PER_1K`; the code contains
no price.
