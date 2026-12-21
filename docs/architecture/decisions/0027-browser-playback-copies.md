# ADR 0027: Browser-compatible playback copies

- Status: **Accepted** (agent, 2026-12-21).
- Spend: **$0.**

## Context

The upload allowlist accepts MP4, MOV, AVI, WebM and MKV, and FFmpeg
analyses all of them. Browsers decode far less. During the local AI journey
an MPEG-4 Part 2 file ("mp4v") analysed correctly, but the workspace said
"This browser cannot play the file".

## Decision

1. **`playback.incompatibility(extension, media)`** decides from the probe
   alone:
   - MP4/M4V qualifies with H.264 or AV1 video and AAC, MP3 or no audio.
   - WebM qualifies with VP8, VP9 or AV1 video and Opus, Vorbis or no audio.
   - Either way, pixels must be 8-bit 4:2:0.
   - Everything else (MOV, MKV, AVI, HEVC, MPEG-4 Part 2, 10-bit or 4:4:4,
     PCM audio) needs a copy.

   These are the combinations MDN's web video codec guide lists as broadly
   supported. The probe now records `audio_codec` and `pix_fmt`.
2. **The copy.**
   - The worker transcodes after probing: H.264 High profile, yuv420p, even
     dimensions, AAC stereo, MP4 with faststart, frame timing passed
     through, 2 FFmpeg threads.
   - The copy must probe as H.264 yuv420p, keep the audio, and match the
     source duration within 0.1 s.
   - It is stored at `sources/{id}/playback.mp4`. The key names the same
     video, so the ownership check is unchanged.
   - The record keeps its key, ETag, VersionId and the source SHA-256 it was
     made from. A retry of the same source reuses it.
3. **Serving.**
   - `/uploads/{file}` serves the copy, pinned to its ETag, as `video/mp4`,
     with Range seeking.
   - The original object is never written to; a test asserts it is
     byte-identical.
   - Compatible uploads are never transcoded.
4. **Time stays the original's.** Frames are sampled from the original, and
   the copy passes timing through, so findings, tracks, transcript segments
   and correction windows refer to the same instants. A test compares the
   picture at three instants: mean difference under 8 grey levels.
5. **Failure is visible and harmless.** A failed copy records `failed` with
   the reason; analysis is unaffected. The UI says a copy is being played
   and why, and that times come from the original. If playback still fails,
   it says what happened.

## Consequences

- Each incompatible upload gains a second object of about the same size,
  and transcoding costs CPU time proportional to duration.
- The copy is lossy (CRF 20). Analysis never uses it.
