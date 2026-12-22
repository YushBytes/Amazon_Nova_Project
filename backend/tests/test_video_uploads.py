"""Direct-to-S3 uploads: start, finalize, cancel, sweep (upgrade Phase 3).

Replaces test_security_uploads.py, whose subject (the one-request
/upload-reel) is retired. The allowlist, traversal and size cases are carried
over to the new start route; the finalized-identity cases are new and are the
ones the Checkpoint A approval made mandatory: a replayed grant cannot change
accepted bytes, concurrent finalization is safe, cancellation and expiry never
delete a finalized source, and nothing leaks unboundedly.

S3 is the in-memory fake. Its `ignore_conditions` mode reproduces the measured
Moto behaviour (copy conditions ignored) so the API's own read-back check is
exercised; nothing here is evidence of AWS behaviour.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import anyio
import pytest
from fastapi.testclient import TestClient

import app as app_module
import video_repo
import video_uploads
from conftest import session_headers

BUCKET = "test-bucket"
DATA = b"\x00\x00\x00\x18ftypmp42" + b"v" * 200


@pytest.fixture(autouse=True)
def _queue_only(monkeypatch):
    """`worker` mode: the API queues durably and never runs a job itself, so
    these route tests observe exactly what the API wrote."""
    import config

    monkeypatch.setenv("JOB_EXECUTION_MODE", "worker")
    config.reset_settings_cache()
    yield
    config.reset_settings_cache()


@pytest.fixture
def client(fake_db):
    return TestClient(app_module.app, raise_server_exceptions=False)


@pytest.fixture
def alice(fake_db):
    return session_headers(fake_db, "alice")


def _project(owner="alice", lifecycle="active", agent=None):
    import project_repo

    doc = anyio.run(project_repo.create, owner, "Spring launch", "")
    from conftest import _CURRENT_FAKE_DB

    for d in _CURRENT_FAKE_DB[0]["projects"].docs:
        if d["project_id"] == doc["project_id"]:
            d["lifecycle"] = lifecycle
            if agent:
                d["legacy"] = {"agent_id": agent}
    return doc["project_id"]


def _start(client, headers, pid, filename="clip.mp4", size=len(DATA)):
    return client.post(f"/projects/{pid}/videos", json={"filename": filename, "size_bytes": size},
                       headers=headers)


def _started(client, headers, fake_s3, *, size=len(DATA), data=DATA, post=True):
    pid = _project()
    body = _start(client, headers, pid, size=size).json()
    if post:
        fake_s3.browser_post(body["upload"], data)
    return body["video"]["video_id"], body["upload"]


def _complete(client, headers, vid, start=False):
    return client.post(f"/videos/{vid}/upload/complete", json={"start_analysis": start},
                       headers=headers)


def _rec(vid):
    return anyio.run(video_repo.get_video, vid)


# ---------------------------------------------------------------------------
# starting an upload
# ---------------------------------------------------------------------------

def test_start_returns_a_grant_pinned_to_one_server_key(client, alice, fake_s3):
    pid = _project()
    response = _start(client, alice, pid)
    assert response.status_code == 201
    body = response.json()
    vid = body["video"]["video_id"]
    signed = fake_s3.presigned[-1]
    assert signed["Key"].startswith(f"incoming/{vid}/")
    assert {"Content-Type": "video/mp4"} in signed["Conditions"]
    # The grant is signed for the declared size, never the global limit.
    assert ["content-length-range", 1, len(DATA)] in signed["Conditions"]
    assert {"x-amz-server-side-encryption": "AES256"} in signed["Conditions"]
    assert signed["ExpiresIn"] <= 3600
    assert body["video"]["upload"]["state"] == "pending"
    assert body["video"]["playback_url"] is None, "nothing to play before finalization"
    assert body["video"]["project_id"] == pid


@pytest.mark.parametrize("filename", ["clip.mp4", "clip.MOV", "a.webm", "b.mkv", "c.avi"])
def test_supported_extensions_are_accepted(client, alice, filename):
    assert _start(client, alice, _project(), filename=filename).status_code == 201


@pytest.mark.parametrize("filename", [
    "payload.html", "payload.svg", "script.js", "shell.py", "config.env",
    "archive.zip", "doc.pdf", "image.png", "noextension", ".", "..", ".mp4.",
    "a.mp4/../../evil.py", "evil.py/../../pwned.txt", "../../../../etc/passwd",
    "..\\..\\windows\\system32\\cmd.exe", "clip.mp4\x00.py",
])
def test_disallowed_or_degenerate_names_are_refused(client, alice, fake_s3, filename):
    response = _start(client, alice, _project(), filename=filename)
    assert response.status_code in (400, 422)
    assert not getattr(fake_s3, "presigned", [])


def test_stored_names_are_server_generated(client, alice, fake_s3):
    body = _start(client, alice, _project(), filename="../../My Holiday <b>.mp4").json()
    record = _rec(body["video"]["video_id"])
    assert record["stored_filename"] == f"{record['video_id']}.mp4"
    assert ".." not in fake_s3.presigned[-1]["Key"]
    assert record["original_filename"] == "My Holiday <b>.mp4", "display only, basename only"


def test_oversized_and_empty_declarations_are_refused(client, alice):
    pid = _project()
    limit = app_module.settings.max_upload_bytes
    assert _start(client, alice, pid, size=limit + 1).status_code == 413
    assert _start(client, alice, pid, size=0).status_code == 422
    assert _start(client, alice, pid, size=limit).status_code == 201


def test_an_archived_project_cannot_receive_uploads(client, alice, fake_s3):
    response = _start(client, alice, _project(lifecycle="archived"))
    assert response.status_code == 409 and response.json()["code"] == "project_archived"
    assert not getattr(fake_s3, "presigned", [])


def test_an_assigned_agent_cannot_upload_to_a_project_it_can_read(client, fake_db, fake_s3):
    """Phase 2: assigned legacy agents READ projects; they never mutate them."""
    agent = session_headers(fake_db, "agent7", role="agent")
    pid = _project(owner="alice", agent="agent7")
    assert client.get(f"/projects/{pid}", headers=agent).status_code == 200
    response = _start(client, agent, pid)
    assert response.status_code == 404
    assert not getattr(fake_s3, "presigned", [])


def test_another_users_project_is_404(client, fake_db):
    mallory = session_headers(fake_db, "mallory")
    assert _start(client, mallory, _project(owner="alice")).status_code == 404


def test_csrf_is_required(client, alice):
    headers = {k: v for k, v in alice.items() if k != "X-CSRF-Token"}
    assert _start(client, headers, _project()).status_code in (401, 403)


# ---------------------------------------------------------------------------
# finalization: the finalized-object identity
# ---------------------------------------------------------------------------

def test_finalization_copies_to_a_server_only_key_and_pins_its_identity(client, alice, fake_s3):
    vid, grant = _started(client, alice, fake_s3)
    response = _complete(client, alice, vid)
    assert response.status_code == 200
    record = _rec(vid)
    assert record["upload"]["state"] == "complete"
    assert record["s3_key"] == f"sources/{vid}/source.mp4"
    assert record["s3_etag"] == fake_s3.etag(BUCKET, record["s3_key"])
    assert record["s3_version_id"]
    assert record["size_bytes"] == len(DATA)
    assert not fake_s3.has(BUCKET, grant["fields"]["key"]), "staging copy left behind"
    assert response.json()["video"]["playback_url"]
    assert response.json()["analysis_started"] is False


def test_replaying_the_grant_after_completion_cannot_change_the_source(client, alice, fake_s3):
    vid, grant = _started(client, alice, fake_s3)
    _complete(client, alice, vid)
    accepted = fake_s3.objects[(BUCKET, f"sources/{vid}/source.mp4")]

    fake_s3.browser_post(grant, b"swapped content after acceptance")
    # Finalizing again is idempotent and must not re-copy.
    assert _complete(client, alice, vid).status_code == 200
    assert fake_s3.objects[(BUCKET, f"sources/{vid}/source.mp4")] == accepted


def test_a_replaced_source_object_is_refused_on_read(client, alice, fake_s3):
    """Even if the server-only key were overwritten (possible against Moto,
    which does not enforce policy keys), reads are pinned to the identity."""
    import source_store

    vid, _ = _started(client, alice, fake_s3)
    _complete(client, alice, vid)
    record = _rec(vid)
    fake_s3.objects[(BUCKET, record["s3_key"])] = b"overwritten"
    with pytest.raises(source_store.SourceMissing):
        source_store.open_stream({**record, "s3_version_id": None})


def test_an_ignored_copy_condition_is_caught_by_the_read_back(client, alice, fake_s3, monkeypatch):
    """Moto ignores CopySourceIfMatch (measured). If the staging object is
    swapped between the size check and the copy, the destination's ETag no
    longer matches what was checked, and finalization refuses."""
    import source_store

    vid, grant = _started(client, alice, fake_s3)
    fake_s3.ignore_conditions = True
    real_head = source_store.head
    calls = {"n": 0}

    def swap_after_check(bucket, key):
        result = real_head(bucket, key)
        calls["n"] += 1
        if calls["n"] == 1:
            fake_s3.browser_post(grant, b"x" * len(DATA))  # same size, other bytes
        return result

    monkeypatch.setattr(source_store, "head", swap_after_check)
    response = _complete(client, alice, vid)
    assert response.status_code == 409 and response.json()["code"] == "upload_changed"
    assert not fake_s3.has(BUCKET, f"sources/{vid}/source.mp4")
    assert _rec(vid)["upload"]["state"] == "failed"


def test_a_size_mismatch_is_rejected_and_the_staging_object_removed(client, alice, fake_s3):
    vid, grant = _started(client, alice, fake_s3, data=DATA + b"extra")
    response = _complete(client, alice, vid)
    assert response.status_code == 422 and response.json()["code"] == "upload_size_mismatch"
    assert not fake_s3.has(BUCKET, grant["fields"]["key"])


def test_an_object_over_the_limit_is_rejected_even_if_storage_accepted_it(client, alice, fake_s3, monkeypatch):
    """Moto does not enforce content-length-range (measured)."""
    vid, grant = _started(client, alice, fake_s3)
    fake_s3.objects[(BUCKET, grant["fields"]["key"])] = b"z" * (app_module.settings.max_upload_bytes + 1)
    response = _complete(client, alice, vid)
    assert response.status_code == 413


def test_finalizing_before_the_object_arrives_is_retryable(client, alice, fake_s3):
    vid, grant = _started(client, alice, fake_s3, post=False)
    response = _complete(client, alice, vid)
    assert response.status_code == 409 and response.json()["code"] == "upload_missing"
    assert _rec(vid)["upload"]["state"] == "pending"
    fake_s3.browser_post(grant, DATA)
    assert _complete(client, alice, vid).status_code == 200


def test_concurrent_finalization_copies_once_and_both_callers_see_one_outcome(fake_db, fake_s3):
    from conftest import _CURRENT_FAKE_DB

    client = TestClient(app_module.app, raise_server_exceptions=False)
    alice = session_headers(fake_db, "alice")
    vid, _ = _started(client, alice, fake_s3)
    record = _rec(vid)

    async def race():
        async def one():
            try:
                return await video_uploads.finalize(record, project_active=True)
            except video_uploads.UploadError as exc:
                return exc.code
        return await __import__("asyncio").gather(one(), one())

    outcomes = anyio.run(race)
    assert sum(1 for o in outcomes if isinstance(o, dict)) >= 1
    assert all(isinstance(o, dict) or o == "upload_finalizing" for o in outcomes)
    assert len(getattr(fake_s3, "copies", [])) == 1
    assert _rec(vid)["upload"]["state"] == "complete"


def test_a_transient_storage_failure_leaves_the_upload_retryable(client, alice, fake_s3):
    vid, _ = _started(client, alice, fake_s3)
    fake_s3.fail_copy = "InternalError"
    assert _complete(client, alice, vid).status_code == 503
    assert _rec(vid)["upload"]["state"] == "pending"
    fake_s3.fail_copy = None
    assert _complete(client, alice, vid).status_code == 200


def test_upload_and_analyze_queues_the_job_with_consent(client, alice, fake_s3):
    vid, _ = _started(client, alice, fake_s3)
    body = _complete(client, alice, vid, start=True).json()
    assert body["analysis_started"] is True
    assert body["video"]["job"]["state"] == "queued"


def test_upload_without_consent_does_not_start_billable_work(client, alice, fake_s3):
    vid, _ = _started(client, alice, fake_s3)
    assert _complete(client, alice, vid, start=False).json()["video"]["job"]["state"] == "uploaded"


def test_finalizing_into_an_archived_project_is_refused_and_cleaned(client, alice, fake_s3, fake_db):
    vid, grant = _started(client, alice, fake_s3)
    for doc in fake_db["projects"].docs:
        doc["lifecycle"] = "archived"
    response = _complete(client, alice, vid)
    assert response.status_code == 409 and response.json()["code"] == "project_archived"
    assert _rec(vid)["upload"]["state"] == "cancelled"
    assert not fake_s3.has(BUCKET, grant["fields"]["key"])


def test_only_the_owner_can_finalize(client, alice, fake_s3, fake_db):
    vid, _ = _started(client, alice, fake_s3)
    mallory = session_headers(fake_db, "mallory")
    assert _complete(client, mallory, vid).status_code == 404
    assert _rec(vid)["upload"]["state"] == "pending"


# ---------------------------------------------------------------------------
# cancellation, expiry and the sweep
# ---------------------------------------------------------------------------

def test_cancelling_a_pending_upload_removes_the_staging_object(client, alice, fake_s3):
    vid, grant = _started(client, alice, fake_s3)
    response = client.delete(f"/videos/{vid}/upload", headers=alice)
    assert response.status_code == 200 and response.json()["upload"]["state"] == "cancelled"
    assert not fake_s3.has(BUCKET, grant["fields"]["key"])
    assert _complete(client, alice, vid).status_code == 409


def test_cancellation_can_never_delete_a_finalized_source(client, alice, fake_s3):
    vid, _ = _started(client, alice, fake_s3)
    _complete(client, alice, vid)
    assert client.delete(f"/videos/{vid}/upload", headers=alice).status_code == 409
    assert fake_s3.has(BUCKET, f"sources/{vid}/source.mp4")


def _age(fake_db, vid, **upload_fields):
    for doc in fake_db["videos"].docs:
        if doc["video_id"] == vid:
            doc["upload"].update(upload_fields)


def test_the_sweep_expires_abandoned_uploads(client, alice, fake_s3, fake_db):
    vid, _ = _started(client, alice, fake_s3, post=False)
    _age(fake_db, vid, expires_at=datetime.now(timezone.utc) - timedelta(hours=2))
    counts = anyio.run(video_uploads.sweep)
    assert counts["expired"] == 1
    assert _rec(vid)["upload"]["state"] == "expired"
    assert _complete(client, alice, vid).status_code == 409


def test_an_upload_arriving_after_cancellation_is_purged_by_the_sweep(client, alice, fake_s3, fake_db):
    vid, grant = _started(client, alice, fake_s3, post=False)
    client.delete(f"/videos/{vid}/upload", headers=alice)
    fake_s3.browser_post(grant, DATA)  # a late POST, within the grant's life
    assert fake_s3.has(BUCKET, grant["fields"]["key"])
    _age(fake_db, vid, expires_at=datetime.now(timezone.utc) - timedelta(hours=2))
    counts = anyio.run(video_uploads.sweep)
    assert counts["purged"] == 1
    assert not fake_s3.has(BUCKET, grant["fields"]["key"])


def test_a_stuck_finalization_is_failed_and_its_copy_removed(client, alice, fake_s3, fake_db):
    """A crash after the copy but before the record write would otherwise
    leave an object no route can ever reach."""
    vid, _ = _started(client, alice, fake_s3)
    fake_s3.objects[(BUCKET, f"sources/{vid}/source.mp4")] = DATA
    _age(fake_db, vid, state="finalizing", finalize_token="t1",
         finalize_started_at=datetime.now(timezone.utc) - timedelta(hours=1))
    counts = anyio.run(video_uploads.sweep)
    assert counts["stuck_failed"] == 1
    assert _rec(vid)["upload"]["state"] == "failed"
    assert not fake_s3.has(BUCKET, f"sources/{vid}/source.mp4")


def test_the_sweep_never_touches_a_completed_upload(client, alice, fake_s3, fake_db):
    vid, _ = _started(client, alice, fake_s3)
    _complete(client, alice, vid)
    _age(fake_db, vid, expires_at=datetime.now(timezone.utc) - timedelta(days=2))
    anyio.run(video_uploads.sweep)
    assert _rec(vid)["upload"]["state"] == "complete"
    assert fake_s3.has(BUCKET, f"sources/{vid}/source.mp4")


def test_a_late_finalization_after_expiry_is_refused(client, alice, fake_s3, fake_db):
    vid, _ = _started(client, alice, fake_s3)
    _age(fake_db, vid, expires_at=datetime.now(timezone.utc) - timedelta(hours=1))
    response = _complete(client, alice, vid)
    assert response.status_code == 409 and response.json()["code"] == "upload_expired"


def test_no_presigned_url_or_key_is_logged(client, alice, fake_s3, caplog):
    vid, grant = _started(client, alice, fake_s3)
    _complete(client, alice, vid)
    assert "x-amz-signature" not in caplog.text
    assert grant["fields"]["policy"] not in caplog.text


def test_the_browser_may_send_the_cancel_request_cross_origin(client):
    """Found by the real-browser suite: CORS allowed only GET/POST/PATCH, so
    the browser's preflight refused DELETE and "Cancel upload" could never
    reach the API. Unit tests with a fake fetch could not see it."""
    response = client.options(
        "/videos/vid_00000000/upload",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "DELETE",
                 "Access-Control-Request-Headers": "content-type,x-csrf-token"},
    )
    assert response.status_code == 200
    assert "DELETE" in response.headers["access-control-allow-methods"]


def test_a_cross_origin_delete_without_csrf_is_refused(client, alice, fake_s3):
    vid, _ = _started(client, alice, fake_s3)
    headers = {k: v for k, v in alice.items() if k != "X-CSRF-Token"}
    assert client.delete(f"/videos/{vid}/upload", headers=headers).status_code in (401, 403)
    assert _rec(vid)["upload"]["state"] == "pending"



def test_new_video_ids_are_64_bit_and_legacy_ids_still_resolve(client, alice, fake_s3):
    """Upgrade Phase 3: collision-resistant ids, without orphaning old ones."""
    import re

    import ownership

    vid, _ = _started(client, alice, fake_s3)
    assert re.fullmatch(r"vid_[0-9a-f]{16}", vid)
    assert ownership.VIDEO_ID_RE.fullmatch("vid_0000abcd")  # pre-Phase-3 shape
    for bad in ("vid_0000abc", "vid_0000abcd0", "vid_" + "a" * 17, "vid_0000ABCD"):
        assert not ownership.VIDEO_ID_RE.fullmatch(bad), bad



def test_the_final_key_is_write_once_and_a_retried_finalize_is_idempotent(client, alice, fake_s3, fake_db):
    """AWS CopyObject `If-None-Match: *` (412 if the key exists). A finalize
    retried after its copy landed but before the record was written finds an
    identical object and completes; a DIFFERENT existing object is refused."""
    vid, grant = _started(client, alice, fake_s3)
    dest = (BUCKET, f"sources/{vid}/source.mp4")
    fake_s3.objects[dest] = DATA                     # an earlier attempt's copy
    assert _complete(client, alice, vid).status_code == 200
    assert fake_s3.objects[dest] == DATA

    vid2, grant2 = _started(client, alice, fake_s3)
    fake_s3.objects[(BUCKET, f"sources/{vid2}/source.mp4")] = b"y" * len(DATA)
    response = _complete(client, alice, vid2)
    assert response.status_code == 409 and response.json()["code"] == "upload_changed"
    assert _rec(vid2)["upload"]["state"] == "failed"


def test_the_copy_is_sent_with_the_write_once_and_source_conditions(client, alice, fake_s3, monkeypatch):
    sent = {}
    real = fake_s3.copy_object

    def spy(**kwargs):
        sent.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(fake_s3, "copy_object", spy)
    vid, grant = _started(client, alice, fake_s3)
    _complete(client, alice, vid)
    assert sent["IfNoneMatch"] == "*"
    assert sent["CopySourceIfMatch"].startswith('"')
    assert sent["ServerSideEncryption"] == "AES256"


def test_a_public_upload_endpoint_moves_only_the_origin(fake_s3, monkeypatch):
    """Docker Compose: the API signs against http://s3:5000, the browser posts to
    localhost. The signed fields and the path must be untouched."""
    import source_store

    monkeypatch.setenv("S3_PUBLIC_ENDPOINT_URL", "http://localhost:5000")
    grant = source_store.presign_upload(key="incoming/vid_x/source.mp4", content_type="video/mp4",
                                        max_bytes=10, ttl_seconds=60)
    assert grant["url"] == "http://localhost:5000/"
    assert grant["fields"]["x-amz-signature"] == "test-signature"


def test_the_public_upload_endpoint_is_refused_in_production(monkeypatch):
    import config

    monkeypatch.setenv("NOVAFLOW_ENV", "production")
    monkeypatch.setenv("S3_PUBLIC_ENDPOINT_URL", "http://localhost:5000")
    with pytest.raises(config.ConfigurationError):
        config.load_s3_public_endpoint_url()
