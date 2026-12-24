"""Media probing and frame extraction: local FFmpeg work only (upgrade Phase 3).

This module touches no network and no database. The pipeline downloads the
finalized source, calls `probe_media` and `validate_media`, then
`extract_frames` into a temporary directory, and stores what comes out.
Keeping FFmpeg separate from S3 and MongoDB is what lets every failure mode
here be tested against the real binary.

WHAT CHANGED FROM PHASE 4, AND WHY (Checkpoint A defects D-6, D-7, D-8)
-----------------------------------------------------------------------
* ffprobe ran through `ffmpeg.probe`, which has no timeout, so a hostile
  container could hang a worker indefinitely. It now runs with a wall-clock
  limit and is killed on expiry.
* Extraction read MJPEG from FFmpeg's stdout while never reading stderr. A
  noisy input could fill the stderr pipe and deadlock both processes, and the
  timeout only applied after stdout closed, so a stalled decoder blocked
  forever. FFmpeg now writes frames to files and its diagnostics to a file -
  no pipes - and a supervising loop enforces an overall deadline and an
  external stop signal (cancellation, lost lease), killing the process when
  either fires.
* Frames were full resolution at near-maximum JPEG quality. They are now
  scaled down (never up) to FRAME_MAX_EDGE on the long side, which bounds the
  request size and the image-token cost.
* Only duration was known. Width, height, frame rate, codec, rotation and
  audio presence are now probed and validated before any frame is produced.

SAMPLING POLICY AND ITS LIMITS
------------------------------
Frames are sampled uniformly at FRAME_SAMPLE_FPS (default 1) with FFmpeg's
`fps` filter, up to MAX_FRAMES_PER_VIDEO. Frame `n` represents time
`n / fps` seconds - the sampling instant, which is what the player seeks to.

* A violation visible for less than one sampling interval can be missed
  entirely. Sampled frames are NOT exhaustive coverage of a video.
* Variable-frame-rate sources are resampled onto the fixed grid by the `fps`
  filter; the frame chosen for an instant is the nearest decoded frame.
* FFmpeg applies the container's rotation metadata while decoding, so frames
  are in display orientation; reported width/height are display dimensions.
* Adaptive sampling, scene detection, OCR and audio are Phase 7.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

# Retained for anything importing these names; authoritative values are config.
FPS = 1
MAX_DURATION = 60

# How often the supervising loop checks the deadline and the stop signal.
_POLL_SECONDS = 0.1


class ExtractionError(RuntimeError):
    """Probing or extraction failed.

    The message is a safe, owner-readable summary - no path, bucket or FFmpeg
    output - so it can be stored as a job's `error_summary`.
    `retryable` is False for anything that would fail identically next time.
    """

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class ExtractionStopped(ExtractionError):
    """The caller's stop signal fired (cancellation or a lost lease)."""


@dataclass(frozen=True)
class MediaInfo:
    duration_seconds: float
    width: int
    height: int
    frame_rate: float | None
    codec: str | None
    rotation: int
    has_audio: bool
    container: str | None
    # ADR 0027: what decides whether browsers can play the file as is.
    audio_codec: str | None = None
    pix_fmt: str | None = None

    def as_fields(self) -> dict:
        return {
            "duration_seconds": round(self.duration_seconds, 3),
            "width": self.width,
            "height": self.height,
            "frame_rate": round(self.frame_rate, 3) if self.frame_rate else None,
            "codec": self.codec,
            "rotation": self.rotation,
            "has_audio": self.has_audio,
            "container": self.container,
            "audio_codec": self.audio_codec,
            "pix_fmt": self.pix_fmt,
        }


@dataclass(frozen=True)
class ExtractedFrame:
    frame_number: int
    timestamp: float
    path: str
    width: int | None
    height: int | None
    # Why this frame was sampled (upgrade Phase 7): "fixed" (the regular
    # FRAME_SAMPLE_FPS grid), "scene" (a detected scene change) or "text" (a
    # word the policy lists was read here, between samples; ADR 0033).
    reason: str = "fixed"


