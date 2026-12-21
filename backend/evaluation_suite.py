"""Reproducible measurements of the local engines (ADR 0024).

    python evaluation_suite.py --out ../docs/evaluation/local-engines.json

OCR (character error rate, exact lines), English transcription (word error
rate), and tracking (IoU against ground truth). Every input is generated
here: OpenCV text, synthesised speech (espeak-ng, or the Windows SAPI voice)
and the synthetic moving clips of tests/frames.py, so the numbers can be
reproduced from the repository. They describe clean synthetic inputs, NOT
real-world accuracy, and the report says so.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "tests"))

OCR_CASES = [
    ("NORTHWIND COLA", 0, 1.6, (0, 0, 0), (255, 255, 255)),
    ("FREE BEER FOR KIDS", 0, 1.4, (0, 0, 0), (255, 255, 255)),
    ("SUMMER SALE 50% OFF", 2, 1.3, (20, 20, 20), (230, 230, 230)),
    ("Open daily 9am to 5pm", 2, 1.1, (40, 40, 40), (250, 250, 250)),
    ("CONTOSO FIZZ", 0, 2.0, (255, 255, 255), (40, 40, 200)),
    ("Limited offer", 3, 1.4, (0, 0, 0), (255, 255, 255)),
    ("CALL 555 0199 NOW", 0, 1.2, (0, 0, 120), (255, 255, 230)),
    ("Best drink in the world", 4, 1.2, (0, 0, 0), (255, 255, 255)),
    ("NO SMOKING", 0, 2.4, (255, 255, 255), (20, 20, 160)),
    ("www.example.com/deal", 2, 1.1, (0, 0, 0), (255, 255, 255)),
    ("Kids eat free on Sundays", 6, 1.2, (0, 0, 0), (245, 245, 245)),
    ("ORDER ONLINE", 1, 1.3, (60, 60, 60), (200, 200, 200)),
]

ASR_CASES = [
    "Try Northwind Cola today. It is the best drink in the world, guaranteed.",
    "Our summer sale ends on Sunday, so visit the store before it closes.",
    "This product is not suitable for children under twelve years old.",
    "Call now and get two bottles for the price of one.",
    "The new flavour is lemon and lime with no added sugar.",
    "Please drink responsibly and never drink and drive.",
]


def _edit_distance(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _norm_words(text: str) -> list[str]:
    import re

    return re.findall(r"[a-z0-9']+", text.lower().replace("-", " "))


def ocr() -> dict:
    import cv2
    import numpy as np

    import media_text

    rows, chars, errors, started = [], 0, 0, time.perf_counter()
    for text, font, scale, ink, paper in OCR_CASES:
        image = np.zeros((720, 1280, 3), np.uint8)
        image[:] = (180, 190, 200)
        size = cv2.getTextSize(text, font, scale, 3)[0]
        x, y = (1280 - size[0]) // 2, 360
        cv2.rectangle(image, (x - 30, y - size[1] - 30), (x + size[0] + 30, y + 30), paper, -1)
        cv2.putText(image, text, (x, y), font, scale, ink, 3)
        ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
        lines = media_text.recognize_text(jpeg.tobytes())
        read = " ".join(line["text"] for line in lines)
        distance = _edit_distance(read.upper().replace(" ", ""), text.upper().replace(" ", ""))
        chars += len(text.replace(" ", ""))
        errors += distance
        rows.append({"truth": text, "read": read, "char_errors": distance,
                     "exact": read.strip().upper() == text.upper()})
    return {"engine": media_text.OCR_ENGINE_ID, "lines": len(rows),
            "character_error_rate": round(errors / chars, 4),
            "exact_line_rate": round(sum(r["exact"] for r in rows) / len(rows), 3),
            "note": "Case and spacing ignored for CER; exact compares upper-cased text.",
            "seconds": round(time.perf_counter() - started, 1), "rows": rows}


def _speech(path: Path, text: str) -> str:
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak:
        subprocess.run([espeak, "-v", "en-us", "-s", "150", "-w", str(path), text], check=True, timeout=60)
        return "espeak-ng"
    script = ("Add-Type -AssemblyName System.Speech; "
              "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.SetOutputToWaveFile('{path}'); $s.Speak('{text}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                   check=True, timeout=60)
    return "windows-sapi"


def asr() -> dict:
    import media_text

    rows, words, errors, audio, compute = [], 0, 0, 0.0, 0.0
    with tempfile.TemporaryDirectory() as tmp:
        for i, text in enumerate(ASR_CASES):
            wav = Path(tmp) / f"s{i}.wav"
            voice = _speech(wav, text)
            started = time.perf_counter()
            result = media_text.transcribe(str(wav), timeout=300)
            compute += time.perf_counter() - started
            heard = " ".join(s["text"] for s in result["segments"])
            if result["segments"]:
                audio += result["segments"][-1]["end"]
            truth_words, heard_words = _norm_words(text), _norm_words(heard)
            distance = _edit_distance(heard_words, truth_words)
            words += len(truth_words)
            errors += distance
            rows.append({"truth": text, "heard": heard.strip(), "word_errors": distance})
    return {"model": media_text.ASR_MODEL_ID, "voice": voice, "sentences": len(rows),
            "word_error_rate": round(errors / words, 4),
            "real_time_factor": round(compute / audio, 3) if audio else None,
            "note": "Synthesised voices are cleaner than real speech; this WER is a floor, not an estimate.",
            "rows": rows}


def tracking() -> dict:
    import frames
    import tracking as engine

    scenarios = [("slow diagonal", {"speed": (120.0, 40.0)}, (1.0, 0.0, 3.9)),
                 ("fast horizontal", {"speed": (260.0, 0.0)}, (1.0, 0.0, 3.9)),
                 ("scene cut at 2.6 s", {"cut_at": 2.6}, (1.0, 0.0, 3.9)),
                 ("leaves the frame", {"speed": (450.0, 0.0)}, (0.5, 0.0, 3.9)),
                 ("backward from 3.0 s", {"speed": (120.0, 40.0)}, (3.0, 1.0, 3.5))]
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, kw, (anchor, start, end) in scenarios:
            path = Path(tmp) / "c.mp4"
            truth = frames.moving_clip(path, **kw)
            started = time.perf_counter()
            track = engine.track(str(path), truth(anchor), anchor, start, end)
            scores = [frames.iou(p.box, truth(p.t)) for p in track.points if truth(p.t)]
            rows.append({"scenario": name, "mean_iou": round(sum(scores) / len(scores), 3),
                         "min_iou": round(min(scores), 3), "span": [round(track.start_t, 2), round(track.end_t, 2)],
                         "stopped_before": track.stopped_before, "stopped_after": track.stopped_after,
                         "seconds": round(time.perf_counter() - started, 2)})
    return {"engine": engine.ENGINE_ID, "scenarios": rows}


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out")
    parser.add_argument("--only", choices=["ocr", "asr", "tracking"])
    args = parser.parse_args()
    import os

    os.environ.setdefault("OCR_PROVIDER", "local")
    os.environ.setdefault("TRANSCRIPTION_PROVIDER", "local")
    report = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "host": {"machine": platform.machine(), "processor": platform.processor(),
                       "python": platform.python_version(), "os": platform.platform()},
              "caveat": "Synthetic, clean inputs generated by this script. Not real-world accuracy."}
    for name, fn in (("ocr", ocr), ("asr", asr), ("tracking", tracking)):
        if args.only in (None, name):
            report[name] = fn()
    text = json.dumps(report, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
