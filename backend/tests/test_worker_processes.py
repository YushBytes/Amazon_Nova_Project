"""Real worker PROCESSES against real MongoDB, real FFmpeg and a Moto S3
server (upgrade Phase 3).

Nothing in-process is faked here: each worker is `python worker.py` in its own
OS process, killed with Popen.kill() (SIGKILL on Linux, TerminateProcess on
Windows) - no shutdown handler runs, exactly like a crash. Inference uses the
labelled fixture provider; S3 is Moto (which is not AWS - see video_uploads).

One shortcut, stated plainly: after the kill, the test moves the dead
worker's `lease_expires_at` into the past instead of waiting out the 30-second
minimum lease. That simulates elapsed time; everything that happens next - the
sweep finding the lapsed lease, reclaiming it under the dead claim id, the new
attempt, frame reuse, publication - is the real code in a real process.
"""

from __future__ import annotations

import hashlib
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from media import ffmpeg_or_skip, make_video
from test_integration_mongodb import TEST_URL_VAR, _assert_safe_test_database, _parse_db_name

pytestmark = [pytest.mark.requires_mongodb, pytest.mark.requires_ffmpeg]

REQUIRED = os.getenv("NOVAFLOW_REQUIRE_INTEGRATION") == "1"
BACKEND = Path(__file__).resolve().parent.parent
BUCKET = "novaflow-proc-test"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def mongo_url():
    url = os.getenv(TEST_URL_VAR)
    if not url:
        if REQUIRED:
            pytest.fail(f"{TEST_URL_VAR} is required")
        pytest.skip(f"{TEST_URL_VAR} is not set")
    _assert_safe_test_database(url)
    ffmpeg_or_skip()
    return url


