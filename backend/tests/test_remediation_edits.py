"""Owner-corrected remediation: edits, revision-bound approval, blur and mask
builds, and the before/after preview (upgrade Phase 8). Real FFmpeg; the
analysis is the scripted provider over a real clip; in-memory MongoDB/S3."""

from __future__ import annotations

import subprocess
from pathlib import Path

import anyio
import pytest
from fastapi.testclient import TestClient

import app as app_module
import config
import pipeline
import reconstruction
import remediation_executor
import remediation_repo
import video_repo
from analysis_provider import FIXTURE_BOX, FixtureProvider
from conftest import seed_finalized_video, session_headers
from media import FFMPEG, make_video, pixel

pytestmark = pytest.mark.requires_ffmpeg


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("JOB_EXECUTION_MODE", "worker")
    monkeypatch.setenv("REMEDIATION_MIN_CONFIDENCE", "0.5")
    monkeypatch.setattr(pipeline, "MONITOR_INTERVAL_SECONDS", 0.02)
    config.reset_settings_cache()
    yield
    config.reset_settings_cache()


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    from media import ffmpeg_or_skip

    ffmpeg_or_skip()
    return make_video(tmp_path_factory.mktemp("media") / "clip.mp4", seconds=4).read_bytes()


@pytest.fixture
def client(fake_db, fake_s3):
    return TestClient(app_module.app, raise_server_exceptions=False)


@pytest.fixture
def alice(fake_db):
    return session_headers(fake_db, "alice")


def _analysed(clip):
    vid = seed_finalized_video("alice", data=clip)["video_id"]
    anyio.run(pipeline.submit, vid)
    assert anyio.run(lambda: pipeline.run_job_async(vid, provider=FixtureProvider("standard", 0)))["state"] == "completed"
    return vid


def _propose(client, alice, vid):
    r = client.post("/remediations", json={"video_id": vid, "frame_number": 1, "detection_index": 0},
                    headers=alice)
    assert r.status_code == 201, r.text
    return r.json()


def _edit(client, alice, rid, revision=0, **over):
    body = {"revision": revision, "method": "blur", "bounding_box": list(FIXTURE_BOX),
            "start_seconds": 0.5, "end_seconds": 2.5, **over}
    return client.patch(f"/remediations/{rid}/edit", json=body, headers=alice)


def test_an_edit_is_validated_and_versioned(clip, client, alice):
    vid = _analysed(clip)
    rid = _propose(client, alice, vid)["remediation_id"]
    for bad, message in (
        ({"bounding_box": [500, 500, 400, 600]}, "within 0-1000"),
        ({"bounding_box": [100, 100, 105, 600]}, "too small"),
        ({"start_seconds": 2, "end_seconds": 1}, "end after"),
        ({"start_seconds": 0, "end_seconds": 40, "motion": "tracked"}, "at most"),
        ({"start_seconds": 0, "end_seconds": 40}, "past the end"),
        ({"start_seconds": 1, "end_seconds": 9}, "past the end"),
    ):
        r = _edit(client, alice, rid, **bad)
        assert r.status_code == 422 and message in r.json()["detail"], (bad, r.text)
    assert _edit(client, alice, rid, method="sharpen").status_code == 422
    first = _edit(client, alice, rid)
    assert first.status_code == 200 and first.json()["edit_revision"] == 1
    assert first.json()["needs_asset"] is False
    stale = _edit(client, alice, rid, revision=0, method="mask")
    assert stale.status_code == 409


def test_approval_is_bound_to_the_exact_revision(clip, client, alice):
    vid = _analysed(clip)
    rid = _propose(client, alice, vid)["remediation_id"]
    _edit(client, alice, rid)
    unedited = client.post(f"/remediations/{rid}/approve", json={}, headers=alice)
    assert unedited.status_code == 409 and "edited after you loaded it" in unedited.json()["detail"]
    ok = client.post(f"/remediations/{rid}/approve", json={"edit_revision": 1}, headers=alice)
    assert ok.status_code == 200 and ok.json()["state"] == "approved"
    late_edit = _edit(client, alice, rid, revision=1, method="mask")
    assert late_edit.status_code == 409          # a decided proposal is frozen