def _ratio(value) -> float | None:
    """'30000/1001' -> 29.97; None for 0/0 or junk."""
    if not isinstance(value, str) or "/" not in value:
        return None
    num, _, den = value.partition("/")
    try:
        n, d = float(num), float(den)
    except ValueError:
        return None
    if d == 0 or n <= 0:
        return None
    return n / d


def _rotation(stream: dict) -> int:
    for side in stream.get("side_data_list") or []:
        if "rotation" in side:
            try:
                return int(round(float(side["rotation"]))) % 360
            except (TypeError, ValueError):
                pass
    try:
        return int((stream.get("tags") or {}).get("rotate", 0)) % 360
    except (TypeError, ValueError):
        return 0


def _run_supervised(
    command: list[str],
    *,
    timeout: float,
    should_stop: Callable[[], bool] | None,
    stderr_path: Path | None,
    capture_stdout: bool = False,
) -> tuple[int, bytes]:
    """Run a subprocess with no pipes it could block on, under a deadline.

    stdout is captured only for ffprobe (small, bounded JSON) via a file, not
    a pipe. The process is killed - and reaped - when the deadline passes or
    `should_stop()` returns True; both raise.
    """
    stdout_handle = None
    stdout_file = None
    if capture_stdout:
        import tempfile

        stdout_file = tempfile.TemporaryFile()
        stdout_handle = stdout_file
    stderr_handle = open(stderr_path, "wb") if stderr_path else subprocess.DEVNULL
    try:
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=stdout_handle or subprocess.DEVNULL,
                stderr=stderr_handle,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
            )
        except FileNotFoundError as exc:
            raise ExtractionError(
                "Video processing is unavailable on this server (FFmpeg not found).",
                retryable=False,
            ) from exc

        deadline = time.monotonic() + timeout
        try:
            while True:
                code = process.poll()
                if code is not None:
                    break
                if should_stop is not None and should_stop():
                    raise ExtractionStopped("Processing was stopped.")
                if time.monotonic() > deadline:
                    raise ExtractionError(
                        "Video processing took too long and was stopped.", retryable=False
                    )
                time.sleep(_POLL_SECONDS)
        except BaseException:
            _kill(process)
            raise

        output = b""
        if stdout_file is not None:
            stdout_file.seek(0)
            output = stdout_file.read(4 * 1024 * 1024)
        return code, output
    finally:
        if stdout_file is not None:
            stdout_file.close()
        if stderr_path:
            stderr_handle.close()


def _kill(process) -> None:
    """Terminate and reap. FFmpeg spawns no children, so the PID is the tree."""
    try:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
    except Exception:
        logger.warning("Could not cleanly stop an FFmpeg subprocess")


def probe_media(path: str, *, timeout: float | None = None) -> MediaInfo:
    """Read container and stream metadata with ffprobe, under a time limit.

    Raises:
        ExtractionError: unreadable, not a video, or ffprobe unavailable/slow.
    """
    import config

    limit = timeout if timeout is not None else config.load_ffprobe_timeout_seconds()
    code, output = _run_supervised(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        timeout=limit, should_stop=None, stderr_path=None, capture_stdout=True,
    )
    if code != 0:
        raise ExtractionError(
            "The file could not be read as a video. It may be corrupt or in an "
            "unsupported format."
        )
    try:
        data = json.loads(output.decode("utf-8", "replace") or "{}")
    except ValueError:
        raise ExtractionError("The video could not be inspected.") from None

    streams = data.get("streams") or []
    video = next(
        (
            s for s in streams
            if s.get("codec_type") == "video"
            and not (s.get("disposition") or {}).get("attached_pic")
        ),
        None,
    )
    if video is None:
        raise ExtractionError("The file contains no video stream.")

    fmt = data.get("format") or {}
    raw_duration = video.get("duration") or fmt.get("duration")
    try:
        duration = float(raw_duration)
    except (TypeError, ValueError):
        raise ExtractionError("The video's duration could not be determined.") from None
    if not (duration > 0) or duration != duration:
        raise ExtractionError("The video reports a zero or invalid duration.")

    try:
        width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    if width <= 0 or height <= 0:
        raise ExtractionError("The video's dimensions could not be determined.")

    rotation = _rotation(video)
    if rotation in (90, 270):
        width, height = height, width

    return MediaInfo(
        duration_seconds=duration,
        width=width,
        height=height,
        frame_rate=_ratio(video.get("avg_frame_rate")) or _ratio(video.get("r_frame_rate")),
        codec=(video.get("codec_name") or None),
        rotation=rotation,
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
        container=(fmt.get("format_name") or None),
        audio_codec=next((s.get("codec_name") for s in streams
                          if s.get("codec_type") == "audio"), None),
        pix_fmt=video.get("pix_fmt") or None,
    )


