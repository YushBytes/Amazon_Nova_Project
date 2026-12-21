"""Automatic region tracking for corrections (ADR 0025).

Median Flow (Kalal, Mikolajczyk and Matas, 2010) on OpenCV's pyramidal
Lucas-Kanade optical flow: a grid of points inside the box is tracked to the
next frame AND back again. Points whose forward-backward error is small are
trusted, and the box moves by their median displacement and scales by the
median change in their pairwise distances. The share of trusted points is
the step's confidence, which is what makes failure visible instead of
silent: below `MIN_CONFIDENCE` the track is LOST, and a sudden change in the
frame's histogram is a SCENE CUT. Tracking stops at either, in both
directions from the anchor (the finding's frame), so a box is never
extrapolated into frames the tracker did not actually follow.

No model download, no new dependency (OpenCV and numpy are already pinned
for ADR 0020). Pure functions over a video path; no I/O beyond reading it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import cv2
import numpy as np

logger = logging.getLogger(__name__)

ENGINE_ID = "median-flow-lk/opencv-" + cv2.__version__
WORK_EDGE = 640            # frames are tracked at this longest edge
GRID = 10                  # 10 x 10 points per box
MIN_CONFIDENCE = 0.3       # share of points passing the forward-backward check
FB_MAX_PX = 1.5            # forward-backward error bound for a trusted point
SCENE_CUT_CORRELATION = 0.5
SAMPLE_INTERVAL = 0.1      # seconds between stored track points
MAX_KEYFRAMES = 60         # points handed to FFmpeg as a piecewise path


class TrackingError(RuntimeError):
    """The video could not be read for tracking (safe to show)."""


@dataclass
class TrackPoint:
    t: float
    box: list[float]          # normalized [ymin, xmin, ymax, xmax], 0-1000
    confidence: float


@dataclass
class Track:
    anchor_t: float
    points: list[TrackPoint] = field(default_factory=list)
    start_t: float = 0.0      # first time the box is known
    end_t: float = 0.0        # last time the box is known
    stopped_before: str | None = None   # "lost" | "scene_cut" | None (reached window start)
    stopped_after: str | None = None

    def covers(self, start: float, end: float, slack: float = 0.15) -> bool:
        return self.start_t <= start + slack and self.end_t >= end - slack

    def as_dict(self) -> dict:
        confidences = [p.confidence for p in self.points if p.t != self.anchor_t]
        return {
            "engine": ENGINE_ID,
            "anchor_t": round(self.anchor_t, 3),
            "start_t": round(self.start_t, 3),
            "end_t": round(self.end_t, 3),
            "stopped_before": self.stopped_before,
            "stopped_after": self.stopped_after,
            "min_confidence": round(min(confidences), 3) if confidences else None,
            "mean_confidence": round(float(np.mean(confidences)), 3) if confidences else None,
            "points": [{"t": round(p.t, 3), "box": [round(v, 1) for v in p.box],
                        "confidence": round(p.confidence, 3)} for p in self.points],
        }


# ---------------------------------------------------------------------------
# One Median Flow step
# ---------------------------------------------------------------------------

def _grid(box: np.ndarray) -> np.ndarray:
    x, y, w, h = box
    xs = np.linspace(x + w * 0.1, x + w * 0.9, GRID)
    ys = np.linspace(y + h * 0.1, y + h * 0.9, GRID)
    return np.array([[px, py] for py in ys for px in xs], np.float32).reshape(-1, 1, 2)


_LK = dict(winSize=(15, 15), maxLevel=3,
           criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))


def step(prev: np.ndarray, nxt: np.ndarray, box: np.ndarray) -> tuple[np.ndarray, float]:
    """Move `box` ([x, y, w, h] in work pixels) from `prev` to `nxt`.

    Returns the new box and the confidence (share of trusted points)."""
    p0 = _grid(box)
    p1, st1, _ = cv2.calcOpticalFlowPyrLK(prev, nxt, p0, None, **_LK)
    if p1 is None:
        return box, 0.0
    back, st2, _ = cv2.calcOpticalFlowPyrLK(nxt, prev, p1, None, **_LK)
    fb = np.linalg.norm((p0 - back).reshape(-1, 2), axis=1)
    ok = (st1.ravel() == 1) & (st2.ravel() == 1) & (fb <= FB_MAX_PX)
    confidence = float(ok.mean())
    if ok.sum() < 4:
        return box, confidence
    a, b = p0.reshape(-1, 2)[ok], p1.reshape(-1, 2)[ok]
    dx, dy = np.median(b - a, axis=0)
    # Scale: median ratio of pairwise distances (sampled pairs, bounded).
    idx = np.arange(len(a))
    i, j = idx[:, None], idx[None, :]
    mask = i < j
    da = np.linalg.norm(a[:, None] - a[None, :], axis=2)[mask]
    db = np.linalg.norm(b[:, None] - b[None, :], axis=2)[mask]
    valid = da > 1e-3
    scale = float(np.clip(np.median(db[valid] / da[valid]), 0.8, 1.25)) if valid.any() else 1.0
    x, y, w, h = box
    cx, cy = x + w / 2 + dx, y + h / 2 + dy
    w, h = w * scale, h * scale
    return np.array([cx - w / 2, cy - h / 2, w, h], np.float32), confidence


def _hist(gray: np.ndarray) -> np.ndarray:
    hist = cv2.calcHist([gray], [0], None, [64], [0, 256])
    return cv2.normalize(hist, hist).flatten()


def _scene_cut(a: np.ndarray, b: np.ndarray) -> bool:
    return cv2.compareHist(a, b, cv2.HISTCMP_CORREL) < SCENE_CUT_CORRELATION


# ---------------------------------------------------------------------------
# Whole-window tracking
# ---------------------------------------------------------------------------

def _frames(path: str, start: float, end: float):
    """(t, gray work frame) for every decoded frame in [start, end]."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise TrackingError("The video could not be opened for tracking.")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start - 0.5) * 1000)
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            # POS_MSEC after a read is the NEXT frame's time (measured: one
            # frame late); the index of the frame just read is exact.
            t = (cap.get(cv2.CAP_PROP_POS_FRAMES) - 1) / fps
            if t < start - 1e-3:
                continue
            if t > end + 1e-3:
                break
            height, width = frame.shape[:2]
            scale = min(1.0, WORK_EDGE / max(height, width))
            if scale < 1:
                frame = cv2.resize(frame, (round(width * scale), round(height * scale)),
                                   interpolation=cv2.INTER_AREA)
            yield t, cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    finally:
        cap.release()


