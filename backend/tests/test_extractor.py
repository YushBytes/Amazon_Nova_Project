"""Probing and extraction against the REAL FFmpeg (upgrade Phase 3).

Replaces test_integration_ffmpeg.py, whose subject (`extract_and_store`,
which wrote straight to S3 and DynamoDB) no longer exists. Extraction is now
local-only, so every case here runs the real binary on generated media with no
cloud fake involved at all.

Also proves the three subprocess risks identified at Checkpoint A (D-6):
an unbounded ffprobe, a deadline that only applied after stdout closed, and a
stderr pipe nobody drained.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

import config
import extractor
from extractor import ExtractionError, ExtractionStopped
from media import make_audio_only, make_corrupt, make_video, pixel, requires_ffmpeg


@pytest.fixture(autouse=True)
def _fresh_settings():
    config.reset_settings_cache()
    yield
    config.reset_settings_cache()


# ---------------------------------------------------------------------------
# probe + validate
# ---------------------------------------------------------------------------

@requires_ffmpeg
def test_probe_reports_real_metadata(tmp_path):
    video = make_video(tmp_path / "a.mp4", seconds=3, size="640x360")
    info = extractor.probe_media(str(video))
    assert info.duration_seconds == pytest.approx(3.0, abs=0.1)
    assert (info.width, info.height) == (640, 360)
    assert info.frame_rate == pytest.approx(25.0)
    assert info.codec == "h264"
    assert info.has_audio is True
    assert info.rotation == 0


@requires_ffmpeg
def test_rotation_metadata_yields_display_dimensions(tmp_path):
    """A phone clip stored landscape with a 90-degree display matrix is a
    portrait video; reported dimensions and extracted frames must agree."""
    video = make_video(tmp_path / "r.mp4", seconds=2, size="640x360", rotate=90)
    info = extractor.probe_media(str(video))
    assert info.rotation == 90
    assert (info.width, info.height) == (360, 640)
    frames, _ = extractor.extract_frames(str(video), str(tmp_path / "f"), duration_seconds=info.duration_seconds)
    assert (frames[0].width, frames[0].height) == (360, 640)


@requires_ffmpeg
def test_a_corrupt_file_is_refused_with_a_safe_message(tmp_path):
    video = make_video(tmp_path / "a.mp4", seconds=2)
    corrupt = make_corrupt(tmp_path / "bad.mp4", video)
    with pytest.raises(ExtractionError) as info:
        extractor.probe_media(str(corrupt))
    assert str(tmp_path) not in str(info.value)
    assert "corrupt" in str(info.value) or "inspected" in str(info.value)


@requires_ffmpeg
def test_an_audio_only_file_has_no_video_stream(tmp_path):
    with pytest.raises(ExtractionError, match="no video stream"):
        extractor.probe_media(str(make_audio_only(tmp_path / "a.m4a")))


@requires_ffmpeg
def test_a_clip_over_the_duration_limit_is_refused_before_extraction(tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_VIDEO_DURATION_SECONDS", "2")
    info = extractor.probe_media(str(make_video(tmp_path / "a.mp4", seconds=4)))
    with pytest.raises(ExtractionError, match="limit for analysis is 2s"):
        extractor.validate_media(info)


def test_dimensions_over_the_limit_are_refused(monkeypatch):
    monkeypatch.setenv("MAX_VIDEO_DIMENSION", "1920")
    info = extractor.MediaInfo(5.0, 3840, 2160, 30.0, "hevc", 0, False, "mp4")
    with pytest.raises(ExtractionError, match="largest accepted"):
        extractor.validate_media(info)


# ---------------------------------------------------------------------------
# extraction
# ---------------------------------------------------------------------------

@requires_ffmpeg
def test_frames_are_numbered_from_zero_at_sampling_times(tmp_path):
    video = make_video(tmp_path / "a.mp4", seconds=4)
    frames, truncated = extractor.extract_frames(str(video), str(tmp_path / "f"), duration_seconds=4.0)
    assert [f.frame_number for f in frames] == [0, 1, 2, 3]
    assert [f.timestamp for f in frames] == [0.0, 1.0, 2.0, 3.0]
    assert truncated is False
    assert all(Path(f.path).read_bytes()[:2] == b"\xff\xd8" for f in frames)


@requires_ffmpeg
def test_each_frame_shows_the_instant_its_timestamp_names(tmp_path):
    """Red on even seconds, green on odd: frame n must show second n."""
    video = make_video(tmp_path / "c.mp4", seconds=4, audio=False, color_per_second=True)
    frames, _ = extractor.extract_frames(str(video), str(tmp_path / "f"), duration_seconds=4.0)
    for frame in frames:
        r, g, _ = pixel(Path(frame.path), 10, 10)
        expected_red = int(frame.timestamp) % 2 == 0
        assert (r > 200 and g < 60) if expected_red else (g > 200 and r < 60), (frame, r, g)


@requires_ffmpeg
def test_the_frame_cap_truncates_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_FRAMES_PER_VIDEO", "2")
    video = make_video(tmp_path / "a.mp4", seconds=4)
    frames, truncated = extractor.extract_frames(str(video), str(tmp_path / "f"), duration_seconds=4.0)
    assert len(frames) == 2 and truncated is True


@requires_ffmpeg
def test_frames_are_scaled_down_but_never_up(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAME_MAX_EDGE", "320")
    big = make_video(tmp_path / "big.mp4", seconds=1, size="1280x720", audio=False)
    frames, _ = extractor.extract_frames(str(big), str(tmp_path / "b"), duration_seconds=1.0)
    assert (frames[0].width, frames[0].height) == (320, 180)
    small = make_video(tmp_path / "small.mp4", seconds=1, size="160x90", audio=False)
    frames, _ = extractor.extract_frames(str(small), str(tmp_path / "s"), duration_seconds=1.0)
    assert (frames[0].width, frames[0].height) == (160, 90)


@requires_ffmpeg
def test_the_evidence_region_survives_extraction(tmp_path):
    """The scripted red box lands where FIXTURE_BOX says, in frame pixels."""
    from analysis_provider import FIXTURE_BOX

    video = make_video(tmp_path / "a.mp4", seconds=1)
    frame = extractor.extract_frames(str(video), str(tmp_path / "f"), duration_seconds=1.0)[0][0]
    ymin, xmin, ymax, xmax = FIXTURE_BOX
    cx = int((xmin + xmax) / 2 / 1000 * frame.width)
    cy = int((ymin + ymax) / 2 / 1000 * frame.height)
    r, g, b = pixel(Path(frame.path), cx, cy)
    assert r > 200 and g < 60 and b < 60


@requires_ffmpeg
def test_a_corrupt_clip_produces_no_frames(tmp_path):
    corrupt = make_corrupt(tmp_path / "bad.mp4", make_video(tmp_path / "a.mp4", seconds=2))
    with pytest.raises(ExtractionError):
        extractor.extract_frames(str(corrupt), str(tmp_path / "f"), duration_seconds=2.0)
    assert not list((tmp_path / "f").glob("frame_*.jpg"))


# ---------------------------------------------------------------------------
# the supervisor: deadline, stop signal, no pipe deadlock (defect D-6)
# ---------------------------------------------------------------------------

PY = sys.executable


def test_a_hung_process_is_killed_at_the_deadline():
    started = time.monotonic()
    with pytest.raises(ExtractionError, match="too long"):
        extractor._run_supervised([PY, "-c", "import time; time.sleep(60)"],
                                  timeout=1, should_stop=None, stderr_path=None)
    assert time.monotonic() - started < 10


def test_a_stop_signal_kills_the_process_promptly():
    """Cancellation and a lost lease must actually stop FFmpeg, not merely
    stop waiting for it."""
    calls = {"n": 0}

    def stop():
        calls["n"] += 1
        return calls["n"] > 3

    started = time.monotonic()
    with pytest.raises(ExtractionStopped):
        extractor._run_supervised([PY, "-c", "import time; time.sleep(60)"],
                                  timeout=60, should_stop=stop, stderr_path=None)
    assert time.monotonic() - started < 10


def test_the_killed_process_is_reaped_not_left_running(monkeypatch):
    seen = {}
    real_popen = subprocess.Popen

    def spy(*args, **kwargs):
        seen["process"] = real_popen(*args, **kwargs)
        return seen["process"]

    monkeypatch.setattr(subprocess, "Popen", spy)
    with pytest.raises(ExtractionError):
        extractor._run_supervised([PY, "-c", "import time; time.sleep(60)"],
                                  timeout=1, should_stop=None, stderr_path=None)
    assert seen["process"].poll() is not None


def test_a_flood_of_diagnostics_cannot_deadlock_the_run(tmp_path):
    """The old extractor piped stderr and never read it: a child that writes
    more than the OS pipe buffer (64 KiB on Linux, often 4 KiB on Windows)
    blocks forever. Diagnostics now go to a file, so 8 MiB is harmless."""
    script = "import sys; sys.stderr.write('x' * (8 * 1024 * 1024)); sys.stderr.flush()"
    started = time.monotonic()
    code, _ = extractor._run_supervised([PY, "-c", script], timeout=30,
                                        should_stop=None, stderr_path=tmp_path / "err.log")
    assert code == 0
    assert (tmp_path / "err.log").stat().st_size >= 8 * 1024 * 1024
    assert time.monotonic() - started < 30


def test_the_old_piped_pattern_really_did_block(tmp_path):
    """Evidence that the risk was real: the same child behind an undrained
    stderr pipe does not finish."""
    script = "import sys; sys.stderr.write('x' * (8 * 1024 * 1024)); sys.stderr.flush()"
    process = subprocess.Popen([PY, "-c", script], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(timeout=3)
    finally:
        process.kill()
        process.communicate()


def test_a_missing_binary_is_a_clear_permanent_error(monkeypatch):
    with pytest.raises(ExtractionError, match="FFmpeg not found") as info:
        extractor._run_supervised(["definitely-not-ffprobe-x"], timeout=5,
                                  should_stop=None, stderr_path=None)
    assert info.value.retryable is False


def test_probe_has_a_time_limit(monkeypatch):
    """ffprobe used to run with no limit at all."""
    seen = {}

    def fake(command, *, timeout, should_stop, stderr_path, capture_stdout=False):
        seen["timeout"] = timeout
        raise ExtractionError("Video processing took too long and was stopped.")

    monkeypatch.setattr(extractor, "_run_supervised", fake)
    monkeypatch.setenv("FFPROBE_TIMEOUT_SECONDS", "7")
    with pytest.raises(ExtractionError):
        extractor.probe_media("whatever.mp4")
    assert seen["timeout"] == 7


@requires_ffmpeg
def test_variable_frame_rate_input_is_sampled_at_the_right_instants(tmp_path):
    """A VFR source (dense frames for 2s, then one frame in five) must still
    yield frame n == second n, by content, not by frame count."""
    import subprocess

    from media import FFMPEG

    cfr = make_video(tmp_path / "cfr.mp4", seconds=4, audio=False, color_per_second=True)
    vfr = tmp_path / "vfr.mp4"
    subprocess.run(
        [FFMPEG, "-v", "error", "-y", "-i", str(cfr),
         "-vf", "select='if(lt(t,2)+gte(t,3.8),1,not(mod(n,5)))'", "-fps_mode", "vfr",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(vfr)],
        check=True, timeout=120,
    )
    info = extractor.probe_media(str(vfr))
    assert info.duration_seconds == pytest.approx(4.0, abs=0.2)
    frames, _ = extractor.extract_frames(str(vfr), str(tmp_path / "f"), duration_seconds=info.duration_seconds)
    assert [f.timestamp for f in frames][:4] == [0.0, 1.0, 2.0, 3.0]
    for frame in frames[:4]:
        r, g, _ = pixel(Path(frame.path), 10, 10)
        expected_red = int(frame.timestamp) % 2 == 0
        assert (r > 200 and g < 60) if expected_red else (g > 200 and r < 60), (frame, r, g)


@requires_ffmpeg
def test_a_sample_is_the_picture_at_its_label_not_half_a_second_later(tmp_path):
    """Found on a real advert: FFmpeg's default rounding returned the frame at
    n + 0.46 s, so evidence, corrections and verification disagreed with the
    video. Here something visible only from 1.25 s must not show at t=1."""
    import subprocess

    from media import FFMPEG

    clip = tmp_path / "late.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:size=320x180:rate=24:duration=4",
                    "-vf", "drawbox=c=red:t=fill:enable='gte(t,1.25)*lt(t,3)'", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(clip)], check=True, timeout=60)
    frames, _ = extractor.extract_frames(str(clip), str(tmp_path / "f"), duration_seconds=4.0)
    assert [f.timestamp for f in frames] == [0.0, 1.0, 2.0, 3.0]
    assert [pixel(Path(f.path), 9, 9)[0] > 150 for f in frames] == [False, False, True, False]


@requires_ffmpeg
def test_scene_cuts_are_measured_at_the_exact_frame(tmp_path):
    video = make_video(tmp_path / "c.mp4", seconds=4, audio=False, color_per_second=True)
    assert extractor.scene_cuts(str(video), timeout=60) == pytest.approx([1.0, 2.0, 3.0], abs=0.01)