@pytest.fixture
def moto():
    port = _free_port()
    moto_exe = Path(sys.executable).with_name("moto_server.exe" if os.name == "nt" else "moto_server")
    command = [str(moto_exe)] if moto_exe.exists() else [sys.executable, "-m", "moto.server"]
    process = subprocess.Popen(command + ["-p", str(port)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    import boto3

    client = boto3.client("s3", endpoint_url=url, region_name="us-east-1",
                          aws_access_key_id="test", aws_secret_access_key="test")
    for _ in range(100):
        try:
            client.create_bucket(Bucket=BUCKET)
            break
        except Exception:
            time.sleep(0.1)
    else:
        process.kill()
        pytest.fail("Moto did not start")
    yield url, client
    process.kill()
    process.wait(10)


@pytest.fixture
def db(mongo_url):
    from pymongo import MongoClient

    client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
    database = client[_parse_db_name(mongo_url)]
    for name in ("videos", "analysis_frames", "job_slots", "worker_heartbeats", "projects"):
        database[name].drop()
    yield database
    for name in ("videos", "analysis_frames", "job_slots", "worker_heartbeats", "projects"):
        database[name].drop()
    client.close()


def _seed(db, s3, clip: bytes, vid: str) -> None:
    """A finalized, queued video whose source sits in Moto."""
    key = f"sources/{vid}/source.mp4"
    put = s3.put_object(Bucket=BUCKET, Key=key, Body=clip, ContentType="video/mp4")
    now = datetime.now(timezone.utc)
    db["videos"].insert_one({
        "video_id": vid, "owner": "alice", "project_id": None,
        "stored_filename": f"{vid}.mp4", "original_filename": "clip.mp4", "extension": "mp4",
        "content_type": "video/mp4", "size_bytes": len(clip), "s3_bucket": BUCKET, "s3_key": key,
        "s3_etag": put["ETag"], "s3_version_id": None, "upload": {"state": "complete"},
        "status": "queued", "attempt": 1, "recovered_count": 0, "claim_id": None,
        "lease_expires_at": None, "not_before": None, "published_attempt": None,
        "cancel_requested": False, "created_at": now, "updated_at": now,
    })
    db["job_slots"].insert_one({"owner": "alice", "slot": len(list(db["job_slots"].find())),
                                "video_id": vid, "acquired_at": now})


def _worker(mongo_url, moto_url, *, recovery: int, delay_ms: int) -> subprocess.Popen:
    env = {
        **os.environ,
        "MONGODB_URL": mongo_url,
        "MONGODB_DB_NAME": _parse_db_name(mongo_url),
        "S3_ENDPOINT_URL": moto_url,
        "S3_BUCKET_NAME": BUCKET,
        "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
        "AWS_REGION": "us-east-1", "AWS_DEFAULT_REGION": "us-east-1",
        "ANALYSIS_PROVIDER": "fixture",
        "ANALYSIS_FIXTURE_DELAY_MS": str(delay_ms),
        "JOB_EXECUTION_MODE": "worker",
        "NOVAFLOW_ENV": "development",
        "JWT_SECRET_KEY": "worker-process-test-signing-key-0123456789abcdef",
        "PYTHONUNBUFFERED": "1",
    }
    env.pop("AWS_SESSION_TOKEN", None)
    return subprocess.Popen(
        [sys.executable, str(BACKEND / "worker.py"), "--poll-seconds", "1",
         "--recovery-seconds", str(recovery)],
        env=env, cwd=str(BACKEND), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


def _wait(predicate, timeout=90, what="condition"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.2)
    pytest.fail(f"timed out waiting for {what}")


def _stop(process):
    if process.poll() is None:
        process.kill()
    try:
        return process.communicate(timeout=20)[0]
    except Exception:
        return ""


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    ffmpeg_or_skip()
    return make_video(tmp_path_factory.mktemp("proc") / "clip.mp4", seconds=6).read_bytes()


def test_a_killed_worker_is_recovered_by_another_process_with_reuse(mongo_url, moto, db, clip):
    moto_url, s3 = moto
    vid = "vid_0kill001"
    _seed(db, s3, clip, vid)

    first = _worker(mongo_url, moto_url, recovery=0, delay_ms=700)
    try:
        _wait(lambda: db["analysis_frames"].count_documents(
            {"video_id": vid, "attempt": 1, "status": "audited"}) >= 2,
            what="the first worker to audit two frames")
    finally:
        output = _stop(first)  # SIGKILL / TerminateProcess: no cleanup runs
    record = db["videos"].find_one({"video_id": vid})
    assert record["status"] == "analyzing", output
    audited_before = db["analysis_frames"].count_documents(
        {"video_id": vid, "attempt": 1, "status": "audited"})
    dead_claim = record["claim_id"]
    assert dead_claim

    # Simulated elapsed time (see module docstring).
    db["videos"].update_one({"video_id": vid}, {"$set": {
        "lease_expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)}})

    second = _worker(mongo_url, moto_url, recovery=1, delay_ms=0)
    try:
        _wait(lambda: (db["videos"].find_one({"video_id": vid}) or {}).get("status") == "completed",
              what="the recovered job to complete")
        # Cleanup follows the publishing write; let this worker finish it
        # before stopping it (a worker killed in between is covered by the
        # recovery sweep - test_pipeline_attempts).
        _wait(lambda: not (db["videos"].find_one({"video_id": vid}) or {}).get("cleanup_pending"),
              20, "superseded-attempt cleanup")
    finally:
        output = _stop(second)

    record = db["videos"].find_one({"video_id": vid})
    assert record["attempt"] == 2 and record["recovered_count"] == 1, output
    assert record["published_attempt"] == 2
    assert record["published"]["frames_reused"] >= audited_before
    assert record["published"]["frames_analyzed"] == 6
    assert db["analysis_frames"].count_documents({"video_id": vid, "attempt": 1}) == 0
    assert db["job_slots"].count_documents({"video_id": vid}) == 0
    # The frames of the published attempt are real JPEGs in (Moto) S3.
    row = db["analysis_frames"].find_one({"video_id": vid, "attempt": 2, "frame_number": 0})
    assert s3.get_object(Bucket=BUCKET, Key=row["s3_key"])["Body"].read()[:2] == b"\xff\xd8"
    assert db["worker_heartbeats"].count_documents({}) == 2


def test_two_concurrent_worker_processes_never_run_one_job_twice(mongo_url, moto, db, clip):
    moto_url, s3 = moto
    vids = [f"vid_0conc00{n}" for n in range(3)]
    for vid in vids:
        _seed(db, s3, clip, vid)

    workers = [_worker(mongo_url, moto_url, recovery=0, delay_ms=50) for _ in range(2)]
    try:
        _wait(lambda: db["videos"].count_documents(
            {"video_id": {"$in": vids}, "status": "completed"}) == 3,
            timeout=120, what="all three jobs to complete")
    finally:
        outputs = [_stop(w) for w in workers]

    for vid in vids:
        record = db["videos"].find_one({"video_id": vid})
        assert record["attempt"] == 1 and record["recovered_count"] == 0, outputs
        assert db["analysis_frames"].count_documents({"video_id": vid}) == 6
        assert db["analysis_frames"].count_documents(
            {"video_id": vid, "reused_from_attempt": {"$ne": None}}) == 0
        assert record["usage"]["provider_calls"] == 6, "a frame was analysed twice"
    assert db["worker_heartbeats"].count_documents({}) == 2
