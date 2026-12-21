"""Browser-compatible playback copies (ADR 0027).

Some accepted uploads cannot be decoded by browsers: MPEG-4 Part 2, HEVC,
10-bit or 4:4:4 H.264, MKV, AVI and QuickTime containers. Analysis works on
any of them (FFmpeg decodes the original), but the workspace player would
show "this browser cannot play the file".

For those videos the worker writes ONE derivative: H.264 (High profile,
yuv420p, even dimensions) plus AAC stereo in MP4 with the index first
(faststart). Frame timing is passed through and the output must match the
source's duration, so findings, tracks, transcript and correction windows
keep the same times. The original is never written to; the copy lives at
`sources/{video_id}/playback.mp4`, a key that names the same video, and
playback serves it pinned to its own ETag. Compatible uploads are served as
they are and are never transcoded.

Browser support basis: H.264/AAC in MP4 and VP8/VP9/AV1 with Opus/Vorbis
in WebM are the formats MDN lists as broadly supported by Chrome, Edge,
Firefox and Safari (MDN "Web video codec guide"; Safari's WebM and AV1
support is newer, so anything else is converted to H.264/AAC/MP4, the one
combination every current browser plays).
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

PLAYBACK_NAME = "playback.mp4"
_MP4_VIDEO = {"h264", "av1"}
_MP4_AUDIO = {None, "aac", "mp3"}
_WEBM_VIDEO = {"vp8", "vp9", "av1"}
_WEBM_AUDIO = {None, "opus", "vorbis"}
_PIX_FMTS = {None, "yuv420p", "yuvj420p"}
THREADS = 2          # bounded: a transcode must not starve local inference
DURATION_TOLERANCE = 0.1


def incompatibility(extension: str | None, media: dict) -> str | None:
    """Why browsers cannot be relied on to play this file, or None."""
    ext = (extension or "").lower().lstrip(".")
    video, audio = media.get("codec"), media.get("audio_codec")
    pix = media.get("pix_fmt")
    if ext in ("mp4", "m4v"):
        if video not in _MP4_VIDEO:
            return f"{video or 'unknown'} video in MP4 is not playable in all browsers"
        if audio not in _MP4_AUDIO:
            return f"{audio} audio in MP4 is not playable in all browsers"
    elif ext == "webm":
        if video not in _WEBM_VIDEO:
            return f"{video or 'unknown'} video in WebM is not playable in all browsers"
        if audio not in _WEBM_AUDIO:
            return f"{audio} audio in WebM is not playable in all browsers"
    else:
        return f"the {ext.upper() or 'unknown'} container is not playable in all browsers"
    if pix not in _PIX_FMTS:
        return f"{pix} pixels (10-bit or 4:4:4) are not playable in all browsers"
    return None


def transcode(source: str, output: str, *, has_audio: bool, timeout: float) -> None:
    """Write the H.264/AAC MP4 copy. Raises on failure; leaves no partial file."""
    out = Path(output)
    command = [
        "ffmpeg", "-v", "error", "-y", "-nostdin", "-threads", str(THREADS), "-i", source,
        "-map", "0:v:0", *(["-map", "0:a:0"] if has_audio else []),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high",
        "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-fps_mode", "passthrough",
        *(["-c:a", "aac", "-b:a", "160k", "-ac", "2"] if has_audio else []),
        "-movflags", "+faststart", "-map_metadata", "-1", "-threads", str(THREADS), str(out),
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=timeout)
    except (subprocess.SubprocessError, OSError):
        out.unlink(missing_ok=True)
        raise


def verify(output: str, source_duration: float, *, has_audio: bool) -> dict:
    """Probe the copy: H.264, playable pixels, same duration, audio kept."""
    import extractor

    info = extractor.probe_media(output)
    if info.codec != "h264" or info.pix_fmt not in ("yuv420p",):
        raise ValueError("the playback copy is not H.264 yuv420p")
    if abs(info.duration_seconds - source_duration) > DURATION_TOLERANCE:
        raise ValueError(f"the playback copy lasts {info.duration_seconds:.3f}s, "
                         f"the source {source_duration:.3f}s")
    if has_audio and not info.has_audio:
        raise ValueError("the playback copy lost the audio")
    return info.as_fields()


__all__ = ("PLAYBACK_NAME", "incompatibility", "transcode", "verify")