def _variance_in_region(path: Path, t: float) -> float:
    """Pixel variance inside the FIXTURE_BOX region of the frame at t."""
    x, y = int(FIXTURE_BOX[1] / 1000 * 640), int(FIXTURE_BOX[0] / 1000 * 360)
    w, h = int((FIXTURE_BOX[3] - FIXTURE_BOX[1]) / 1000 * 640), int((FIXTURE_BOX[2] - FIXTURE_BOX[0]) / 1000 * 360)
    raw = subprocess.run([FFMPEG, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                          "-vf", f"format=gray,crop={w}:{h}:{x}:{y}", "-f", "rawvideo", "-"],
                         check=True, capture_output=True, timeout=30).stdout
    mean = sum(raw) / len(raw)
    return sum((v - mean) ** 2 for v in raw) / len(raw)


@pytest.mark.parametrize("method", ["mask", "blur"])
def test_an_approved_blur_or_mask_builds_a_new_video_without_an_image(clip, client, alice, fake_s3, method, tmp_path):
    vid = _analysed(clip)
    rid = _propose(client, alice, vid)["remediation_id"]
    # Owner correction: a region where the test pattern has detail, 0.5-2.5 s.
    box = [600, 100, 900, 400]
    _edit(client, alice, rid, method=method, bounding_box=box)
    client.post(f"/remediations/{rid}/approve", json={"edit_revision": 1}, headers=alice)
    source_before = {k: v for k, v in fake_s3.objects.items() if k[1].startswith(f"sources/{vid}")}
    r = client.post(f"/remediations/{rid}/execute", headers=alice)
    assert r.status_code in (200, 202), r.text
    record = anyio.run(lambda: remediation_executor.execute(rid, "alice"))
    assert record["state"] in ("applied", "verifying"), record
    out_vid = record["output_video_id"]
    out = anyio.run(video_repo.get_video, out_vid)
    data = fake_s3.objects[(out["s3_bucket"], out["s3_key"])]
    path = tmp_path / "out.mp4"
    path.write_bytes(data)
    # Pixels: inside the window the region is concealed; outside it, untouched.
    x, y = int(250 / 1000 * 640), int(750 / 1000 * 360)
    inside, outside = pixel_at(path, 1.5, x, y), pixel_at(path, 3.5, x, y)
    src = tmp_path / "src.mp4"
    src.write_bytes(clip)
    assert outside == pixel_at(src, 3.5, x, y) or _close(outside, pixel_at(src, 3.5, x, y))
    if method == "mask":
        assert max(inside) < 30
    else:
        assert _region_variance(path, 1.5, box) < _region_variance(src, 1.5, box) / 2
    # The source object is byte-identical and still under its own key.
    assert {k: v for k, v in fake_s3.objects.items() if k[1].startswith(f"sources/{vid}")} == source_before
    assert record["reconstruction"]["window_seconds"] == [0.5, 2.5]
    assert record["reconstruction"]["method"] == {"mask": "solid_mask", "blur": "box_blur"}[method]


def pixel_at(path: Path, t: float, x: int, y: int):
    out = subprocess.run([FFMPEG, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                          "-vf", f"format=rgb24,crop=1:1:{x}:{y}", "-f", "rawvideo", "-"],
                         check=True, capture_output=True, timeout=30).stdout
    return out[0], out[1], out[2]


def _close(a, b, tol=24):
    return all(abs(p - q) <= tol for p, q in zip(a, b))


def _region_variance(path: Path, t: float, box) -> float:
    ymin, xmin, ymax, xmax = box
    x, y = int(xmin / 1000 * 640), int(ymin / 1000 * 360)
    w, h = int((xmax - xmin) / 1000 * 640), int((ymax - ymin) / 1000 * 360)
    raw = subprocess.run([FFMPEG, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                          "-vf", f"format=gray,crop={w}:{h}:{x}:{y}", "-f", "rawvideo", "-"],
                         check=True, capture_output=True, timeout=30).stdout
    mean = sum(raw) / len(raw)
    return sum((v - mean) ** 2 for v in raw) / len(raw)


