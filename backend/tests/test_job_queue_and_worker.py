"""The durable queue, the long-lived worker and the health probes (upgrade
Phase 3). Ports the queue/lease/recovery and probe scenarios of the former
test_pipeline_recovery.py and test_worker.py onto the new pipeline; the
real-process interruption tests are in test_worker_processes.py."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import anyio
import pytest
from fastapi.testclient import TestClient

import app as app_module
import config
import pipeline
import video_repo
import worker as worker_module
from conftest import seed_finalized_video, session_headers
from job_state import MAX_ATTEMPTS, InvalidTransition, JobState
from video_repo import ClaimLost


def _run(fn, *args, **kwargs):
    return anyio.run(lambda: fn(*args, **kwargs))


def _queued(owner="alice"):
    vid = seed_finalized_video(owner)["video_id"]
    _run(pipeline.submit, vid)
    return vid


def _doc(fake_db, vid):
    return next(d for d in fake_db["videos"].docs if d["video_id"] == vid)


def _claimed(vid):
    return _run(video_repo.claim, vid, JobState.EXTRACTING, expected=JobState.QUEUED)


def _expire(fake_db, vid):
    _doc(fake_db, vid)["lease_expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)


# ---------------------------------------------------------------------------
# claims, leases and fencing
# ---------------------------------------------------------------------------

def test_a_claim_moves_the_job_and_issues_a_lease(fake_db, fake_s3):
    vid = _queued()
    record, claim_id = _claimed(vid)
    assert record["status"] == "extracting" and record["claim_id"] == claim_id
    assert record["lease_expires_at"] > datetime.now(timezone.utc)


def test_a_live_lease_cannot_be_claimed_but_an_expired_one_can(fake_db, fake_s3):
    vid = _queued()
    _claimed(vid)
    doc = _doc(fake_db, vid)
    doc["status"] = "queued"  # as if requeued while a lease were still live
    with pytest.raises(InvalidTransition):
        _claimed(vid)
    _expire(fake_db, vid)
    assert _claimed(vid)[0]["status"] == "extracting"


def test_two_concurrent_claims_produce_one_winner(fake_db, fake_s3):
    vid = _queued()

    async def race():
        async def one():
            try:
                await video_repo.claim(vid, JobState.EXTRACTING, expected=JobState.QUEUED)
                return True
            except InvalidTransition:
                return False
        return await asyncio.gather(one(), one(), one())

    assert sum(anyio.run(race)) == 1


def test_heartbeat_extends_and_a_fenced_worker_is_refused(fake_db, fake_s3):
    vid = _queued()
    _, claim_id = _claimed(vid)
    before = _doc(fake_db, vid)["lease_expires_at"]
    _run(video_repo.heartbeat, vid, claim_id)
    assert _doc(fake_db, vid)["lease_expires_at"] >= before
    with pytest.raises(ClaimLost):
        _run(video_repo.heartbeat, vid, "not-mine")


@pytest.mark.parametrize("target", [JobState.ANALYZING, JobState.FAILED, JobState.CANCELLED])
def test_a_fenced_worker_cannot_move_the_job(fake_db, fake_s3, target):
    vid = _queued()
    _claimed(vid)
    with pytest.raises(ClaimLost):
        _run(video_repo.transition, vid, target, claim_id="stale")


def test_a_fenced_workers_progress_is_dropped(fake_db, fake_s3):
    vid = _queued()
    _claimed(vid)
    _run(video_repo.record_progress, vid, claim_id="stale", frames_audited=99)
    assert _doc(fake_db, vid).get("frames_audited") != 99


# ---------------------------------------------------------------------------
# abandonment and recovery
# ---------------------------------------------------------------------------

def test_an_expired_lease_is_abandoned_and_a_live_or_terminal_one_is_not(fake_db, fake_s3):
    live = _queued()
    _claimed(live)
    dead = _queued()
    _claimed(dead)
    _expire(fake_db, dead)
    done = _queued()
    _doc(fake_db, done)["status"] = "completed"
    abandoned = {r["video_id"] for r in _run(video_repo.find_expired_leases)}
    assert dead in abandoned and live not in abandoned and done not in abandoned


def test_reclaim_requeues_with_a_new_attempt_and_fences_the_old_worker(fake_db, fake_s3):
    vid = _queued()
    _, old_claim = _claimed(vid)
    _expire(fake_db, vid)
    updated = _run(video_repo.reclaim, _doc(fake_db, vid))
    assert updated["status"] == "queued" and updated["attempt"] == 2
    assert updated["recovered_count"] == 1 and updated["cancel_requested"] is False
    with pytest.raises(ClaimLost):
        _run(video_repo.transition, vid, JobState.ANALYZING, claim_id=old_claim)


def test_reclaim_fails_a_job_out_of_attempts(fake_db, fake_s3):
    vid = _queued()
    _claimed(vid)
    doc = _doc(fake_db, vid)
    doc["attempt"] = MAX_ATTEMPTS
    _expire(fake_db, vid)
    assert _run(video_repo.reclaim, doc)["status"] == "failed"


def test_two_concurrent_sweeps_reclaim_once(fake_db, fake_s3):
    vid = _queued()
    _claimed(vid)
    _expire(fake_db, vid)
    snapshot = dict(_doc(fake_db, vid))

    async def race():
        return await asyncio.gather(video_repo.reclaim(dict(snapshot)), video_repo.reclaim(dict(snapshot)))

    assert sum(r is not None for r in anyio.run(race)) == 1


def test_the_sweep_is_idempotent_and_bounded(fake_db, fake_s3):
    vids = [_queued() for _ in range(3)]
    for vid in vids:
        _claimed(vid)
        _expire(fake_db, vid)
    first = _run(pipeline.recover_abandoned_jobs, limit=2)
    assert first["requeued"] == 2
    second = _run(pipeline.recover_abandoned_jobs)
    assert second["requeued"] == 1
    assert _run(pipeline.recover_abandoned_jobs)["requeued"] == 0


def test_a_sweep_that_fails_an_exhausted_job_releases_its_slot(fake_db, fake_s3):
    vid = _queued()
    _claimed(vid)
    doc = _doc(fake_db, vid)
    doc["attempt"] = MAX_ATTEMPTS
    _expire(fake_db, vid)
    assert _run(pipeline.recover_abandoned_jobs)["failed"] == 1
    assert fake_db["job_slots"].docs == []


def test_a_sweep_survives_an_enumeration_failure(fake_db, monkeypatch):
    async def boom():
        raise RuntimeError("mongo down")

    monkeypatch.setattr(video_repo, "find_expired_leases", boom)
    assert _run(pipeline.recover_abandoned_jobs)["scanned"] == 0


def test_a_naive_legacy_timestamp_does_not_break_the_sweep(fake_db, fake_s3):
    vid = _queued()
    _claimed(vid)
    _doc(fake_db, vid)["lease_expires_at"] = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
    assert vid in {r["video_id"] for r in _run(video_repo.find_expired_leases)}


# ---------------------------------------------------------------------------
# the queue read and retry backoff
# ---------------------------------------------------------------------------

def test_the_queue_is_oldest_first_and_honours_backoff(fake_db, fake_s3):
    a, b = _queued(), _queued()
    _doc(fake_db, a)["updated_at"] = datetime.now(timezone.utc) - timedelta(minutes=5)
    _doc(fake_db, b)["not_before"] = datetime.now(timezone.utc) + timedelta(minutes=5)
    ready = [r["video_id"] for r in _run(video_repo.find_queued_jobs, 10)]
    assert ready == [a]


def test_retry_delay_grows_and_is_capped(monkeypatch):
    monkeypatch.setenv("RETRY_BACKOFF_SECONDS", "30")
    monkeypatch.setenv("RETRY_BACKOFF_CAP_SECONDS", "100")
    config.reset_settings_cache()
    try:
        assert [pipeline.retry_delay_seconds(n) for n in (1, 2, 3, 4)] == [30, 60, 100, 100]
    finally:
        config.reset_settings_cache()


def test_a_fenced_worker_cannot_schedule_a_retry(fake_db, fake_s3):
    vid = _queued()
    _claimed(vid)
    assert _run(video_repo.schedule_retry, vid, claim_id="stale", delay_seconds=5) is None


# ---------------------------------------------------------------------------
# the long-lived worker
# ---------------------------------------------------------------------------

def _worker(**kwargs):
    kwargs.setdefault("poll_seconds", 1)
    kwargs.setdefault("recovery_seconds", 0)
    return worker_module.Worker(**kwargs)


def test_one_worker_uses_one_event_loop_and_one_database_client(fake_db, fake_s3, monkeypatch):
    """Defect D-4: every database call used to be its own anyio.run."""
    loops = set()
    real = video_repo.find_queued_jobs

    async def spy(limit=10):
        loops.add(id(asyncio.get_running_loop()))
        return await real(limit)

    monkeypatch.setattr(video_repo, "find_queued_jobs", spy)
    w = _worker()

    async def three_iterations():
        for _ in range(3):
            await w.run_once()

    anyio.run(three_iterations)
    assert len(loops) == 1


def test_the_worker_runs_a_queued_job_it_never_saw_submitted(fake_db, fake_s3, monkeypatch):
    vid = _queued()
    ran = []

    async def fake_run(video_id, *, provider=None):
        ran.append(video_id)
        return {"video_id": video_id, "state": "completed"}

    monkeypatch.setattr(pipeline, "run_job_async", fake_run)
    w = _worker()
    assert anyio.run(w.run_once) is True
    assert ran == [vid]


def test_an_empty_queue_and_a_read_failure_are_not_fatal(fake_db, monkeypatch):
    w = _worker()
    assert anyio.run(w.run_once) is False

    async def boom(limit=10):
        raise RuntimeError("down")

    monkeypatch.setattr(video_repo, "find_queued_jobs", boom)
    assert anyio.run(w.run_once) is False
    assert w.state.consecutive_poll_errors == 1


def test_an_unexpected_job_error_does_not_kill_the_loop(fake_db, fake_s3, monkeypatch):
    _queued()

    async def boom(video_id, *, provider=None):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(pipeline, "run_job_async", boom)
    w = _worker()
    assert anyio.run(w.run_once) is True
    assert w.state.jobs_failed == 1


def test_stop_ends_run_forever_promptly(fake_db):
    w = _worker(poll_seconds=30)

    async def scenario():
        task = asyncio.create_task(w.run_forever())
        await asyncio.sleep(0.2)
        w.stop()
        return await asyncio.wait_for(task, timeout=5)

    assert anyio.run(scenario)["stopping"] is True


def test_shutdown_cancels_a_job_past_the_grace_period(fake_db, fake_s3, monkeypatch):
    """The job's task is cancelled (its stop event fires, FFmpeg is killed by
    its supervisor) and the lease is left to lapse for recovery."""
    _queued()
    cancelled = []

    async def long_job(video_id, *, provider=None):
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.append(video_id)
            raise

    monkeypatch.setattr(pipeline, "run_job_async", long_job)
    w = _worker()
    w.shutdown_grace = 0.2

    async def scenario():
        w._bind_loop()
        task = asyncio.create_task(w.run_once())
        await asyncio.sleep(0.1)
        w.stop()
        return await asyncio.wait_for(task, timeout=5)

    anyio.run(scenario)
    assert cancelled


def test_the_worker_records_a_liveness_heartbeat(fake_db):
    w = _worker()
    anyio.run(w.run_once)
    beats = fake_db["worker_heartbeats"].docs
    assert len(beats) == 1 and beats[0]["worker_id"] == w.worker_id
    assert "alice" not in str(beats[0])


def test_a_busy_worker_keeps_beating_while_a_long_job_runs(fake_db, monkeypatch):
    """Audit D-011: /health/worker reported a worker in a long job as dead."""
    import pipeline

    monkeypatch.setattr(worker_module, "BUSY_BEAT_SECONDS", 0.01)
    seen = []

    async def slow_job(video_id):
        for _ in range(5):
            await asyncio.sleep(0.02)
            doc = fake_db["worker_heartbeats"].docs[0]
            seen.append((doc["last_seen_at"], doc["busy"]))
        return {"state": "completed"}

    monkeypatch.setattr(pipeline, "run_job_async", slow_job)
    w = _worker()

    async def scenario():
        w._bind_loop()
        return await w._run_job("vid_0000000000000001")

    anyio.run(scenario)
    assert seen and all(busy for _, busy in seen)
    assert len({at for at, _ in seen}) > 1  # refreshed during the job, not frozen


def test_the_worker_sweeps_uploads_on_the_recovery_interval(fake_db, monkeypatch):
    import video_uploads

    swept = []

    async def fake_sweep(now=None, limit=100):
        swept.append(1)
        return {"expired": 0, "stuck_failed": 0, "purged": 0}

    monkeypatch.setattr(video_uploads, "sweep", fake_sweep)
    w = _worker(recovery_seconds=60)
    anyio.run(w.run_once)
    anyio.run(w.run_once)
    assert swept == [1], "the sweep ran more often than its interval"


# ---------------------------------------------------------------------------
# health probes
# ---------------------------------------------------------------------------

@pytest.fixture
def client():
    return TestClient(app_module.app, raise_server_exceptions=False)


def test_liveness_does_not_depend_on_the_database(client, monkeypatch):
    async def boom():
        raise RuntimeError("mongo down")

    monkeypatch.setattr(app_module, "_check_mongodb", boom)
    response = client.get("/health/live")
    assert response.status_code == 200 and response.json()["status"] == "alive"


def test_readiness_reflects_the_database(client, fake_db):
    assert client.get("/health/ready").json()["status"] == "ready"
    fake_db.fail_command = RuntimeError("connection refused")
    response = client.get("/health/ready")
    assert response.status_code == 503 and response.json()["status"] == "not_ready"


def test_readiness_times_out_rather_than_hanging(client, fake_db, monkeypatch):
    async def hang():
        await anyio.sleep(30)

    monkeypatch.setattr(app_module, "_check_mongodb", hang)
    monkeypatch.setattr(app_module.settings, "readiness_timeout_seconds", 1)
    response = client.get("/health/ready")
    mongo = [c for c in response.json()["checks"] if c["name"] == "mongodb"][0]
    assert response.status_code == 503 and mongo["detail"] == "timed out"


def test_readiness_never_leaks_dependency_detail(client, fake_db, monkeypatch):
    async def boom():
        raise RuntimeError("connection to mongodb://user:hunter2@cluster.example.net refused")

    monkeypatch.setattr(app_module, "_check_mongodb", boom)
    text = client.get("/health/ready").text
    assert "hunter2" not in text and "cluster.example.net" not in text


def test_worker_health_counts_jobs_and_live_workers(client, fake_db, fake_s3):
    vid = _queued()
    body = client.get("/health/worker").json()
    assert body["counts"]["queued"] == 1 and body["live_workers"] == 0
    fake_db["worker_heartbeats"].insert_raw({"worker_id": "wkr_x", "stopping": False,
                                             "last_seen_at": datetime.now(timezone.utc)})
    fake_db["worker_heartbeats"].insert_raw({"worker_id": "wkr_old", "stopping": False,
                                             "last_seen_at": datetime.now(timezone.utc) - timedelta(hours=1)})
    body = client.get("/health/worker").json()
    assert body["live_workers"] == 1
    assert "alice" not in client.get("/health/worker").text
    assert vid not in client.get("/health/worker").text


def test_worker_health_is_degraded_when_jobs_are_abandoned(client, fake_db, fake_s3):
    vid = _queued()
    _claimed(vid)
    _expire(fake_db, vid)
    response = client.get("/health/worker")
    assert response.status_code == 503 and response.json()["abandoned"] == 1


def test_worker_health_reports_unknown_when_the_store_is_unreachable(client, fake_db, monkeypatch):
    async def boom():
        raise RuntimeError("mongo down")

    monkeypatch.setattr(video_repo, "count_by_state", boom)
    response = client.get("/health/worker")
    assert response.status_code == 503 and "mongo down" not in response.text


def test_count_by_state_covers_every_state(fake_db, fake_s3):
    _queued()
    counts = _run(video_repo.count_by_state)
    assert set(counts) == {s.value for s in JobState} and counts["queued"] == 1


# ---------------------------------------------------------------------------
# configuration and clients
# ---------------------------------------------------------------------------

def test_job_execution_mode_defaults_by_environment(monkeypatch):
    config.reset_settings_cache()
    monkeypatch.delenv("JOB_EXECUTION_MODE", raising=False)
    monkeypatch.setenv("NOVAFLOW_ENV", "development")
    assert config.load_job_execution_mode() == config.INLINE_MODE
    monkeypatch.setenv("NOVAFLOW_ENV", "production")
    assert config.load_job_execution_mode() == config.WORKER_MODE


def test_aws_clients_are_built_with_finite_timeouts():
    import aws_clients

    cfg = aws_clients.client_config()
    assert cfg.connect_timeout > 0 and cfg.read_timeout > 0
    assert cfg.retries["mode"] == "standard"


def test_the_bedrock_client_has_finite_timeouts_and_no_sdk_retries():
    import analysis_provider

    analysis_provider.reset_client()
    try:
        cfg = analysis_provider.bedrock_client().meta.config
        assert cfg.connect_timeout > 0 and cfg.read_timeout > 0
        assert cfg.retries["total_max_attempts"] == 1
    finally:
        analysis_provider.reset_client()


def test_no_module_builds_an_unconfigured_boto3_client():
    """Every client comes through aws_clients - except the Bedrock client,
    which needs SDK retries OFF so the per-frame request budget is exact and
    is asserted above to have finite timeouts."""
    import re
    from pathlib import Path

    backend_dir = Path(__file__).resolve().parent.parent
    allowed = {"aws_clients.py", "analysis_provider.py"}
    offenders = []
    for path in sorted(backend_dir.glob("*.py")):
        if path.name in allowed:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip().startswith("#") and re.search(r"boto3\.(client|resource)\(", line):
                offenders.append(f"{path.name}:{number}")
    assert not offenders, offenders


# ---------------------------------------------------------------------------
# startup recovery and development dispatch (carried over)
# ---------------------------------------------------------------------------

def test_startup_runs_the_recovery_sweep_and_survives_its_failure(fake_db, monkeypatch):
    calls = []

    async def sweep(dispatch=None, **_):
        calls.append(dispatch)
        raise RuntimeError("sweep broke")

    monkeypatch.setattr(pipeline, "recover_abandoned_jobs", sweep)
    monkeypatch.setenv("RECOVER_JOBS_ON_STARTUP", "true")
    with TestClient(app_module.app) as client:       # lifespan runs
        assert client.get("/health/live").status_code == 200
    assert len(calls) == 1


def test_startup_recovery_can_be_disabled(fake_db, monkeypatch):
    calls = []

    async def sweep(dispatch=None, **_):
        calls.append(1)
        return {}

    monkeypatch.setattr(pipeline, "recover_abandoned_jobs", sweep)
    monkeypatch.setenv("RECOVER_JOBS_ON_STARTUP", "false")
    with TestClient(app_module.app):
        pass
    assert calls == []


def test_inline_mode_runs_the_job_on_a_thread_and_worker_mode_does_not(fake_db, monkeypatch):
    import threading

    import video_routes

    started = []

    class FakeThread:
        def __init__(self, target, args=(), **_):
            started.append((target, args))

        def start(self):
            pass

    monkeypatch.setattr(threading, "Thread", FakeThread)
    for mode, expected in (("worker", 0), ("inline", 1)):
        started.clear()
        monkeypatch.setenv("JOB_EXECUTION_MODE", mode)
        config.reset_settings_cache()
        video_routes._dispatch_inline("vid_0000abcd")
        assert len(started) == expected, mode
    config.reset_settings_cache()
    assert started[0] == (pipeline.run_job, ("vid_0000abcd",))


def test_a_queue_write_failure_is_503_never_accepted(fake_db, fake_s3, monkeypatch):
    from pymongo.errors import ServerSelectionTimeoutError

    vid = seed_finalized_video("alice")["video_id"]
    alice = session_headers(fake_db, "alice")

    async def down(*_a, **_k):
        raise ServerSelectionTimeoutError("cluster-9 unreachable")

    monkeypatch.setattr(pipeline, "submit", down)
    client = TestClient(app_module.app, raise_server_exceptions=False)
    response = client.post(f"/videos/{vid}/analysis", headers=alice)
    assert response.status_code == 503 and "cluster-9" not in response.text


def test_a_slow_phase_is_logged_by_name(monkeypatch, caplog):
    """D-008 instrumentation: a phase that delays the sweeps names itself."""
    monkeypatch.setattr(worker_module, "SLOW_PHASE_SECONDS", 0)

    async def phase():
        await asyncio.sleep(0.01)
        return "done"

    with caplog.at_level("WARNING", logger="worker"):
        assert anyio.run(_worker()._timed, "workflow", phase()) == "done"
    assert "Worker phase workflow took" in caplog.text


def test_a_blocked_event_loop_is_logged(monkeypatch, caplog):
    import time as _time

    monkeypatch.setattr(worker_module, "LOOP_LAG_SECONDS", 0.2)

    async def scenario():
        watch = asyncio.create_task(_worker()._watch_loop_lag())
        await asyncio.sleep(0.05)
        _time.sleep(1.5)  # a synchronous call holding the loop
        await asyncio.sleep(0.1)
        watch.cancel()

    with caplog.at_level("WARNING", logger="worker"):
        anyio.run(scenario)
    assert "event loop was blocked" in caplog.text
