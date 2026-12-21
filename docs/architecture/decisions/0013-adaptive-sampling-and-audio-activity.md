# ADR 0013 — Adaptive sampling and audio activity, with stated coverage

- Status: **Accepted** (agent, under the owner's delegated authority of
  2026-12-19), upgrade Phase 7.

> **Extended by ADR 0020 (2026-12-21):** local OCR and English speech
> transcription now run, and audio rules with phrases are checked. The "no
> OCR / no speech recognition" statements below are the record of this
> phase, not the current system.

## Context

A fixed 1 fps grid misses anything shorter than about a second. PROMPTS.md
asks for measured adaptive sampling, scene changes and deduplication, OCR and
audio "where verified provider/tool support exists", reproducible extraction
profiles, and a truthful coverage summary - never a claim of exhaustive
detection.

## What exists locally, verified on this host

- FFmpeg 9.0.1 `select`/`scdet` (scene score) and `showinfo` (PTS) - **used**.
- FFmpeg `silencedetect` - **used** for sound/silence activity.
- **No OCR binary** (Tesseract not installed) and **no local speech
  recognition**. Amazon Transcribe / Textract are paid services; authorized
  spend is $0. Not built; stated in the product.

## Decision

1. **Profiles.** `FRAME_SAMPLING_PROFILE=fixed` (default, unchanged cost) or
   `adaptive`: the fixed grid PLUS frames whose FFmpeg scene score exceeds
   `SCENE_CHANGE_THRESHOLD` (default 0.3), at most `MAX_SCENE_FRAMES`
   (default 40) and never past `MAX_FRAMES_PER_VIDEO`. A scene frame within
   0.25 s of a kept sample is dropped (time-based dedup). Scene-frame
   timestamps come from each frame's PTS, so they are correct for VFR video.
   A clip with no scene change adds nothing (FFmpeg's "no packets" exit is an
   empty answer, not a failure); an untrustworthy scene pass falls back to the
   fixed samples and is logged.
2. **Provenance.** Each frame row records `sample_reason` (`fixed`|`scene`);
   the profile, threshold and reason are part of the reuse fingerprint; the
   published result carries `sampling` (profile, counts, longest unsampled
   gap, every sampled timestamp with its reason).
3. **Audio activity.** For files with an audio track, `silencedetect`
   (-50 dB, >= 0.5 s) gives silent segments and audible/silent seconds,
   published as `audio`. It is presence of sound only - not speech, not
   content - and a failure leaves it unknown, never fails the analysis.
4. **Coverage statement.** The workspace states the frames analysed by
   reason, the longest stretch with no analysed frame, sound vs silence, that
   speech is not transcribed, and that on-screen text is read only by the
   vision model within analysed frames (no dedicated OCR).

## Measured trade-off (tests/test_adaptive_sampling.py, annotated clip)

Ground truth: a 4 s clip with one full-frame event from 1.3 s to 1.7 s.

| Profile | Frames analysed | Event sampled? |
| :-- | --: | :-- |
| fixed (1 fps) | 4 (0, 1, 2, 3 s) | **No** |
| adaptive | 6 (+1.32 s, +1.72 s scene changes) | **Yes** (1.32 s) |

Cost: +2 model calls (+50%) on this clip; on a 10 s clip with no scene changes,
+0. Scene detection reacts to visual change, not to meaning: a brief event that
does not change the picture much (a small logo) can still fall between
samples. That limit is stated, not hidden.