def test_an_overlay_cannot_be_built_from_an_approval_without_an_image(clip, client, alice):
    vid = _analysed(clip)
    rid = _propose(client, alice, vid)["remediation_id"]
    _edit(client, alice, rid, method="overlay")
    client.post(f"/remediations/{rid}/approve", json={"edit_revision": 1}, headers=alice)
    r = client.post(f"/remediations/{rid}/execute", headers=alice)
    assert r.status_code == 503 and "replacement image" in r.json()["detail"]
    from remediation_state import InvalidRemediationTransition

    with pytest.raises(InvalidRemediationTransition):
        anyio.run(lambda: remediation_repo.claim_for_execution(rid, "alice"))


def test_the_preview_applies_the_same_correction_to_the_analysed_frame(clip, client, alice):
    import base64

    vid = _analysed(clip)
    rid = _propose(client, alice, vid)["remediation_id"]
    r = client.post(f"/remediations/{rid}/preview",
                    json={"method": "mask", "bounding_box": list(FIXTURE_BOX)}, headers=alice)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["image"].startswith("data:image/jpeg;base64,")
    assert "does not inpaint" in body["note"] and "seamless" not in body["note"].lower()
    jpg = base64.b64decode(body["image"].split(",", 1)[1])
    assert jpg[:2] == b"\xff\xd8"
    overlay = client.post(f"/remediations/{rid}/preview",
                          json={"method": "overlay", "bounding_box": list(FIXTURE_BOX)}, headers=alice)
    assert overlay.status_code == 409
    mallory = session_headers(client.app and __import__("conftest")._CURRENT_FAKE_DB[0], "mallory")
    assert client.post(f"/remediations/{rid}/preview",
                       json={"method": "mask", "bounding_box": list(FIXTURE_BOX)},
                       headers=mallory).status_code == 404


def test_blur_radius_stays_valid_for_tiny_regions():
    assert reconstruction.blur_radius(reconstruction.PixelRegion(0, 0, 8, 8)) == 3
    assert reconstruction.blur_radius(reconstruction.PixelRegion(0, 0, 400, 300)) == 20
    # 4:2:0 chroma is half size, so its radius must be bounded separately.
    assert reconstruction.chroma_blur_radius(reconstruction.PixelRegion(0, 0, 218, 64)) == 15
    assert reconstruction.chroma_blur_radius(reconstruction.PixelRegion(0, 0, 400, 300)) == 20


def test_a_thin_region_blurs_with_the_real_binary(clip, tmp_path):
    """Regression (found in the browser): a 218x64 px region failed every build
    with 'Invalid chroma_param radius value 20'."""
    source = tmp_path / "source.mp4"
    source.write_bytes(clip)
    result = reconstruction.reconstruct(
        source_path=str(source), asset_path=None, bounding_box=[410, 530, 590, 870],
        timestamp_seconds=0.0, output_path=str(tmp_path / "out.mp4"), method="blur",
        window=(0.0, 4.0))
    assert (tmp_path / "out.mp4").stat().st_size > 0 and result is not None



def test_the_build_queue_never_offers_a_finished_record(clip, client, alice, fake_db):
    """Regression: a merged-dict query dropped the state filter, so a finished
    record with execution_requested=True crowded the queue."""
    vid = _analysed(clip)
    rid = _propose(client, alice, vid)["remediation_id"]
    _edit(client, alice, rid, method="mask")
    client.post(f"/remediations/{rid}/approve", json={"edit_revision": 1}, headers=alice)
    client.post(f"/remediations/{rid}/execute", headers=alice)
    queued = anyio.run(remediation_repo.find_claimable)
    assert [r["remediation_id"] for r in queued] == [rid]
    for d in fake_db["remediations"].docs:
        d["state"] = "verification_failed"           # finished, flag still set
    assert anyio.run(remediation_repo.find_claimable) == []
