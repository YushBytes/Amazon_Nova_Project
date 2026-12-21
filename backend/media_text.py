"""On-screen text recognition and speech transcription on this host (ADR 0020).

Two supplementary evidence sources, both free and local:

* OCR - RapidOCR with PaddleOCR PP-OCRv6 detection and recognition models
  bundled inside the `rapidocr` wheel, so the hash-locked dependency pins the
  model bytes too. Runs on onnxruntime. Reads printed text in each analysed
  frame: what it returns is characters, positions and the engine's
  confidence, never a judgement.
* Transcription - Whisper base.en (MIT) through faster-whisper/CTranslate2,
  int8 on CPU, fetched at a PINNED revision with every file SHA-256-verified
  before loading. ENGLISH ONLY. Audio is decoded by FFmpeg into 16 kHz mono
  float samples (PyAV is never asked to open user media).

WHAT THESE ARE NOT
------------------
Neither engine is exhaustive. OCR misses stylised, small, blurred or moving
text and only reads what the sampled frames contain; transcription mishears,
misses quiet or overlapping speech and does not identify speakers. Their
confidences are engine scores, not calibrated probabilities. An empty result
means "nothing recognised", never "nothing there".

Text from either engine is untrusted data: it is displayed and matched
against owner-written phrases, never executed and never sent to a model as
instructions.
"""

from __future__ import annotations

import hashlib
import logging
import re
import subprocess
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

# --- OCR ----------------------------------------------------------------------

OCR_ENGINE_ID = "rapidocr-3.10.1/PP-OCRv6-small"
OCR_MIN_CONFIDENCE = 0.6
OCR_MAX_LINES = 40
OCR_MAX_CHARS = 200
# The summary published with a result: distinct lines across all frames.
TEXT_SUMMARY_MAX_ITEMS = 200

# --- transcription --------------------------------------------------------------

ASR_REPO = "Systran/faster-whisper-base.en"
ASR_REVISION = "3d3d5dee26484f91867d81cb899cfcf72b96be6c"
ASR_MODEL_ID = f"whisper-base.en@{ASR_REVISION[:7]}"
ASR_FILES = {
    "config.json": "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb",
    "model.bin": "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
    "tokenizer.json": "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df",
    "vocabulary.txt": "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf",
}
ASR_LANGUAGE = "en"
SAMPLE_RATE = 16_000
# Media validation caps a clip at its configured maximum duration; this is a
# second, independent bound on the decoded samples held in memory (~19 MB).
MAX_AUDIO_SECONDS = 300
MAX_SEGMENTS = 400
MAX_SEGMENT_CHARS = 400


class MediaTextUnavailable(RuntimeError):
    """An engine cannot be used. The message is safe to show an operator."""


class MediaTextError(RuntimeError):
    """An engine ran but failed on this input. Safe to show the owner."""


def _clean(text: str, limit: int) -> str:
    text = "".join(ch for ch in str(text) if ch.isprintable())
    return " ".join(text.split())[:limit]


# ------------------------------------------------------------------------------
# OCR
# ------------------------------------------------------------------------------

_ocr_lock = threading.Lock()
# One recognition at a time: the pipeline analyses frames concurrently, and
# the RapidOCR wrapper is not documented as thread-safe. OCR is CPU-bound, so
# serialising costs nothing a second thread would have gained.
_ocr_call = threading.Lock()
_ocr_engine = None


def ocr_enabled() -> bool:
    import config

    return config.load_ocr_provider() == "local"


def _ocr():
    global _ocr_engine
    if _ocr_engine is None:
        with _ocr_lock:
            if _ocr_engine is None:
                try:
                    from rapidocr import RapidOCR

                    _ocr_engine = RapidOCR()
                except Exception as exc:
                    logger.exception("OCR engine failed to load")
                    raise MediaTextUnavailable("The text recognition engine could not be loaded.") from exc
    return _ocr_engine


def _normalised_box(points, width: int, height: int) -> list[float] | None:
    """[ymin, xmin, ymax, xmax] in the 0-1000 space every finding uses."""
    try:
        xs = [float(p[0]) for p in points]
        ys = [float(p[1]) for p in points]
    except (TypeError, ValueError, IndexError):
        return None
    if not xs or width <= 0 or height <= 0:
        return None
    clamp = lambda v: max(0.0, min(1000.0, v))  # noqa: E731
    box = [clamp(min(ys) / height * 1000), clamp(min(xs) / width * 1000),
           clamp(max(ys) / height * 1000), clamp(max(xs) / width * 1000)]
    if box[2] <= box[0] or box[3] <= box[1]:
        return None
    return [round(v, 1) for v in box]