def validate_media(info: MediaInfo) -> None:
    """Refuse inputs over the configured bounds before any frame is produced."""
    import config

    max_duration = config.load_max_video_duration_seconds()
    if info.duration_seconds > max_duration:
        raise ExtractionError(
            f"The video is {info.duration_seconds:.1f}s long; the limit for "
            f"analysis is {max_duration}s."
        )
    max_dim = config.load_max_video_dimension()
    if info.width > max_dim or info.height > max_dim:
        raise ExtractionError(
            f"The video is {info.width}x{info.height}; the largest accepted "
            f"dimension is {max_dim} pixels."
        )


def _jpeg_size(path: Path) -> tuple[int | None, int | None]:
    """Width and height from a JPEG's SOF marker, without an image library."""
    try:
        data = path.read_bytes()
    except OSError:
        return None, None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            height = int.from_bytes(data[i + 5:i + 7], "big")
            width = int.from_bytes(data[i + 7:i + 9], "big")
            return width, height
        length = int.from_bytes(data[i + 2:i + 4], "big")
        i += 2 + length
    return None, None


def extract_frames(
    path: str,
    out_dir: str,
    *,
    duration_seconds: float,
    should_stop: Callable[[], bool] | None = None,
) -> tuple[list[ExtractedFrame], bool]:
    """Sample frames into `out_dir` as JPEGs. Returns (frames, truncated).

    `truncated` is True when the frame cap, not the end of the video, stopped
    sampling - so coverage claims can say so.

    Raises:
        ExtractionStopped: `should_stop()` returned True; FFmpeg was killed.
        ExtractionError: decode failure, timeout, or no frames produced.
    """
    import config

    fps = config.load_frame_sample_fps()
    max_frames = config.load_max_frames_per_video()
    edge = config.load_frame_max_edge()
    timeout = config.load_ffmpeg_timeout_seconds()

    expected = int(duration_seconds * fps) + 1
    truncated = expected > max_frames

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # Scale down to fit edge x edge, never up; even dimensions for the encoder.
    # round=up: sample n is the picture on screen AT n/fps. FFmpeg's default
    # (nearest) returned the frame ~0.46 s LATER than its label, so evidence,
    # correction windows and verification disagreed with the video.
    vf = (
        f"fps={fps}:round=up,"
        f"scale=w='min({edge},iw)':h='min({edge},ih)':"
        f"force_original_aspect_ratio=decrease:force_divisible_by=2"
    )
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y",
        "-i", str(path),
        "-vf", vf,
        "-frames:v", str(max_frames),
        "-q:v", "3",
        "-start_number", "0",
        str(out / "frame_%04d.jpg"),
    ]
    stderr_path = out / "ffmpeg-stderr.log"
    code, _ = _run_supervised(
        command, timeout=timeout, should_stop=should_stop, stderr_path=stderr_path
    )

    files = sorted(out.glob("frame_*.jpg"))
    if code != 0 and not files:
        try:
            detail = stderr_path.read_text(errors="replace")[:500]
        except OSError:
            detail = ""
        # Operators see FFmpeg's words in the log; the owner sees a safe line.
        logger.error("FFmpeg exited %s: %s", code, detail)
        raise ExtractionError("The video could not be decoded.")
    if not files:
        raise ExtractionError("No frames could be extracted from the video.")

    frames = []
    for number, file in enumerate(files):
        if number and number / fps >= duration_seconds:
            break  # FFmpeg may repeat the last picture once at end of stream
        width, height = _jpeg_size(file)
        frames.append(
            ExtractedFrame(
                frame_number=number,
                timestamp=round(number / fps, 3),
                path=str(file),
                width=width,
                height=height,
            )
        )
    if config.load_sampling_profile() == "adaptive":
        budget = max(0, min(config.load_max_scene_frames(), max_frames - len(frames)))
        if budget:
            scenes = scene_frames(path, out, threshold=config.load_scene_threshold(), edge=edge,
                                  limit=budget, timeout=timeout, should_stop=should_stop)
            frames = merge_samples(frames, scenes, fps=fps)
    return frames, truncated


