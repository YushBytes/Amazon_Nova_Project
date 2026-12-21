# ADR 0025: Automatic region tracking for corrections

- Status: **Accepted** (agent, owner directive 2026-12-21).
- Spend: **$0.** It runs on the host and adds no new dependency.

## Context

A Phase 8 correction covers a fixed region for a time window. A moving logo
leaves that region, so the correction misses it or covers the wrong place.
Owners need the region to follow the object, and to see where following
failed.

## Options considered

| Option | Verdict |
| :-- | :-- |
| OpenCV CSRT / KCF | Not in the installed `opencv-python-headless` 5.1 wheel; they are in `opencv-contrib`, a second, larger OpenCV build. |
| OpenCV MIL | Available. It drifts and gives no failure signal, so a lost object is silently followed into the background. |
| OpenCV Nano / ViT / DaSiamRPN | Available, but each needs separate ONNX model downloads to pin and verify. |
| Amazon Rekognition Video | Paid ($0.10 per minute, ADR 0019 research) and cloud-only. |
| **Median Flow on pyramidal Lucas-Kanade** (Kalal et al. 2010) | **Chosen.** Built from OpenCV and numpy, which are already pinned. Its forward-backward check yields a per-step confidence and an explicit failure. |

## Decision

1. **`tracking.py`.**
   - A 10x10 point grid inside the box is tracked forward and backward with
     `calcOpticalFlowPyrLK` at a 640 px working size.
   - Points with a forward-backward error at or below 1.5 px are trusted.
     The box moves by their median displacement and scales by the median
     change in their pairwise distances, clamped to 0.8-1.25 per step.
   - Confidence is the share of trusted points. Below 0.3 the track is
     **lost**. A grey-histogram correlation below 0.5 between frames is a
     **scene cut**.
   - Tracking runs forward and backward from the finding's frame and
     **stops** at loss or a cut. It never extrapolates.
2. **Approval binds to the track.**
   - An edit with `motion: "tracked"` computes the track on the real source
     video and stores it in that edit revision: points every 0.1 s, the span,
     stop reasons, and minimum and mean confidence.
   - Approval names the revision, so the owner approves exactly that path.
3. **Never silently inaccurate.**
   - If the tracked span does not cover the window, `track_covers_window` is
     false.
   - `/execute` refuses with 409, and `reconstruction.reconstruct` refuses
     again on its own.
   - The UI shows where and why tracking stopped, offers "Use the tracked
     span", and keeps a fixed position available.
4. **Rendering.**
   - The path becomes piecewise-linear FFmpeg expressions x(t) and y(t), at
     most 60 keyframes, clamped inside the frame.
   - The region's size is the **largest** tracked box, so the correction
     covers the object rather than risk leaving part of it.
   - `overlay` and `crop` evaluate per frame. `drawbox` does not: it
     evaluates its position once (measured), so a moving mask is a filled
     crop overlaid per frame.
   - Audit methods gain `+tracked`. The source is never written, as before.

## Measured (`tests/test_tracking.py`, synthetic 1280x720 clips, 25 fps)

| Case | Result |
| :-- | :-- |
| Textured object moving at 120 and 40 px/s, 0-3.9 s | mean IoU 0.996 against ground truth, minimum 0.992; full window covered; about 0.7 s of CPU |
| Scene cut at 2.6 s | stopped at 2.56 s, reason `scene_cut`; window not covered; build refused |
| Object leaving the frame at 450 px/s | reason `lost` before 3 s |
| Tracked mask built by FFmpeg | black at the object's true centre at 0.8 s and 2.2 s; its earlier position unmasked later; untouched outside the window |
| Tracked blur | luma variance at the tracked position drops about 9x at both times |

Two defects were found and fixed while building this:

- OpenCV's `POS_MSEC` after a read reports the *next* frame's time, so every
  point was one frame late. Time now comes from the frame index.
- `drawbox` does not move a region per frame. The mask is now a crop and fill
  overlaid per frame.

## Consequences

- These clips are synthetic and well textured. Low-texture, blurred,
  occluded or deforming objects will lose the track sooner. The design makes
  that visible; it does not prevent it.
- The size is fixed at the largest box, so a shrinking object is
  over-covered. Rotation is not modelled.