def recognize_text(image_bytes: bytes) -> list[dict]:
    """Text lines in one frame: [{text, confidence, box}], best-effort, bounded.

    Lines below OCR_MIN_CONFIDENCE are dropped rather than shown as weak
    guesses. Raises MediaTextError for an unreadable image.
    """
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise MediaTextError("The frame could not be decoded for text recognition.")
    height, width = image.shape[:2]
    try:
        engine = _ocr()
        with _ocr_call:
            result = engine(image)
    except MediaTextUnavailable:
        raise
    except Exception as exc:
        raise MediaTextError("Text recognition failed on this frame.") from exc
    texts = getattr(result, "txts", None) or ()
    scores = getattr(result, "scores", None) or ()
    boxes = getattr(result, "boxes", None)
    boxes = boxes.tolist() if boxes is not None else [None] * len(texts)
    lines = []
    for text, score, points in zip(texts, scores, boxes):
        clean = _clean(text, OCR_MAX_CHARS)
        if not clean or float(score) < OCR_MIN_CONFIDENCE:
            continue
        lines.append({"text": clean, "confidence": round(float(score), 3),
                      "box": _normalised_box(points, width, height) if points else None})
        if len(lines) >= OCR_MAX_LINES:
            break
    return lines


def summarize_text(frames: list[dict]) -> dict:
    """Distinct recognised lines across frames, each with when it was seen.

    `frames` are frame rows with `timestamp`, `frame_number` and `ocr_text`.
    Lines are grouped case- and space-insensitively; the first occurrence
    keeps its box. Bounded at TEXT_SUMMARY_MAX_ITEMS (truncated flagged).
    """
    items: dict[str, dict] = {}
    read = failed = 0
    for frame in sorted(frames, key=lambda f: float(f.get("timestamp") or 0)):
        status = frame.get("ocr_status")
        if status == "failed":
            failed += 1
            continue
        if status != "read":
            continue
        read += 1
        ts = float(frame.get("timestamp") or 0)
        for line in frame.get("ocr_text") or []:
            key = " ".join(line["text"].lower().split())
            item = items.get(key)
            if item is None:
                items[key] = {"text": line["text"], "first_seen": ts, "last_seen": ts,
                              "frames": 1, "confidence": line.get("confidence"),
                              "box": line.get("box"), "frame_number": frame.get("frame_number")}
            else:
                item["last_seen"] = ts
                item["frames"] += 1
                item["confidence"] = max(item["confidence"] or 0, line.get("confidence") or 0)
    ordered = sorted(items.values(), key=lambda i: (i["first_seen"], i["text"]))
    return {"engine": OCR_ENGINE_ID, "frames_read": read, "frames_failed": failed,
            "items": ordered[:TEXT_SUMMARY_MAX_ITEMS],
            "truncated": len(ordered) > TEXT_SUMMARY_MAX_ITEMS}


# ------------------------------------------------------------------------------
# Transcription
# ------------------------------------------------------------------------------

_asr_lock = threading.Lock()
_asr_call = threading.Lock()      # one transcription at a time (inline mode can overlap jobs)
_asr_model = None
_asr_failure: str | None = None


def transcription_enabled() -> bool:
    import config

    return config.load_transcription_provider() == "local"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_asr_dir(directory: Path) -> Path:
    for name, expected in ASR_FILES.items():
        path = directory / name
        if not path.is_file():
            raise MediaTextUnavailable(f"The transcription model file {name} is missing.")
        if _sha256(path) != expected:
            raise MediaTextUnavailable(
                f"The transcription model file {name} does not match its pinned checksum.")
    return directory


def fetch_asr_model(cache_dir: str | None = None) -> Path:
    try:
        from huggingface_hub import snapshot_download

        path = snapshot_download(repo_id=ASR_REPO, revision=ASR_REVISION,
                                 allow_patterns=sorted(ASR_FILES), cache_dir=cache_dir)
    except Exception as exc:
        raise MediaTextUnavailable("The transcription model could not be downloaded.") from exc
    return verify_asr_dir(Path(path))


