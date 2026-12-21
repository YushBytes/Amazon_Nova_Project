"""Synthetic still frames drawn with OpenCV (no font files, no assets).

Used by the real local-model tests (ADR 0021) and the evaluation dataset.
Each frame records where its subject is, in the shared normalized
[ymin, xmin, ymax, xmax] 0-1000 form, so a model's box can be scored.
"""

from __future__ import annotations

import cv2
import numpy as np

WIDTH, HEIGHT = 1280, 720


def _canvas(color=(235, 235, 235)):
    image = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    image[:] = color
    return image


def _norm(x1, y1, x2, y2) -> list[int]:
    return [round(y1 * 1000 / HEIGHT), round(x1 * 1000 / WIDTH),
            round(y2 * 1000 / HEIGHT), round(x2 * 1000 / WIDTH)]


def _jpeg(image) -> bytes:
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 92])
    assert ok
    return encoded.tobytes()


def branded_can(text: str = "NORTHWIND", sub: str = "COLA", *, x: int = 820, y: int = 140,
                color=(40, 40, 200)) -> tuple[bytes, list[int]]:
    """A soda can (BGR colour) with a printed brand name, on a table."""
    image = _canvas()
    cv2.rectangle(image, (0, 520), (WIDTH, HEIGHT), (120, 150, 180), -1)  # table
    w, h = 260, 440
    cv2.rectangle(image, (x, y), (x + w, y + h), color, -1)
    cv2.ellipse(image, (x + w // 2, y), (w // 2, 22), 0, 0, 360, (200, 200, 200), -1)
    cv2.putText(image, text, (x + 12, y + 200), cv2.FONT_HERSHEY_DUPLEX, 1.25, (255, 255, 255), 3)
    cv2.putText(image, sub, (x + 70, y + 270), cv2.FONT_HERSHEY_DUPLEX, 1.4, (255, 255, 255), 3)
    return _jpeg(image), _norm(x, y - 22, x + w, y + h)


def plain_scene() -> bytes:
    """A table and a blank wall: nothing a brand-safety reviewer should flag."""
    image = _canvas()
    cv2.rectangle(image, (0, 520), (WIDTH, HEIGHT), (120, 150, 180), -1)
    cv2.circle(image, (300, 450), 70, (60, 140, 60), -1)  # a plain green ball
    return _jpeg(image)


def sign(text: str, *, x: int = 140, y: int = 220) -> tuple[bytes, list[int]]:
    """A white sign with black text on a wall."""
    image = _canvas((200, 210, 220))
    w, h = 1000, 220
    cv2.rectangle(image, (x, y), (x + w, y + h), (255, 255, 255), -1)
    cv2.rectangle(image, (x, y), (x + w, y + h), (0, 0, 0), 4)
    cv2.putText(image, text, (x + 40, y + 135), cv2.FONT_HERSHEY_DUPLEX, 2.0, (0, 0, 0), 4)
    return _jpeg(image), _norm(x, y, x + w, y + h)


def iou(a: list[float], b: list[float]) -> float:
    """Intersection over union of two [ymin, xmin, ymax, xmax] boxes."""
    ymin, xmin = max(a[0], b[0]), max(a[1], b[1])
    ymax, xmax = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ymax - ymin) * max(0.0, xmax - xmin)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def moving_clip(path, *, seconds: float = 4.0, fps: int = 25, cut_at: float | None = None,
                speed: tuple[float, float] = (120.0, 40.0)) -> callable:
    """Write an MP4 where a textured 'NORTHWIND' can moves on a known path.

    Returns truth(t) -> normalized [ymin, xmin, ymax, xmax] (None after a cut,
    where the scene changes and the object is gone)."""
    rng = np.random.default_rng(7)
    background = rng.integers(60, 200, (HEIGHT, WIDTH, 3), dtype=np.uint8)
    background = cv2.GaussianBlur(background, (0, 0), 3)
    other = cv2.applyColorMap(background[:, :, 0], cv2.COLORMAP_OCEAN)
    w, h = 220, 320
    can = np.zeros((h, w, 3), np.uint8)
    can[:] = (40, 40, 200)
    can = cv2.add(can, rng.integers(0, 50, (h, w, 3), dtype=np.uint8))
    cv2.putText(can, "NORTHWIND", (8, 150), cv2.FONT_HERSHEY_DUPLEX, 1.05, (255, 255, 255), 3)
    cv2.putText(can, "COLA", (55, 215), cv2.FONT_HERSHEY_DUPLEX, 1.3, (255, 255, 255), 3)
    for k in range(6):
        cv2.circle(can, (30 + k * 32, 60 + (k % 2) * 20), 9, (255, 220, 0), -1)

    def origin(t):
        return 200 + speed[0] * t, 150 + speed[1] * t

    def truth(t):
        if cut_at is not None and t >= cut_at:
            return None
        x, y = (int(round(v)) for v in origin(t))
        x1, y1, x2, y2 = max(x, 0), max(y, 0), min(x + w, WIDTH), min(y + h, HEIGHT)
        if x2 - x1 < 8 or y2 - y1 < 8:
            return None  # out of the frame
        return _norm(x1, y1, x2, y2)

    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (WIDTH, HEIGHT))
    assert writer.isOpened(), "OpenCV cannot write MP4 here"
    for n in range(int(seconds * fps)):
        t = n / fps
        if cut_at is not None and t >= cut_at:
            writer.write(other)
            continue
        frame = background.copy()
        x, y = (int(round(v)) for v in origin(t))
        x1, y1, x2, y2 = max(x, 0), max(y, 0), min(x + w, WIDTH), min(y + h, HEIGHT)
        if x2 > x1 and y2 > y1:
            frame[y1:y2, x1:x2] = can[y1 - y:y2 - y, x1 - x:x2 - x]
        writer.write(frame)
    writer.release()
    return truth
