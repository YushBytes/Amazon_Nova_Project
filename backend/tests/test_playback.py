"""Browser-compatible playback copies (ADR 0027). Real FFmpeg; in-memory
MongoDB and S3."""

from __future__ import annotations

import subprocess

import anyio
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app as app_module
import config
import extractor
import pipeline
import playback
from analysis_provider import FixtureProvider
from conftest import seed_finalized_video
from media import FFMPEG, ffmpeg_or_skip, make_video

H264 = {"codec": "h264", "audio_codec": "aac", "pix_fmt": "yuv420p"}


@pytest.mark.parametrize("ext, media, playable", [
    ("mp4", H264, True),
    ("mp4", {**H264, "audio_codec": None}, True),
    ("webm", {"codec": "vp9", "audio_codec": "opus", "pix_fmt": "yuv420p"}, True),
    ("mp4", {**H264, "codec": "mpeg4"}, False),          # MPEG-4 Part 2
    ("mp4", {**H264, "codec": "hevc"}, False),
    ("mp4", {**H264, "pix_fmt": "yuv420p10le"}, False),   # 10-bit H.264
    ("mp4", {**H264, "audio_codec": "pcm_s16le"}, False),
    ("mov", H264, False),
    ("mkv", H264, False),
    ("avi", {**H264, "codec": "mpeg4"}, False),
    ("webm", {"codec": "h264", "audio_codec": None, "pix_fmt": "yuv420p"}, False),
])
def test_the_compatibility_rule(ext, media, playable):
    assert (playback.incompatibility(ext, media) is None) is playable


def _mpeg4_clip(path, seconds=3):
    ffmpeg_or_skip()
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size=320x240:rate=25:duration={seconds}", "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={seconds}", "-c:v", "mpeg4", "-q:v", "3",
                    "-c:a", "mp3", "-shortest", str(path)], check=True, timeout=60)
    return path


def _frame(path, t):
    raw = subprocess.run([FFMPEG, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True,
                         capture_output=True, timeout=30).stdout
    return np.frombuffer(raw, np.uint8).astype(float)


@pytest.mark.requires_ffmpeg
def test_a_copy_keeps_time_audio_and_picture(tmp_path):
    source = _mpeg4_clip(tmp_path / "in.mp4")
    info = extractor.probe_media(str(source))
    assert info.codec == "mpeg4" and info.audio_codec == "mp3"
    assert playback.incompatibility("mp4", info.as_fields())
    playback.transcode(str(source), str(tmp_path / "out.mp4"), has_audio=True, timeout=60)
    fields = playback.verify(str(tmp_path / "out.mp4"), info.duration_seconds, has_audio=True)
    assert fields["codec"] == "h264" and fields["pix_fmt"] == "yuv420p"
    assert abs(fields["duration_seconds"] - info.duration_seconds) <= playback.DURATION_TOLERANCE
    for t in (0.5, 1.5, 2.5):      # testsrc's counter moves every frame: same instant, same picture
        assert np.abs(_frame(source, t) - _frame(tmp_path / "out.mp4", t)).mean() < 8, t


@pytest.mark.requires_ffmpeg
def test_a_failed_transcode_leaves_nothing(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"\x00\x00\x00\x18ftypmp42 not really a video")
    with pytest.raises(subprocess.CalledProcessError):
        playback.transcode(str(bad), str(tmp_path / "out.mp4"), has_audio=False, timeout=30)
    assert not (tmp_path / "out.mp4").exists()


@pytest.fixture
def client(fake_db, fake_s3, monkeypatch):
    monkeypatch.setenv("JOB_EXECUTION_MODE", "worker")
    monkeypatch.setattr(pipeline, "MONITOR_INTERVAL_SECONDS", 0.02)
    config.reset_settings_cache()
    yield TestClient(app_module.app, raise_server_exceptions=False)
    config.reset_settings_cache()


def _analyse(seeded):
    vid = seeded["video_id"]
    anyio.run(pipeline.submit, vid)
    result = anyio.run(lambda: pipeline.run_job_async(vid, provider=FixtureProvider("standard", 0)))
    assert result["state"] == "completed", result
    return vid


@pytest.mark.requires_ffmpeg
def test_an_incompatible_upload_is_played_from_a_verified_copy(client, fake_db, fake_s3, tmp_path):
    original = _mpeg4_clip(tmp_path / "in.mp4").read_bytes()
    seeded = seed_finalized_video("alice", filename="clip.mp4", data=original)
    vid = _analyse(seeded)
    record = fake_db["videos"].docs[0]
    copy = record["playback"]
    assert copy["status"] == "derivative" and copy["s3_key"] == f"sources/{vid}/playback.mp4"
    assert "mpeg4" in copy["reason"]
    assert fake_s3.objects[(record["s3_bucket"], record["s3_key"])] == original  # untouched
    whole = client.get(seeded["video_url"])
    assert whole.status_code == 200 and whole.headers["content-type"] == "video/mp4"
    assert whole.content == fake_s3.objects[(copy["s3_bucket"], copy["s3_key"])]
    part = client.get(seeded["video_url"], headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100
    # The analysis timeline is the original's: frames sampled at the same times.
    assert record["media"]["codec"] == "mpeg4"


@pytest.mark.requires_ffmpeg
def test_a_compatible_upload_is_never_transcoded(client, fake_db, fake_s3, tmp_path):
    data = make_video(tmp_path / "ok.mp4", seconds=2).read_bytes()
    seeded = seed_finalized_video("alice", filename="clip.mp4", data=data)
    _analyse(seeded)
    record = fake_db["videos"].docs[0]
    assert "playback" not in record
    assert not any(k[1].endswith("playback.mp4") for k in fake_s3.objects)
    assert client.get(seeded["video_url"]).content == data