def _asr():
    global _asr_model, _asr_failure
    if _asr_model is not None:
        return _asr_model
    if _asr_failure is not None:
        raise MediaTextUnavailable(_asr_failure)
    with _asr_lock:
        if _asr_model is not None:
            return _asr_model
        try:
            import config
            from faster_whisper import WhisperModel

            configured = config.load_transcription_model_dir()
            directory = (verify_asr_dir(Path(configured)) if configured
                         else fetch_asr_model(config.load_transcription_cache_dir()))
            _asr_model = WhisperModel(str(directory), device="cpu", compute_type="int8",
                                      cpu_threads=2)
            logger.info("Transcription model %s loaded", ASR_MODEL_ID)
            return _asr_model
        except MediaTextUnavailable as exc:
            _asr_failure = str(exc)
        except Exception:
            logger.exception("Transcription model failed to load")
            _asr_failure = "The transcription model could not be loaded."
        raise MediaTextUnavailable(_asr_failure)


def reset() -> None:
    """Forget loaded engines and remembered failures. For tests."""
    global _ocr_engine, _asr_model, _asr_failure
    _ocr_engine = None
    _asr_model = None
    _asr_failure = None


def decode_audio(path: str, *, timeout: float) -> bytes:
    """16 kHz mono float32 little-endian samples, via FFmpeg, bounded."""
    limit = MAX_AUDIO_SECONDS * SAMPLE_RATE * 4
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
               "-ar", str(SAMPLE_RATE), "-t", str(MAX_AUDIO_SECONDS), "-f", "f32le", "-"]
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise MediaTextError("Decoding the audio for transcription took too long.") from exc
    except OSError as exc:
        raise MediaTextUnavailable("FFmpeg is not available to decode audio.") from exc
    if done.returncode != 0:
        raise MediaTextError("The audio track could not be decoded for transcription.")
    return done.stdout[:limit]


def transcribe(path: str, *, timeout: float) -> dict:
    """Timestamped English speech segments of a media file.

    Returns {model, language, segments: [{start, end, text, avg_logprob,
    no_speech_prob}], truncated}. No speech -> no segments (voice-activity
    detection drops silence instead of letting the model invent words).
    """
    import numpy as np

    samples = np.frombuffer(decode_audio(path, timeout=timeout), dtype="<f4")
    model = _asr()
    try:
        with _asr_call:
            segments, _info = model.transcribe(samples, language=ASR_LANGUAGE, beam_size=5,
                                               vad_filter=True, condition_on_previous_text=False)
            segments = list(segments)    # decoding is lazy: finish it inside the lock
        out = []
        truncated = False
        for seg in segments:
            text = _clean(seg.text, MAX_SEGMENT_CHARS)
            if not text:
                continue
            if len(out) >= MAX_SEGMENTS:
                truncated = True
                break
            out.append({"start": round(float(seg.start), 2), "end": round(float(seg.end), 2),
                        "text": text, "avg_logprob": round(float(seg.avg_logprob), 3),
                        "no_speech_prob": round(float(seg.no_speech_prob), 3)})
    except Exception as exc:
        raise MediaTextError("Transcription failed on this audio track.") from exc
    return {"model": ASR_MODEL_ID, "language": ASR_LANGUAGE, "segments": out,
            "truncated": truncated}


# ------------------------------------------------------------------------------
# Phrase matching (deterministic; used by brand_policy for audio rules)
# ------------------------------------------------------------------------------

# Normalization (version recorded with each check). Applied IDENTICALLY to
# the policy phrase and to the transcript, then compared as exact whole-word
# sequences, so "twelve years" matches "12 years" and "flavour" matches
# "flavor" - and nothing fuzzier. No stemming, synonyms or edit distance:
# every match stays reproducible from the transcript text and these rules.
NORMALIZATION_VERSION = "phrase-norm-v1"

_WORD = re.compile(r"[a-z0-9']+")
_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split())}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
_ORDINALS = {w: f"{i + 1}{'st' if i == 0 else 'nd' if i == 1 else 'rd' if i == 2 else 'th'}"
             for i, w in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh "
    "twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth "
    "nineteenth twentieth".split())}
