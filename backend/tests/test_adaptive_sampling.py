"""Adaptive sampling and audio activity (upgrade Phase 7), measured on an
annotated synthetic clip with real FFmpeg. Ground truth: one red event from
1.3 s to 1.7 s; audio audible for the first 2 s only."""

from __future__ import annotations

import pytest

import config
import extractor
from media import FLASH_END, FLASH_START, make_flash_clip, pixel

pytestmark = pytest.mark.requires_ffmpeg


@pytest.fixture(scope="module")
def flash(tmp_path_factory):
    from media import ffmpeg_or_skip

    ffmpeg_or_skip()
    return make_flash_clip(tmp_path_factory.mktemp("media") / "flash.mp4")


def _extract(flash, tmp_path, monkeypatch, profile):
    monkeypatch.setenv("FRAME_SAMPLING_PROFILE", profile)
    config.reset_settings_cache()
    return extractor.extract_frames(str(flash), str(tmp_path / profile), duration_seconds=4.0)[0]


def _sees_event(frames):
    return [f for f in frames if FLASH_START <= f.timestamp <= FLASH_END
            and pixel(f.path, 320, 180)[0] > 200 and pixel(f.path, 320, 180)[1] < 80]


def test_fixed_sampling_misses_the_brief_event_and_adaptive_catches_it(flash, tmp_path, monkeypatch):
    fixed = _extract(flash, tmp_path, monkeypatch, "fixed")
    adaptive = _extract(flash, tmp_path, monkeypatch, "adaptive")
    assert [f.timestamp for f in fixed] == [0.0, 1.0, 2.0, 3.0]
    assert _sees_event(fixed) == []                     # the documented 1 fps blind spot
    caught = _sees_event(adaptive)
    assert caught and all(f.reason == "scene" for f in caught)
    # The cost of the catch, measured: the extra frames are the scene changes only.
    extra = len(adaptive) - len(fixed)
    assert 1 <= extra <= 3
    assert [f.frame_number for f in adaptive] == list(range(len(adaptive)))
    assert [f.timestamp for f in adaptive] == sorted(f.timestamp for f in adaptive)


def test_coverage_reports_counts_by_reason_and_the_largest_gap(flash, tmp_path, monkeypatch):
    fixed = _extract(flash, tmp_path, monkeypatch, "fixed")
    adaptive = _extract(flash, tmp_path, monkeypatch, "adaptive")
    assert extractor.coverage(fixed, 4.0) == {"fixed": 4, "scene": 0, "text": 0, "max_gap_seconds": 1.0}
    cov = extractor.coverage(adaptive, 4.0)
    assert cov["fixed"] == 4 and cov["scene"] >= 1 and cov["max_gap_seconds"] <= 1.0


def test_scene_frames_never_duplicate_a_nearby_sample():
    f = lambda t, r: extractor.ExtractedFrame(0, t, f"{t}.jpg", 1, 1, r)
    merged = extractor.merge_samples([f(0.0, "fixed"), f(1.0, "fixed")],
                                     [f(0.1, "scene"), f(0.6, "scene"), f(1.2, "scene")], fps=1)
    assert [(m.timestamp, m.reason) for m in merged] == [
        (0.0, "fixed"), (0.6, "scene"), (1.0, "fixed")]