def _to_px(box_norm, width, height) -> np.ndarray:
    ymin, xmin, ymax, xmax = box_norm
    return np.array([xmin * width / 1000, ymin * height / 1000,
                     (xmax - xmin) * width / 1000, (ymax - ymin) * height / 1000], np.float32)


def _to_norm(box, width, height) -> list[float]:
    x, y, w, h = (float(v) for v in box)
    clip = lambda v: max(0.0, min(1000.0, v))  # noqa: E731
    return [clip(y * 1000 / height), clip(x * 1000 / width),
            clip((y + h) * 1000 / height), clip((x + w) * 1000 / width)]


def _run(frames: list[tuple[float, np.ndarray]], box: np.ndarray) -> tuple[list[tuple[float, np.ndarray, float]], str | None]:
    """Track through `frames` (the first is the anchor). Stops at loss or a cut."""
    out = []
    prev_t, prev = frames[0]
    prev_hist = _hist(prev)
    height, width = prev.shape
    for t, gray in frames[1:]:
        hist = _hist(gray)
        if _scene_cut(prev_hist, hist):
            return out, "scene_cut"
        box, confidence = step(prev, gray, box)
        x, y, w, h = box
        inside = (x + w > 0 and y + h > 0 and x < width and y < height and w >= 4 and h >= 4)
        if confidence < MIN_CONFIDENCE or not inside:
            return out, "lost"
        out.append((t, box.copy(), confidence))
        prev, prev_hist = gray, hist
    return out, None


