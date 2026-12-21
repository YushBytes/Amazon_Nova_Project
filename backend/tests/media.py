"""Synthetic test media, generated with the real FFmpeg (upgrade Phase 3).

Nothing here is committed: every clip is generated into a pytest tmp dir from
FFmpeg's built-in `lavfi` sources, so it is deterministic, licence-free and a
few kilobytes. The scripted evidence region (`analysis_provider.FIXTURE_BOX`,
[ymin, xmin, ymax, xmax] in 0-1000) is painted solid red on every frame, so an
overlay can be checked against real pixels.

REQUIRED VS OPTIONAL
--------------------
Locally a missing FFmpeg skips these tests. With NOVAFLOW_REQUIRE_INTEGRATION=1
(set in CI) a missing FFmpeg is a FAILURE: a required integration test must
never pass by quietly not running.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
REQUIRED = os.getenv("NOVAFLOW_REQUIRE_INTEGRATION") == "1"


def ffmpeg_or_skip() -> None:
    if FFMPEG and FFPROBE:
        return
    if REQUIRED:
        pytest.fail("FFmpeg is required (NOVAFLOW_REQUIRE_INTEGRATION=1) but not on PATH")
    pytest.skip("ffmpeg/ffprobe not on PATH")


def requires_ffmpeg(func):
    """Marker + runtime check (skip locally, fail when required)."""
    func = pytest.mark.requires_ffmpeg(func)

    import functools

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        ffmpeg_or_skip()
        return func(*args, **kwargs)

    return wrapper


def _box_pixels(width: int, height: int):
    from analysis_provider import FIXTURE_BOX

    ymin, xmin, ymax, xmax = FIXTURE_BOX
    return (
        round(xmin / 1000 * width), round(ymin / 1000 * height),
        round((xmax - xmin) / 1000 * width), round((ymax - ymin) / 1000 * height),
    )


def make_video(path: Path, *, seconds: float = 4, fps: int = 25, size: str = "640x360",
               audio: bool = True, rotate: int | None = None, color_per_second: bool = False) -> Path:
    """An H.264 MP4 with the scripted red evidence box."""
    ffmpeg_or_skip()
    width, height = (int(v) for v in size.split("x"))
    x, y, w, h = _box_pixels(width, height)
    if color_per_second:
        # Red on even seconds, green on odd ones, so a sampled frame's time
        # can be checked from its pixels.
        source = (f"color=c=red:size={size}:rate={fps}:duration={seconds},"
                  f"geq=r='if(lt(mod(T,2),1),255,0)':g='if(lt(mod(T,2),1),0,255)':b=0")
    else:
        source = f"testsrc=size={size}:rate={fps}:duration={seconds}"
    command = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", source]
    if audio:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    vf = f"drawbox=x={x}:y={y}:w={w}:h={h}:color=red@1:t=fill" if not color_per_second else "null"
    command += ["-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if audio:
        command += ["-c:a", "aac", "-shortest"]
    plain = path.with_suffix(".plain.mp4") if rotate else path
    command.append(str(plain))
    subprocess.run(command, check=True, timeout=120)
    if rotate:
        subprocess.run([FFMPEG, "-v", "error", "-y", "-display_rotation:v:0", str(rotate),
                        "-i", str(plain), "-c", "copy", str(path)], check=True, timeout=60)
        plain.unlink()
    return path


def make_audio_only(path: Path) -> Path:
    ffmpeg_or_skip()
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=2", "-c:a", "aac", str(path)],
                   check=True, timeout=60)
    return path


def make_corrupt(path: Path, source: Path) -> Path:
    """The first few kilobytes of a real MP4: a plausible header, no movie."""
    path.write_bytes(source.read_bytes()[:3000])
    return path


def pixel(image: Path, x: int, y: int) -> tuple[int, int, int]:
    """The decoded RGB at (x, y) of an image or a video's first frame."""
    ffmpeg_or_skip()
    out = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(image), "-frames:v", "1",
         "-vf", f"format=rgb24,crop=1:1:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True, timeout=30,
    ).stdout
    return out[0], out[1], out[2]


# Upgrade Phase 7: an annotated clip for sampling-coverage measurement.
FLASH_START, FLASH_END = 1.3, 1.7


def make_flash_clip(path: Path, *, seconds: float = 4, fps: int = 25) -> Path:
    """Grey video with ONE brief full-frame red event (FLASH_START..FLASH_END)
    that a 1 fps grid at 0, 1, 2, 3 s cannot sample, and audio that is a tone
    for the first 2 s and silence after - the ground truth for the tests."""
    ffmpeg_or_skip()
    command = [
        FFMPEG, "-v", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=gray:size=640x360:rate={fps}:duration={seconds}",
        "-f", "lavfi", "-i", f"aevalsrc='if(lt(t,2),0.5*sin(440*2*PI*t),0)':d={seconds}",
        "-vf", f"drawbox=x=0:y=0:w=iw:h=ih:color=red@1:t=fill:enable='between(t,{FLASH_START},{FLASH_END})'",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
    ]
    subprocess.run(command, check=True, timeout=120)
    return path


# ADR 0020: a clip with known on-screen text and known speech.
SPOKEN = "Try Northwind Cola today. It is the best drink in the world, guaranteed."
ON_SCREEN = "NORTHWIND COLA"


def speech_wav(path: Path, text: str = SPOKEN) -> Path:
    """Synthesised speech: espeak-ng (Linux, CI) or the Windows SAPI voice.

    Skips locally without either; FAILS under NOVAFLOW_REQUIRE_INTEGRATION=1.
    """
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak:
        subprocess.run([espeak, "-v", "en-us", "-s", "150", "-w", str(path), text],
                       check=True, timeout=60)
        return path
    if os.name == "nt":
        script = ("Add-Type -AssemblyName System.Speech; "
                  "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  f"$s.SetOutputToWaveFile('{path}'); $s.Speak('{text}'); $s.Dispose()")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       check=True, timeout=60)
        return path
    if REQUIRED:
        pytest.fail("A speech synthesiser (espeak-ng) is required but not installed")
    pytest.skip("no speech synthesiser (espeak-ng) available")


def make_text_speech_clip(path: Path, *, seconds: float = 6, with_text: bool = True) -> Path:
    """White video showing ON_SCREEN in large black letters from 1 s, with
    SPOKEN as its audio track. The ground truth for OCR and transcription."""
    ffmpeg_or_skip()
    wav = speech_wav(path.with_suffix(".wav"))
    draw = (f"drawtext=text='{ON_SCREEN}':fontsize=64:fontcolor=black:x=(w-tw)/2:y=(h-th)/2"
            ":enable='gte(t,1)'") if with_text else "null"
    subprocess.run([
        FFMPEG, "-v", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=white:size=1280x720:rate=25:duration={seconds}",
        "-i", str(wav), "-vf", draw, "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-af", "apad", "-t", str(seconds), str(path),
    ], check=True, timeout=120)
    return path