def test_the_scene_budget_bounds_the_extra_frames(flash, tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_SCENE_FRAMES", "0")
    assert len(_extract(flash, tmp_path, monkeypatch, "adaptive")) == 4


def test_audio_activity_measures_sound_and_silence_not_content(flash):
    activity = extractor.audio_activity(str(flash), duration=4.0, timeout=60)
    assert len(activity["silent_segments"]) == 1
    start, end = activity["silent_segments"][0]
    assert 1.9 <= start <= 2.2 and end == pytest.approx(4.0, abs=0.1)
    assert activity["audible_seconds"] == pytest.approx(2.0, abs=0.25)
    assert "silencedetect" in activity["method"]


def test_an_invalid_profile_fails_configuration(monkeypatch):
    monkeypatch.setenv("FRAME_SAMPLING_PROFILE", "everything")
    with pytest.raises(config.ConfigurationError):
        config.load_sampling_profile()



def test_a_clip_without_scene_changes_adds_nothing_and_is_not_an_error(tmp_path, monkeypatch, caplog):
    import logging

    from media import make_video

    clip = make_video(tmp_path / "steady.mp4", seconds=3, audio=False, color_per_second=False)
    caplog.set_level(logging.WARNING)
    frames = _extract(clip, tmp_path, monkeypatch, "adaptive")
    assert all(f.reason == "fixed" for f in frames)
    assert "Scene detection unusable" not in caplog.text


def test_an_adaptive_analysis_publishes_coverage_audio_and_scene_findings(tmp_path, monkeypatch, fake_db, fake_s3):
    """End to end through the pipeline: the scene frame is analysed like any
    other, its reason is recorded, and the result states what was covered."""
    import anyio
    from fastapi.testclient import TestClient

    import app as app_module
    import frame_store
    import pipeline
    import video_repo
    from analysis_provider import FixtureProvider
    from conftest import seed_finalized_video, session_headers

    monkeypatch.setenv("FRAME_SAMPLING_PROFILE", "adaptive")
    monkeypatch.setattr(pipeline, "MONITOR_INTERVAL_SECONDS", 0.02)
    config.reset_settings_cache()
    clip = make_flash_clip(tmp_path / "flash.mp4").read_bytes()
    vid = seed_finalized_video("alice", data=clip)["video_id"]
    anyio.run(pipeline.submit, vid)
    result = anyio.run(lambda: pipeline.run_job_async(vid, provider=FixtureProvider("clean", 0)))
    assert result["state"] == "completed"
    record = anyio.run(video_repo.get_video, vid)
    rows = anyio.run(frame_store.attempt_frames, vid, record["published_attempt"])
    assert {r["sample_reason"] for r in rows} == {"fixed", "scene"}
    alice = session_headers(fake_db, "alice")
    view = TestClient(app_module.app).get(f"/videos/{vid}", headers=alice).json()["result"]
    assert view["sampling"]["profile"] == "adaptive" and view["sampling"]["scene"] >= 1
    assert any(s["reason"] == "scene" and FLASH_START <= s["timestamp"] <= FLASH_END
               for s in view["sampling"]["samples"])
    assert view["audio"]["audible_seconds"] == pytest.approx(2.0, abs=0.25)


def test_the_profile_is_part_of_the_reuse_identity():
    import pipeline
    from analysis_provider import FixtureProvider

    common = dict(record={"s3_etag": "e"}, source_sha256="s", frame_sha256="f", frame_number=1,
                  timestamp=0.0, provider=FixtureProvider("standard", 0))
    import os

    os.environ["FRAME_SAMPLING_PROFILE"] = "fixed"
    a = pipeline.frame_fingerprint(**common)
    os.environ["FRAME_SAMPLING_PROFILE"] = "adaptive"
    b = pipeline.frame_fingerprint(**common)
    c = pipeline.frame_fingerprint(**common, sample_reason="scene")
    del os.environ["FRAME_SAMPLING_PROFILE"]
    assert len({a, b, c}) == 3


def _probe(flash, tmp_path, monkeypatch, *, always=False, **env):
    """Text recognition stands in for the real engine: the red event "says"
    the listed claim, so the test measures sampling, not OCR quality."""
    import media_text
    import pipeline

    for name, value in env.items():
        monkeypatch.setenv(name, value)
    reads = []

    def recognize(data):
        path = tmp_path / "one.jpg"
        path.write_bytes(data)
        r, g, _b = pixel(path, 320, 180)
        reads.append(1)
        return [{"text": "Clinically proven", "box": [100, 100, 200, 800]}] if always or (
            r > 200 and g < 80) else []

    monkeypatch.setattr(media_text, "recognize_text", recognize)
    fixed = _extract(flash, tmp_path, monkeypatch, "fixed")
    frames, info = pipeline.add_brief_text(str(flash), fixed, ["Clinically proven"],
                                           tmp_path / "probes", duration=4.0)
    return frames, info, reads


def test_listed_text_between_samples_adds_the_frame_that_shows_it(flash, tmp_path, monkeypatch):
    frames, info, reads = _probe(flash, tmp_path, monkeypatch)
    added = [f for f in frames if f.reason == "text"]
    assert added and all(FLASH_START <= f.timestamp <= FLASH_END for f in added)
    assert [f.frame_number for f in frames] == list(range(len(frames)))
    assert [f.timestamp for f in frames if f.reason == "fixed"] == [0.0, 1.0, 2.0, 3.0]
    assert info == {"fps": 4, "complete": True}
    # 16 pictures were looked at; one that did not change is read once.
    assert len(reads) < 16


def test_text_the_samples_already_show_adds_no_model_call(flash, tmp_path, monkeypatch):
    frames, _info, _reads = _probe(flash, tmp_path, monkeypatch, always=True)
    assert [f.reason for f in frames] == ["fixed"] * 4


def test_the_look_between_samples_is_bounded_and_says_so(flash, tmp_path, monkeypatch):
    frames, info, _reads = _probe(flash, tmp_path, monkeypatch, MAX_FRAMES_PER_VIDEO="4")
    assert len(frames) == 4 and info["complete"] is False


def test_an_invalid_probe_rate_fails_configuration(monkeypatch):
    monkeypatch.setenv("TEXT_PROBE_FPS", "50")
    with pytest.raises(config.ConfigurationError):
        config.load_text_probe_fps()
