"""Automatic region tracking for corrections (ADR 0025).

Synthetic clips with a KNOWN trajectory (tests/frames.moving_clip), so the
track is scored against ground truth; then real FFmpeg builds a moving mask
and the pixels are checked along the path. In-memory MongoDB/S3."""

from __future__ import annotations

import subprocess

import anyio
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app as app_module
import config
import pipeline
import reconstruction
import remediation_executor
import tracking
import video_repo
from analysis_provider import FixtureProvider
from conftest import seed_finalized_video, session_headers
from frames import iou, moving_clip
from media import FFMPEG

pytestmark = pytest.mark.requires_ffmpeg


def _mean_iou(track, truth):
    scores = [iou(p.box, truth(p.t)) for p in track.points if truth(p.t)]
    return sum(scores) / len(scores), min(scores)


def test_a_moving_object_is_followed_through_the_whole_window(tmp_path):
    truth = moving_clip(tmp_path / "m.mp4")
    track = tracking.track(str(tmp_path / "m.mp4"), truth(1.0), 1.0, 0.0, 3.9)
    mean, worst = _mean_iou(track, truth)
    assert mean >= 0.9 and worst >= 0.8, (mean, worst)
    assert track.covers(0.0, 3.9) and track.stopped_before is None and track.stopped_after is None
    assert all(0.0 <= p.confidence <= 1.0 for p in track.points)
    assert len(track.points) <= 3.9 / tracking.SAMPLE_INTERVAL + 2


def test_a_scene_cut_stops_the_track_instead_of_guessing(tmp_path):
    truth = moving_clip(tmp_path / "c.mp4", cut_at=2.6)
    track = tracking.track(str(tmp_path / "c.mp4"), truth(1.0), 1.0, 0.0, 3.9)
    assert track.stopped_after == "scene_cut"
    assert 2.4 <= track.end_t < 2.6
    assert not track.covers(0.0, 3.9)
    assert _mean_iou(track, truth)[0] >= 0.9


def test_an_object_that_leaves_the_frame_is_reported_lost(tmp_path):
    truth = moving_clip(tmp_path / "f.mp4", speed=(450.0, 0.0))
    track = tracking.track(str(tmp_path / "f.mp4"), truth(0.5), 0.5, 0.0, 3.9)
    assert track.stopped_after == "lost"
    assert track.end_t < 3.0                 # it is gone from the frame by about 2.4 s
    assert not track.covers(0.0, 3.9)


def test_backward_tracking_reaches_the_window_start(tmp_path):
    truth = moving_clip(tmp_path / "b.mp4")
    track = tracking.track(str(tmp_path / "b.mp4"), truth(3.0), 3.0, 1.0, 3.5)
    assert track.start_t <= 1.05 and track.end_t >= 3.4
    assert _mean_iou(track, truth)[0] >= 0.9


def test_an_unreadable_file_is_a_safe_error(tmp_path):
    bad = tmp_path / "x.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(tracking.TrackingError):
        tracking.track(str(bad), [100, 100, 300, 300], 0.5, 0.0, 1.0)


def test_the_ffmpeg_path_interpolates_and_stays_inside_the_frame():
    points = [{"t": 0.0, "box": [100, 100, 300, 300]}, {"t": 1.0, "box": [100, 500, 300, 700]},
              {"t": 2.0, "box": [100, 900, 300, 1000]}]
    x_expr, y_expr, w, h = tracking.path_expressions(points, 1000, 1000)
    assert (w, h) == (200, 200)

    def at(expr, t):
        return eval(expr.replace("if(", "_if(").replace("lt(", "_lt("),  # noqa: S307 - test-only
                    {"_if": lambda c, a, b: a if c else b, "_lt": lambda a, b: a < b, "t": t})

    assert at(x_expr, 0.0) == pytest.approx(100) and at(x_expr, 0.5) == pytest.approx(300)
    assert at(x_expr, 2.0) <= 800            # clamped so the region stays in frame
    assert at(y_expr, 1.5) == pytest.approx(100)
    many = [{"t": i / 100, "box": [0, 0, 100, 100]} for i in range(500)]
    assert len(tracking.keyframes(many)) <= tracking.MAX_KEYFRAMES