# British -> American, only where the word has ONE meaning (e.g. not
# "tyre"/"tire" or "cheque"/"check"). Plurals and common inflections listed.
_SPELLING = {
    "colour": "color", "colours": "colors", "coloured": "colored", "flavour": "flavor",
    "flavours": "flavors", "flavoured": "flavored", "favour": "favor", "favourite": "favorite",
    "favourites": "favorites", "honour": "honor", "humour": "humor", "labour": "labor",
    "neighbour": "neighbor", "neighbours": "neighbors", "rumour": "rumor", "behaviour": "behavior",
    "centre": "center", "centres": "centers", "metre": "meter", "metres": "meters",
    "litre": "liter", "litres": "liters", "theatre": "theater", "fibre": "fiber",
    "organise": "organize", "organised": "organized", "realise": "realize",
    "recognise": "recognize", "apologise": "apologize", "analyse": "analyze",
    "licence": "license", "defence": "defense", "offence": "offense", "catalogue": "catalog",
    "travelled": "traveled", "cancelled": "canceled", "jewellery": "jewelry",
    "aluminium": "aluminum", "grey": "gray", "programme": "program", "programmes": "programs",
}


def _numbers(tokens: list[str]) -> list[str]:
    """Number words to digits: "twenty one" -> "21", "one hundred and five"
    -> "105". Consecutive unit words stay separate ("one two" -> "1 2")."""
    out: list[str] = []
    total = current = 0
    active = False
    last = None  # "unit" | "teen" | "tens" | "scale"

    def flush():
        nonlocal total, current, active, last
        if active:
            out.append(str(total + current))
        total = current = 0
        active = False
        last = None

    for i, tok in enumerate(tokens):
        if tok in _UNITS:
            value = _UNITS[tok]
            kind = "teen" if value >= 10 else "unit"
            if active and (last in ("unit", "teen") or (last == "tens" and kind == "teen")):
                flush()
            current += value
            active, last = True, kind
        elif tok in _TENS:
            if active and last in ("unit", "teen", "tens"):
                flush()
            current += _TENS[tok]
            active, last = True, "tens"
        elif tok == "a" and not active and i + 1 < len(tokens) and tokens[i + 1] in _SCALES:
            current, active, last = 1, True, "unit"            # "a hundred" -> 100
        elif tok in _SCALES and active:
            scale = _SCALES[tok]
            if scale == 100:
                current = (current or 1) * 100
            else:
                total += (current or 1) * scale
                current = 0
            last = "scale"
        elif tok == "and" and active and last == "scale" and i + 1 < len(tokens) and (
                tokens[i + 1] in _UNITS or tokens[i + 1] in _TENS):
            continue
        else:
            flush()
            out.append(_ORDINALS.get(tok, tok))
    flush()
    return out


def normalize_words(text: str) -> list[str]:
    """The normalized word sequence used for phrase matching."""
    import unicodedata

    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[\u2018\u2019\u02bc`]", "'", text)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)          # 1,000 -> 1000
    text = text.replace("&", " and ").replace("%", " percent ")
    text = re.sub(r"[-\u2010-\u2015/]", " ", text)             # hyphens and dashes
    tokens = [_SPELLING.get(t, t) for t in _WORD.findall(text)]
    return _numbers([t.strip("'") for t in tokens if t.strip("'")])


def _words(text: str) -> list[str]:
    return normalize_words(text)


def find_phrase(phrase: str, segments: list[dict]) -> dict | None:
    """The first segment containing `phrase` as whole words after the
    `normalize_words` rules (case, Unicode, punctuation, number words,
    British/American spelling). Exact sequence only: no stemming, synonyms or
    fuzzy matching, so a match is always reproducible.
    """
    target = _words(phrase)
    if not target:
        return None
    n = len(target)
    for seg in segments:
        words = _words(seg.get("text") or "")
        if any(words[i:i + n] == target for i in range(len(words) - n + 1)):
            return seg
    return None


__all__ = (
    "ASR_FILES", "ASR_MODEL_ID", "ASR_REVISION", "MediaTextError", "MediaTextUnavailable",
    "NORMALIZATION_VERSION", "OCR_ENGINE_ID", "decode_audio", "fetch_asr_model", "find_phrase", "normalize_words", "ocr_enabled",
    "recognize_text", "reset", "summarize_text", "transcribe", "transcription_enabled",
    "verify_asr_dir",
)
