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