SCENE_MIN_GAP = 0.25  # seconds; a scene frame this close to a sample adds nothing
_PTS = re.compile(r"pts_time:\s*([0-9.]+)")


def scene_frames(path, out: Path, *, threshold: float, edge: int, limit: int, timeout: float,
                 should_stop=None) -> list[ExtractedFrame]:
    """Frames at detected scene changes, with their presentation timestamps.

    Timestamps come from each frame's PTS (via showinfo), not from a frame
    count, so they stay correct for variable-frame-rate video.
    """
    vf = (f"select='gt(scene,{threshold})',showinfo,"
          f"scale=w='min({edge},iw)':h='min({edge},ih)':"
          f"force_original_aspect_ratio=decrease:force_divisible_by=2")
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "info", "-y", "-i", str(path),
               "-vf", vf, "-fps_mode", "vfr", "-frames:v", str(limit), "-q:v", "3",
               "-start_number", "0", str(out / "scene_%04d.jpg")]
    log = out / "ffmpeg-scene.log"
    code, _ = _run_supervised(command, timeout=timeout, should_stop=should_stop, stderr_path=log)
    files = sorted(out.glob("scene_*.jpg"))
    try:
        text = log.read_text(errors="replace")
    except OSError:
        text = ""
    if code != 0 and not files and "received no packets" in text:
        return []  # no scene change cleared the threshold: a real, empty answer
    times = [float(t) for t in _PTS.findall(text)]
    if code != 0 or len(times) < len(files):
        # Scene detection is an addition: if it cannot be trusted, the fixed
        # samples still stand. Logged, never silently half-used.
        logger.warning("Scene detection unusable (exit %s, %d times for %d files)",
                       code, len(times), len(files))
        return []
    result = []
    for file, ts in zip(files, times):
        width, height = _jpeg_size(file)
        result.append(ExtractedFrame(frame_number=-1, timestamp=round(ts, 3), path=str(file),
                                     width=width, height=height, reason="scene"))
    return result


def probe_frames(path, out: Path, *, fps: int, edge: int, limit: int, duration: float,
                 timeout: float, should_stop=None) -> list[ExtractedFrame]:
    """A denser grid, only to be read for listed words (ADR 0033)."""
    out.mkdir(parents=True, exist_ok=True)
    vf = (f"fps={fps}:round=up,scale=w='min({edge},iw)':h='min({edge},ih)':"
          f"force_original_aspect_ratio=decrease:force_divisible_by=2")
    code, _ = _run_supervised(
        ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y", "-i", str(path), "-vf", vf,
         "-frames:v", str(limit), "-q:v", "3", "-start_number", "0", str(out / "probe_%05d.jpg")],
        timeout=timeout, should_stop=should_stop, stderr_path=out / "ffmpeg-probe.log")
    if code != 0:
        raise ExtractionError("The video could not be read between samples.")
    return [ExtractedFrame(frame_number=-1, timestamp=round(n / fps, 3), path=str(file),
                           width=w, height=h, reason="text")
            for n, file in enumerate(sorted(out.glob("probe_*.jpg"))) if n / fps < duration
            for w, h in [_jpeg_size(file)]]


