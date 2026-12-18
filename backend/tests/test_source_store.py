"""Source storage: playback, key ownership, download bounds and legacy local
files. Carried over from the former test_pipeline_source_storage.py (whose
upload half belonged to the retired /upload-reel) onto upgrade Phase 3's
finalized-object model."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as app_module
import config
import source_store
from conftest import media_token_for, seed_finalized_video, session_headers


@pytest.fixture
def client(fake_db):
    return TestClient(app_module.app, raise_server_exceptions=False)


@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    target = (tmp_path / "uploads").resolve()
    target.mkdir()
    monkeypatch.setattr(app_module, "UPLOAD_DIR", target)
    return target


def _url(body):
    return body["video_url"].split("http://localhost:8000", 1)[1]


# ---------------------------------------------------------------------------
# playback
# ---------------------------------------------------------------------------

def test_playback_streams_the_finalized_object_to_its_owner(client, fake_db):
    body = seed_finalized_video("alice", data=b"the-video-bytes")
    response = client.get(_url(body))
    assert response.status_code == 200 and response.content == b"the-video-bytes"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-type"].startswith("video/mp4")


def test_playback_serves_the_recorded_type_not_a_guess(client, fake_db):
    body = seed_finalized_video("alice", filename="clip.webm", data=b"webm-bytes")
    assert client.get(_url(body)).headers["content-type"].startswith("video/webm")


def test_playback_supports_range_requests_so_seeking_works(client, fake_db):
    body = seed_finalized_video("alice", data=b"0123456789")
    response = client.get(_url(body), headers={"Range": "bytes=2-5"})
    assert response.status_code == 206 and response.content == b"2345"
    assert response.headers["content-range"] == "bytes 2-5/10"


def test_playback_denies_a_token_for_another_video_and_another_user(client, fake_db):
    first = seed_finalized_video("alice")
    second = seed_finalized_video("alice")
    token = first["video_url"].split("access_token=", 1)[1]
    assert client.get(f"/uploads/{second['filename']}?access_token={token}").status_code == 404
    stolen = media_token_for("mallory", first["video_id"])
    assert client.get(f"/uploads/{first['filename']}?access_token={stolen}").status_code == 404


def test_playback_of_a_missing_object_is_404_not_a_server_error(client, fake_db, fake_s3):
    body = seed_finalized_video("alice")
    fake_s3.objects.clear()
    assert client.get(_url(body)).status_code == 404


def test_playback_store_failure_reports_safely(client, fake_db, fake_s3):
    body = seed_finalized_video("alice")
    fake_s3.fail_get = "InternalError"
    response = client.get(_url(body))
    assert response.status_code == 502
    assert "test-bucket" not in response.text and "InternalError" not in response.text


# ---------------------------------------------------------------------------
# the object must belong to the record
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("key", [
    "sources/vid_bbbbbbbb/source.mp4",       # another video's source
    "frames/vid_aaaaaaaa/frame_0000.jpg",    # outside the sources prefixes
    "incoming/vid_aaaaaaaa/upload",          # the untrusted staging prefix
])
def test_a_key_that_does_not_belong_to_the_record_is_refused(tmp_path, key):
    record = {"video_id": "vid_aaaaaaaa", "s3_bucket": "test-bucket", "s3_key": key}
    with pytest.raises(source_store.SourceMissing):
        source_store.fetch_source(record, tmp_path)


def test_the_matching_key_is_fetched_with_its_digest(tmp_path, fake_s3):
    import hashlib

    fake_s3.seed("test-bucket", "sources/vid_aaaaaaaa/source.mp4", b"bytes")
    record = {"video_id": "vid_aaaaaaaa", "s3_bucket": "test-bucket",
              "s3_key": "sources/vid_aaaaaaaa/source.mp4"}
    fetched = source_store.fetch_source(record, tmp_path)
    assert Path(fetched.path).read_bytes() == b"bytes"
    assert fetched.sha256 == hashlib.sha256(b"bytes").hexdigest()


def test_the_download_enforces_the_upload_size_limit(tmp_path, fake_s3, monkeypatch):
    """An object replaced out of band must not bypass the ingest ceiling."""
    fake_s3.seed("test-bucket", "sources/vid_aaaaaaaa/source.mp4", b"x" * 4096)
    monkeypatch.setattr(config.get_settings(), "max_upload_bytes", 1024)
    record = {"video_id": "vid_aaaaaaaa", "s3_bucket": "test-bucket",
              "s3_key": "sources/vid_aaaaaaaa/source.mp4"}
    with pytest.raises(source_store.SourceStoreError, match="larger than") as info:
        source_store.fetch_source(record, tmp_path)
    assert info.value.retryable is False


def test_an_empty_object_is_a_failure_not_an_empty_audit(tmp_path, fake_s3):
    fake_s3.seed("test-bucket", "sources/vid_aaaaaaaa/source.mp4", b"")
    record = {"video_id": "vid_aaaaaaaa", "s3_bucket": "test-bucket",
              "s3_key": "sources/vid_aaaaaaaa/source.mp4"}
    with pytest.raises(source_store.SourceMissing):
        source_store.fetch_source(record, tmp_path)


def test_a_read_timeout_is_retryable_and_names_nothing(tmp_path, fake_s3):
    from botocore.exceptions import ReadTimeoutError

    fake_s3.seed("test-bucket", "sources/vid_aaaaaaaa/source.mp4", b"x")
    fake_s3.fail_get = ReadTimeoutError(endpoint_url="https://s3.amazonaws.com/test-bucket")
    record = {"video_id": "vid_aaaaaaaa", "s3_bucket": "test-bucket",
              "s3_key": "sources/vid_aaaaaaaa/source.mp4"}
    with pytest.raises(source_store.SourceStoreError) as info:
        source_store.fetch_source(record, tmp_path)
    assert info.value.retryable is True
    assert "test-bucket" not in str(info.value) and "amazonaws" not in str(info.value)


def test_a_record_with_no_durable_source_is_never_fetched(tmp_path):
    """Phase 3 has no local-disk fallback on the worker path."""
    with pytest.raises(source_store.SourceMissing):
        source_store.fetch_source({"video_id": "vid_aaaaaaaa", "stored_filename": "x.mp4"}, tmp_path)


# ---------------------------------------------------------------------------
# legacy (pre-Phase-4.1) local files: playable, never analysed
# ---------------------------------------------------------------------------

def _legacy(fake_db, video_id, upload_dir, data=b"legacy-bytes"):
    path = upload_dir / f"{video_id}.mp4"
    path.write_bytes(data)
    for doc in fake_db["videos"].docs:
        if doc["video_id"] == video_id:
            doc.update(s3_key=None, s3_bucket=None, s3_etag=None, s3_version_id=None)
            doc.pop("upload", None)
    return path


def test_a_legacy_record_still_plays_back_from_local_disk(client, fake_db, upload_dir):
    body = seed_finalized_video("alice")
    _legacy(fake_db, body["video_id"], upload_dir)
    response = client.get(_url(body))
    assert response.status_code == 200 and response.content == b"legacy-bytes"


def test_a_legacy_record_is_refused_for_analysis_with_an_accurate_reason(client, fake_db, upload_dir):
    """The worker reads only S3 (Phase 3). Refused up front with the truth,
    and the only copy is never touched."""
    body = seed_finalized_video("alice")
    path = _legacy(fake_db, body["video_id"], upload_dir)
    alice = session_headers(fake_db, "alice")
    response = client.post(f"/videos/{body['video_id']}/analysis", headers=alice)
    assert response.status_code == 409 and response.json()["code"] == "source_unavailable"
    assert path.read_bytes() == b"legacy-bytes"


def test_a_legacy_filename_cannot_escape_the_upload_directory(upload_dir):
    """The database is not a trust boundary."""
    record = {"video_id": "vid_aaaaaaaa", "stored_filename": "../../secrets.env"}
    assert source_store.local_fallback_path(record, upload_dir) is None


def test_a_legacy_record_with_no_file_is_reported_missing(client, fake_db, upload_dir):
    body = seed_finalized_video("alice")
    for doc in fake_db["videos"].docs:
        doc.update(s3_key=None, s3_bucket=None)
    assert client.get(_url(body)).status_code == 404
