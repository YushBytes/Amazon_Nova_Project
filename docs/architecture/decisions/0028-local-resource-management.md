# ADR 0028: Local resource management

- Status: **Accepted** (agent, 2026-12-21).

## Context

On the 15.3 GB development host, the image-model download was stopped twice
by the system's low-memory protection. At those moments:

- free RAM was 1.6-2.3 GB;
- Windows memory compression held 2.9 GB, and the Docker VM about 1.4 GB
  even after `docker compose stop`;
- Ollama kept a 3.2-3.4 GB model resident between requests, with an
  8,192-token window reserved;
- desktop applications held the rest.

## Decision

1. **Context window.** `analysis_provider.context_window` uses 4,096 tokens
   when the frame prompt clearly fits (instructions at 3 characters per
   token, plus 1,400 for the image and the output budget), otherwise 8,192.
   Ollama drops the *start* of an over-long prompt, which would be the
   policy. So `local_llm.chat` reports a full window as `length`, and the
   adapter reports `TRUNCATED`, never a clean frame.
2. **Model residency.** `LOCAL_MODEL_KEEP_ALIVE` (default `5m`, validated)
   is sent with every request, so an idle model unloads.
   `local_llm.unload(model)` frees one on demand.
3. **Exact duplicate frames.** Byte-identical frames in one job (frozen end
   cards, static shots) are analysed once. Decoding is greedy, so the
   result is identical rather than approximate. Each copy records
   `duplicate_of_frame`, and progress counts it as reused. This does not
   apply to the scripted test provider, whose output depends on the frame
   number.
4. **Bounded work.** Existing bounds stay in place:
   - `ANALYSIS_FRAME_CONCURRENCY` (default 2, maximum 4);
   - one image generation at a time, with the model released after each
     (ADR 0026);
   - playback transcodes at 2 FFmpeg threads (ADR 0027);
   - OCR and Whisper serialized behind their locks (ADR 0020).
5. **Recovery states.** A job's failure summary adds one actionable
   sentence when frames fail for a local-runtime reason: Ollama not
   reachable, model not pulled, timeout, or runtime error. For example:
   "Close other heavy applications, then retry".
6. **Downloads.** `scripts/fetch_image_model.py` resumes 64 MB parts with at
   most 6 streaming transfers and 1 MB reads, keeps finished parts, and
   verifies every file's SHA-256.

## Measurements

Latency and accuracy are compared at `LOCAL_VISION_MAX_EDGE` 896 vs 640
with the 4,096-token window on dataset-v2 when the host has memory for a
clean run. The result is recorded in ADR 0024; any change of default
follows the measurement, never the other way round.