def _frame(path, t):
    raw = subprocess.run([FFMPEG, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True, timeout=30).stdout
    return np.frombuffer(raw, np.uint8).reshape(720, 1280, 3)


def _centre(box):
    return int((box[0] + box[2]) / 2 * 0.72), int((box[1] + box[3]) / 2 * 1.28)


def test_a_tracked_mask_moves_with_the_object(tmp_path):
    truth = moving_clip(tmp_path / "s.mp4", speed=(200.0, 0.0))
    track = tracking.track(str(tmp_path / "s.mp4"), truth(0.5), 0.5, 0.5, 2.5).as_dict()
    result = reconstruction.reconstruct(
        source_path=str(tmp_path / "s.mp4"), asset_path=None, bounding_box=truth(0.5),
        timestamp_seconds=0.5, output_path=str(tmp_path / "o.mp4"), method="mask",
        window=(0.5, 2.5), track=track["points"])
    assert result.method == "solid_mask+tracked"
    early, late = _frame(tmp_path / "o.mp4", 0.8), _frame(tmp_path / "o.mp4", 2.2)
    source_late = _frame(tmp_path / "s.mp4", 2.2)
    y, x = _centre(truth(2.2))
    assert late[y, x].max() < 30                        # concealed where the object now is
    y0, x0 = _centre(truth(0.8))
    assert early[y0, x0].max() < 30
    # Where the object WAS at 0.8 s is no longer masked at 2.2 s.
    assert np.abs(late[y0, x0].astype(int) - source_late[y0, x0].astype(int)).max() < 40
    after = _frame(tmp_path / "o.mp4", 3.2)
    y3, x3 = _centre(truth(3.2))
    assert after[y3, x3].max() > 30                     # outside the window: untouched


def test_reconstruction_refuses_a_track_that_does_not_cover_the_window(tmp_path):
    truth = moving_clip(tmp_path / "c.mp4", cut_at=2.0)
    track = tracking.track(str(tmp_path / "c.mp4"), truth(1.0), 1.0, 0.5, 3.0).as_dict()
    with pytest.raises(reconstruction.UnsafeRegion, match="does not cover"):
        reconstruction.reconstruct(
            source_path=str(tmp_path / "c.mp4"), asset_path=None, bounding_box=truth(1.0),
            timestamp_seconds=1.0, output_path=str(tmp_path / "o.mp4"), method="blur",
            window=(0.5, 3.0), track=track["points"])
    assert not (tmp_path / "o.mp4").exists()


# --- through the routes: edit -> approve -> build ---------------------------------

@pytest.fixture
def client(fake_db, fake_s3, monkeypatch):
    monkeypatch.setenv("JOB_EXECUTION_MODE", "worker")
    monkeypatch.setenv("REMEDIATION_MIN_CONFIDENCE", "0.5")
    monkeypatch.setattr(pipeline, "MONITOR_INTERVAL_SECONDS", 0.02)
    config.reset_settings_cache()
    yield TestClient(app_module.app, raise_server_exceptions=False)
    config.reset_settings_cache()


def _proposal(client, alice, data):
    vid = seed_finalized_video("alice", data=data)["video_id"]
    anyio.run(pipeline.submit, vid)
    anyio.run(lambda: pipeline.run_job_async(vid, provider=FixtureProvider("standard", 0)))
    r = client.post("/remediations", json={"video_id": vid, "frame_number": 1, "detection_index": 0},
                    headers=alice)
    assert r.status_code == 201, r.text
    return vid, r.json()


def test_a_tracked_edit_is_frozen_for_approval_and_built(client, fake_db, tmp_path):
    alice = session_headers(fake_db, "alice")
    truth = moving_clip(tmp_path / "s.mp4", speed=(200.0, 0.0))
    vid, proposal = _proposal(client, alice, (tmp_path / "s.mp4").read_bytes())
    anchor = proposal["finding"]["timestamp_seconds"]
    body = {"revision": 0, "method": "mask", "bounding_box": truth(anchor),
            "start_seconds": max(0.0, anchor - 0.5), "end_seconds": anchor + 1.5, "motion": "tracked"}
    edited = client.patch(f"/remediations/{proposal['remediation_id']}/edit", json=body, headers=alice)
    assert edited.status_code == 200, edited.text
    edit = edited.json()["edit"]
    assert edit["motion"] == "tracked" and edit["track_covers_window"] is True
    assert edit["track"]["engine"].startswith("median-flow") and edit["track"]["points"]
    rid = proposal["remediation_id"]
    assert client.post(f"/remediations/{rid}/approve", json={"edit_revision": 1},
                       headers=alice).status_code == 200
    assert client.post(f"/remediations/{rid}/execute", headers=alice).status_code in (200, 202)
    record = anyio.run(lambda: remediation_executor.execute(rid, "alice"))
    assert record["state"] in ("applied", "verifying"), record
    assert record["reconstruction"]["method"] == "solid_mask+tracked"


@pytest.mark.parametrize("frame", [0, 1, 3])
def test_the_offered_correction_covers_a_moving_item_from_any_sighting(client, fake_db, tmp_path, frame):
    alice = session_headers(fake_db, "alice")
    truth = moving_clip(tmp_path / "s.mp4", speed=(150.0, 0.0))
    vid, _ = _proposal(client, alice, (tmp_path / "s.mp4").read_bytes())
    rows = sorted((d for d in fake_db["analysis_frames"].docs if d["video_id"] == vid), key=lambda d: d["frame_number"])
    found = next(d["detections"][0] for d in rows if d.get("detections"))
    for row in rows:                      # the item is seen in every frame, a little larger near the middle
        y1, x1, y2, x2 = truth(float(row["timestamp"]))
        grow = 12 if row["frame_number"] == 2 else 0
        row["detections"] = [{**found, "bounding_box": [y1 - grow, x1 - grow, y2 + grow, x2 + grow]}]
    fake_db["remediations"].docs.clear()
    made = client.post("/remediations", json={"video_id": vid, "frame_number": frame, "detection_index": 0},
                       headers=alice).json()
    fix = made["suggested"]
    assert fix["motion"] == "tracked" and fix["start_seconds"] == 0.0
    edit = client.patch(f"/remediations/{made['remediation_id']}/edit", headers=alice,
                        json={"revision": 0, "method": "mask", **fix}).json()["edit"]
    assert edit["track_covers_window"] is True and edit["track"]["anchor_t"] == pytest.approx(frame, abs=0.05)
    for point in edit["track"]["points"]:
        want, got = truth(point["t"]), point["box"]
        assert got[1] <= want[1] + 12 and got[3] >= want[3] - 12, (frame, point["t"], want, got)


def test_an_incomplete_track_cannot_be_built(client, fake_db, tmp_path):
    alice = session_headers(fake_db, "alice")
    truth = moving_clip(tmp_path / "c.mp4", cut_at=2.0)
    vid, proposal = _proposal(client, alice, (tmp_path / "c.mp4").read_bytes())
    rid = proposal["remediation_id"]
    anchor = proposal["finding"]["timestamp_seconds"]
    body = {"revision": 0, "method": "mask", "bounding_box": truth(min(anchor, 1.5)),
            "start_seconds": 0.0, "end_seconds": 3.5, "motion": "tracked"}
    edit = client.patch(f"/remediations/{rid}/edit", json=body, headers=alice).json()["edit"]
    assert edit["track_covers_window"] is False and edit["track"]["stopped_after"] == "scene_cut"
    client.post(f"/remediations/{rid}/approve", json={"edit_revision": 1}, headers=alice)
    refused = client.post(f"/remediations/{rid}/execute", headers=alice)
    assert refused.status_code == 409 and "Tracking did not hold" in refused.json()["detail"]
    assert anyio.run(video_repo.get_video, vid)["status"] == "completed"


def test_a_tracked_blur_follows_the_object(tmp_path):
    truth = moving_clip(tmp_path / "s.mp4", speed=(200.0, 0.0))
    track = tracking.track(str(tmp_path / "s.mp4"), truth(0.5), 0.5, 0.5, 2.5).as_dict()
    reconstruction.reconstruct(
        source_path=str(tmp_path / "s.mp4"), asset_path=None, bounding_box=truth(0.5),
        timestamp_seconds=0.5, output_path=str(tmp_path / "o.mp4"), method="blur",
        window=(0.5, 2.5), track=track["points"])

    def variance(path, t):
        ymin, xmin, ymax, xmax = truth(t)
        # Luma: box blur here is luma-only, so colour variance would mislead.
        gray = _frame(path, t).astype(float) @ [0.299, 0.587, 0.114]
        return float(gray[int(ymin * 0.72) + 20:int(ymax * 0.72) - 20,
                          int(xmin * 1.28) + 20:int(xmax * 1.28) - 20].var())

    for t in (0.8, 2.2):
        assert variance(tmp_path / "o.mp4", t) < variance(tmp_path / "s.mp4", t) / 3, t