def track(path: str, box_norm: list[float], anchor_t: float, start: float, end: float) -> Track:
    """Follow the region from `anchor_t` forward to `end` and back to `start`."""
    if not start <= anchor_t <= end:
        anchor_t = min(max(anchor_t, start), end)
    frames = list(_frames(path, start, end))
    if not frames:
        raise TrackingError("No frames could be read in the correction window.")
    anchor_i = min(range(len(frames)), key=lambda i: abs(frames[i][0] - anchor_t))
    height, width = frames[anchor_i][1].shape
    box = _to_px(box_norm, width, height)
    result = Track(anchor_t=frames[anchor_i][0])
    forward, result.stopped_after = _run(frames[anchor_i:], box.copy())
    backward, result.stopped_before = _run(frames[anchor_i::-1], box.copy())
    samples = sorted([*backward, (frames[anchor_i][0], box, 1.0), *forward], key=lambda s: s[0])
    result.start_t, result.end_t = samples[0][0], samples[-1][0]
    # Keep one point per SAMPLE_INTERVAL plus the ends.
    kept, last = [], None
    for i, (t, b, c) in enumerate(samples):
        if last is None or t - last >= SAMPLE_INTERVAL - 1e-6 or i == len(samples) - 1:
            kept.append(TrackPoint(t=t, box=_to_norm(b, width, height), confidence=c))
            last = t
    result.points = kept
    logger.info("Tracked %.2f-%.2fs around %.2fs (%d points; before=%s after=%s)",
                result.start_t, result.end_t, result.anchor_t, len(kept),
                result.stopped_before, result.stopped_after)
    return result


# ---------------------------------------------------------------------------
# FFmpeg: a piecewise-linear path for the region's position
# ---------------------------------------------------------------------------

def keyframes(points: list[dict], limit: int = MAX_KEYFRAMES) -> list[dict]:
    if len(points) <= limit:
        return points
    idx = np.linspace(0, len(points) - 1, limit).round().astype(int)
    return [points[i] for i in sorted(set(idx.tolist()))]


def path_expressions(points: list[dict], width: int, height: int) -> tuple[str, str, int, int]:
    """x(t), y(t) FFmpeg expressions and a fixed region size in pixels.

    The size is the LARGEST box along the track, centred on the tracked
    centre: a correction that grows to cover the object rather than one
    that could leave part of it uncovered."""
    pts = keyframes(points)
    boxes = [(p["t"], p["box"]) for p in pts]
    w = max(int(round((b[3] - b[1]) * width / 1000)) for _, b in boxes)
    h = max(int(round((b[2] - b[0]) * height / 1000)) for _, b in boxes)
    w, h = min(w + w % 2, width), min(h + h % 2, height)

    def coords(axis_min, axis_max, size, frame):
        return [(t, (b[axis_min] + b[axis_max]) / 2 * frame / 1000 - size / 2) for t, b in boxes]

    def expr(values, upper):
        def clamp(v):
            return max(0.0, min(float(upper), v))
        if len(values) == 1:
            return f"{clamp(values[0][1]):.1f}"
        out = f"{clamp(values[-1][1]):.1f}"
        for (t0, v0), (t1, v1) in reversed(list(zip(values, values[1:]))):
            v0, v1 = clamp(v0), clamp(v1)
            seg = f"{v0:.1f}+({v1 - v0:.1f})*(t-{t0:.3f})/{max(t1 - t0, 1e-3):.3f}"
            out = f"if(lt(t,{t1:.3f}),{seg},{out})"
        return out

    return (expr(coords(1, 3, w, width), width - w), expr(coords(0, 2, h, height), height - h), w, h)


__all__ = ("ENGINE_ID", "MIN_CONFIDENCE", "Track", "TrackPoint", "TrackingError", "keyframes",
           "path_expressions", "step", "track")