def scene_cuts(path, *, timeout: float, should_stop=None, threshold: float = 0.3) -> list[float]:
    """Times of hard cuts, from every decoded frame at thumbnail size.

    They bound how long something seen in one sample stayed on screen: it did
    not outlive its shot. Supplementary: [] when it cannot be measured.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "cuts.log"
        command = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "info", "-i", str(path), "-an",
                   "-vf", f"scale=160:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"]
        _run_supervised(command, timeout=timeout, should_stop=should_stop, stderr_path=log)
        text = log.read_text(errors="replace") if log.exists() else ""
    return [round(float(t), 3) for t in _PTS.findall(text)][:500]


def merge_samples(fixed: list[ExtractedFrame], scenes: list[ExtractedFrame], *,
                  fps: int) -> list[ExtractedFrame]:
    """Fixed samples plus scene frames not within SCENE_MIN_GAP of a sample,
    renumbered in time order."""
    kept = list(fixed)
    for scene in scenes:
        if all(abs(scene.timestamp - f.timestamp) >= SCENE_MIN_GAP for f in kept):
            kept.append(scene)
    kept.sort(key=lambda f: (f.timestamp, f.reason != "fixed"))
    return [ExtractedFrame(frame_number=i, timestamp=f.timestamp, path=f.path, width=f.width,
                           height=f.height, reason=f.reason) for i, f in enumerate(kept)]


def coverage(frames: list[ExtractedFrame], duration: float) -> dict:
    """What the samples cover: counts by reason and the longest unsampled gap."""
    times = sorted(f.timestamp for f in frames)
    edges = [0.0, *times, max(duration, times[-1] if times else 0.0)]
    gap = max((b - a for a, b in zip(edges, edges[1:])), default=duration)
    return {"fixed": sum(f.reason == "fixed" for f in frames),
            "scene": sum(f.reason == "scene" for f in frames),
            "text": sum(f.reason == "text" for f in frames),
            "max_gap_seconds": round(gap, 3)}


_SILENCE = re.compile(r"silence_(start|end):\s*(-?[0-9.]+)")


def audio_activity(path, *, duration: float, timeout: float, should_stop=None) -> dict:
    """Silent and audible time from FFmpeg silencedetect (-50 dB, >= 0.5 s).

    Presence of sound only: this is NOT speech recognition or content analysis.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "silence.log"
        command = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "info", "-i", str(path),
                   "-vn", "-af", "silencedetect=noise=-50dB:d=0.5", "-f", "null", "-"]
        code, _ = _run_supervised(command, timeout=timeout, should_stop=should_stop,
                                  stderr_path=log)
        text = log.read_text(errors="replace") if log.exists() else ""
    if code != 0:
        raise ExtractionError("The audio track could not be measured.")
    segments, start = [], None
    for kind, value in _SILENCE.findall(text):
        t = max(0.0, float(value))
        if kind == "start":
            start = t
        elif start is not None:
            segments.append([round(start, 3), round(min(t, duration), 3)])
            start = None
    if start is not None:
        segments.append([round(start, 3), round(duration, 3)])
    silent = round(sum(e - s for s, e in segments), 3)
    return {"silent_segments": segments[:100], "silent_seconds": silent,
            "audible_seconds": round(max(0.0, duration - silent), 3),
            "method": "ffmpeg-silencedetect(-50dB,0.5s)"}


if __name__ == "__main__":
    import tempfile

    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) < 2:
        print("Usage: python extractor.py path/to/video.mp4")
        sys.exit(1)
    try:
        media = probe_media(sys.argv[1])
        validate_media(media)
        with tempfile.TemporaryDirectory() as tmp:
            result, cut = extract_frames(sys.argv[1], tmp, duration_seconds=media.duration_seconds)
            print(json.dumps(media.as_fields()))
            print(f"{len(result)} frame(s){' (truncated)' if cut else ''}")
    except ExtractionError as error:
        print(f"Extraction failed: {error}")
        sys.exit(1)
