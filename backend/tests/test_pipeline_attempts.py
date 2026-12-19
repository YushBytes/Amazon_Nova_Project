"""The Phase 3 pipeline end to end: real FFmpeg, in-memory S3 and MongoDB.

Every case runs `pipeline.run_job_async` over a REAL generated MP4 - probing,
extraction and frame storage are genuine - with the inference adapter replaced
by an explicitly scripted provider. Nothing here touches AWS or Bedrock.

The properties under test are the ones Checkpoint A's approval made
mandatory: a published result survives every failed, cancelled, interrupted or
stale attempt; publication requires every frame audited and persisted; reuse
needs a complete input-identity match and records its provenance; the account
slot is taken and released correctly.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import anyio
import pytest

import analysis_provider
import config
import frame_store
import job_slots
import pipeline
import video_repo
from analysis_provider import FixtureProvider, Outcome
from detections import failed_analysis, parse_frame_analysis
from job_state import JobState
from media import make_corrupt, make_video, requires_ffmpeg

pytestmark = pytest.mark.requires_ffmpeg

OWNER = "alice"


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    from media import ffmpeg_or_skip

    ffmpeg_or_skip()
    return make_video(tmp_path_factory.mktemp("media") / "clip.mp4", seconds=4).read_bytes()


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(pipeline, "MONITOR_INTERVAL_SECONDS", 0.02)
    monkeypatch.setenv("RETRY_BACKOFF_SECONDS", "0")
    config.reset_settings_cache()
    yield
    config.reset_settings_cache()


def _project(owner=OWNER):
    import project_repo

    return anyio.run(project_repo.create, owner, "Spring launch", "")["project_id"]


def _queued(clip, *, owner=OWNER, project=True):
    """A finalized video, submitted (attempt 1, holding a job slot)."""
    from conftest import seed_finalized_video

    pid = _project(owner) if project else None
    vid = seed_finalized_video(owner, data=clip, project_id=pid)["video_id"]
    anyio.run(pipeline.submit, vid)
    return vid


def _run(vid, provider=None):
    return anyio.run(lambda: pipeline.run_job_async(vid, provider=provider or FixtureProvider("standard", 0)))


def _record(vid):
    return anyio.run(video_repo.get_video, vid)


def _rows(fake_db, vid, attempt=None):
    return sorted(
        (d for d in fake_db["analysis_frames"].docs
         if d["video_id"] == vid and (attempt is None or d["attempt"] == attempt)),
        key=lambda d: (d["attempt"], d["frame_number"]),
    )


class Counting(FixtureProvider):
    """The fixture, counting real (billed-equivalent) calls."""

    def __init__(self, scenario="standard", on_call=None):
        super().__init__(scenario, 0)
        self.calls = 0
        self.lock = threading.Lock()
        self.on_call = on_call

    def analyze(self, image_bytes, context):
        with self.lock:
            self.calls += 1
            n = self.calls
        if self.on_call:
            self.on_call(n, context)
        return super().analyze(image_bytes, context)


def _retire_slots(fake_db):
    return [d for d in fake_db["job_slots"].docs]


def _account_slots(fake_db):
    """The per-account pool; every account slot has a global twin (Phase 12)."""
    import job_slots

    return [d for d in fake_db["job_slots"].docs if d["owner"] != job_slots.GLOBAL_OWNER]


# ---------------------------------------------------------------------------
# the happy path
# ---------------------------------------------------------------------------

@requires_ffmpeg
def test_a_job_completes_and_publishes_its_attempt(clip, fake_db, fake_s3):
    vid = _queued(clip)
    result = _run(vid)
    assert result["state"] == "completed"

    record = _record(vid)
    assert record["status"] == "completed"
    assert record["published_attempt"] == 1
    assert record["published"]["provider"] == "fixture"
    assert record["published"]["frames_analyzed"] == 4
    assert record["media"]["width"] == 640 and record["media"]["has_audio"] is True
    assert len(record["source_sha256"]) == 64

    rows = _rows(fake_db, vid, 1)
    assert [r["frame_number"] for r in rows] == [0, 1, 2, 3]
    assert all(r["status"] == "audited" for r in rows)
    assert all(r["s3_key"].startswith(f"frames/{vid}/a1/") for r in rows)
    assert all(fake_s3.has("test-bucket", r["s3_key"]) for r in rows)
    # Frame 1 carries the scripted finding with a box; frame 2 one without.
    assert rows[1]["detections"][0]["bounding_box"] == [float(v) for v in analysis_provider.FIXTURE_BOX]
    assert "bounding_box" not in rows[2]["detections"][0]
    # The fixture consumed no tokens and says so: usage is unknown, not zero.
    assert record["usage"]["input_tokens"] is None
    assert record["usage"]["provider_calls"] == 4
    assert _retire_slots(fake_db) == [], "a terminal job must release its slot"


@requires_ffmpeg
def test_the_temporary_directory_is_removed(clip, fake_db, fake_s3, monkeypatch):
    import tempfile

    made = []
    real = tempfile.mkdtemp

    def spy(*args, **kwargs):
        made.append(real(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(tempfile, "mkdtemp", spy)
    _run(_queued(clip))
    assert made and not any(Path(p).exists() for p in made)


# ---------------------------------------------------------------------------
# a published result survives every unsuccessful attempt
# ---------------------------------------------------------------------------

@requires_ffmpeg
def test_a_failed_retry_cannot_replace_the_published_result(clip, fake_db, fake_s3):
    vid = _queued(clip)
    _run(vid)
    published_rows = [dict(r) for r in _rows(fake_db, vid, 1)]

    anyio.run(lambda: pipeline.submit(vid, allow_retry=True))
    assert _run(vid, FixtureProvider("fail", 0))["state"] == "failed"

    record = _record(vid)
    assert record["published_attempt"] == 1, "a failed attempt was published"
    assert [dict(r) for r in _rows(fake_db, vid, 1)] == published_rows
    assert all(fake_s3.has("test-bucket", r["s3_key"]) for r in published_rows)


@requires_ffmpeg
def test_a_cancelled_retry_cannot_replace_the_published_result(clip, fake_db, fake_s3):
    vid = _queued(clip)
    _run(vid)
    anyio.run(lambda: pipeline.submit(vid, allow_retry=True))

    async def scenario():
        slow = Counting(on_call=lambda n, c: __import__("time").sleep(0.15))
        task = asyncio.create_task(pipeline.run_job_async(vid, provider=slow))
        while (await video_repo.get_video(vid)).get("status") != "analyzing":
            await asyncio.sleep(0.01)
        await pipeline.cancel(vid, OWNER)
        return await task, slow.calls

    result, calls = anyio.run(scenario)
    record = _record(vid)
    assert result["state"] == "cancelled" and record["status"] == "cancelled"
    assert record["published_attempt"] == 1
    assert calls < 4, "work continued after the cancellation"
    assert record["cancel_reason"] == "cancelled"
    assert _retire_slots(fake_db) == []


@requires_ffmpeg
def test_a_stale_worker_cannot_publish(clip, fake_db, fake_s3):
    """Recovery hands the job to someone else mid-run (the claim changes).
    The original worker must stop and write nothing visible."""
    vid = _queued(clip)

    def steal(n, _ctx):
        if n == 1:
            for doc in fake_db["videos"].docs:
                if doc["video_id"] == vid:
                    doc["claim_id"] = "someone-else"
        __import__("time").sleep(0.1)

    result = _run(vid, Counting(on_call=steal))
    record = _record(vid)
    assert result.get("skipped") and result["reason"] == "claim_lost"
    assert record.get("published_attempt") is None
    assert record["status"] == "analyzing", "the stale worker changed the job's state"


@requires_ffmpeg
def test_publication_requires_every_frame(clip, fake_db, fake_s3):
    """One permanently failing frame -> failed, nothing published."""

    class OneBad(FixtureProvider):
        def analyze(self, image_bytes, context):
            if context.frame_number == 2:
                return Outcome(analysis=failed_analysis("ValidationException"), provider="fixture",
                               model_id=self.model_id, calls=1, failure_code="ValidationException")
            return super().analyze(image_bytes, context)

    vid = _queued(clip)
    _run(vid, OneBad("standard", 0))
    record = _record(vid)
    assert record["status"] == "failed"
    assert record["error_summary"] == "1 of 4 frames could not be analysed."
    assert record.get("published_attempt") is None


# ---------------------------------------------------------------------------
# retryable failures, reuse and its provenance
# ---------------------------------------------------------------------------

class Throttled(FixtureProvider):
    """Frames >= 2 exhaust their per-frame budget on throttling (retryable)."""

    def analyze(self, image_bytes, context):
        if context.frame_number >= 2:
            return Outcome(analysis=failed_analysis("ThrottlingException"), provider="fixture",
                           model_id=self.model_id, calls=3, failure_code="ThrottlingException",
                           retryable=True)
        return super().analyze(image_bytes, context)


@requires_ffmpeg
def test_a_retryable_failure_requeues_and_the_rerun_reuses_audited_frames(clip, fake_db, fake_s3):
    vid = _queued(clip)
    first = _run(vid, Throttled("standard", 0))
    assert first["state"] == "queued" and first["retry_scheduled"]
    record = _record(vid)
    assert record["attempt"] == 2 and record["status"] == "queued"
    assert job_slots and _retire_slots(fake_db), "a retry keeps the account slot"

    counting = Counting()
    assert _run(vid, counting)["state"] == "completed"
    record = _record(vid)
    assert record["published_attempt"] == 2
    assert counting.calls == 2, "frames 0 and 1 were re-billed"
    reused = [r for r in _rows(fake_db, vid, 2) if r.get("reused_from_attempt")]
    assert [r["frame_number"] for r in reused] == [0, 1]
    assert all(r["reused_from_attempt"] == 1 and r["provider_calls"] == 0 for r in reused)
    assert record["published"]["frames_reused"] == 2
    # Superseded attempt rows are gone once attempt 2 is published.
    assert _rows(fake_db, vid, 1) == []


@requires_ffmpeg
def test_an_interrupted_attempt_is_reused_after_recovery(clip, fake_db, fake_s3):
    """A worker loses its lease after two frames (as a crash would); the
    recovered attempt reuses exactly those, billing only the rest."""
    vid = _queued(clip)

    def lose_lease_after_two(n, _ctx):
        if n == 2:
            for doc in fake_db["videos"].docs:
                if doc["video_id"] == vid:
                    doc["claim_id"] = "recovered-elsewhere"
                    doc["lease_expires_at"] = None
        __import__("time").sleep(0.08)

    _run(vid, Counting(on_call=lose_lease_after_two))
    audited_first = [r["frame_number"] for r in _rows(fake_db, vid, 1) if r["status"] == "audited"]
    assert 2 <= len(audited_first) < 4

    # Recovery: the job looks abandoned and is requeued as attempt 2.
    record = _record(vid)
    assert anyio.run(video_repo.reclaim, record)["attempt"] == 2

    counting = Counting()
    _run(vid, counting)
    assert counting.calls == 4 - len(audited_first)
    assert _record(vid)["published"]["frames_reused"] == len(audited_first)


@requires_ffmpeg
def test_a_changed_input_identity_is_never_reused(clip, fake_db, fake_s3, monkeypatch):
    vid = _queued(clip)
    _run(vid, Throttled("standard", 0))
    monkeypatch.setenv("FRAME_MAX_EDGE", "320")  # preprocessing changed
    config.reset_settings_cache()
    counting = Counting()
    _run(vid, counting)
    assert counting.calls == 4, "a frame produced differently was reused"


@requires_ffmpeg
def test_a_failed_or_malformed_frame_is_never_reused(clip, fake_db, fake_s3):
    vid = _queued(clip)
    _run(vid, FixtureProvider("fail_first_attempt", 0))
    assert _record(vid)["status"] == "failed"
    anyio.run(lambda: pipeline.submit(vid, allow_retry=True))
    counting = Counting("fail_first_attempt")
    _run(vid, counting)
    assert counting.calls == 4
    assert _record(vid)["published"]["frames_reused"] == 0


# ---------------------------------------------------------------------------
# source integrity, validation, archive
# ---------------------------------------------------------------------------

@requires_ffmpeg
def test_a_source_replaced_after_finalization_is_refused(clip, fake_db, fake_s3):
    """The finalized identity (ETag/VersionId) is what the worker reads."""
    vid = _queued(clip)
    record = _record(vid)
    fake_s3.objects[(record["s3_bucket"], record["s3_key"])] = b"replaced after acceptance"
    record_doc = next(d for d in fake_db["videos"].docs if d["video_id"] == vid)
    record_doc["s3_version_id"] = None  # exercise the IfMatch check alone
    assert _run(vid)["state"] == "failed"
    assert "no longer matches" in _record(vid)["error_summary"]


@requires_ffmpeg
def test_a_corrupt_upload_fails_validation_permanently(clip, fake_db, fake_s3, tmp_path):
    from conftest import seed_finalized_video

    source = tmp_path / "ok.mp4"
    source.write_bytes(clip)
    bad = make_corrupt(tmp_path / "bad.mp4", source).read_bytes()
    vid = seed_finalized_video(OWNER, data=bad, project_id=_project())["video_id"]
    anyio.run(pipeline.submit, vid)
    _run(vid)
    record = _record(vid)
    assert record["status"] == "failed" and record["failed_stage"] == "validation"
    assert _rows(fake_db, vid) == []


@requires_ffmpeg
def test_an_overlong_video_fails_before_any_frame(clip, fake_db, fake_s3, monkeypatch):
    monkeypatch.setenv("MAX_VIDEO_DURATION_SECONDS", "2")
    vid = _queued(clip)
    _run(vid)
    assert _record(vid)["failed_stage"] == "validation"
    assert _rows(fake_db, vid) == []


@requires_ffmpeg
def test_archiving_the_project_stops_a_running_job(clip, fake_db, fake_s3):
    vid = _queued(clip)
    pid = _record(vid)["project_id"]

    def archive(n, _ctx):
        if n == 1:
            for doc in fake_db["projects"].docs:
                if doc["project_id"] == pid:
                    doc["lifecycle"] = "archived"
        __import__("time").sleep(0.1)

    counting = Counting(on_call=archive)
    _run(vid, counting)
    record = _record(vid)
    assert record["status"] == "cancelled" and record["cancel_reason"] == "archived"
    assert counting.calls < 4
    assert record.get("published_attempt") is None


@requires_ffmpeg
def test_a_job_whose_project_was_archived_while_queued_never_starts(clip, fake_db, fake_s3):
    vid = _queued(clip)
    for doc in fake_db["projects"].docs:
        doc["lifecycle"] = "archived"
    counting = Counting()
    _run(vid, counting)
    assert counting.calls == 0
    assert _record(vid)["status"] == "cancelled"


# ---------------------------------------------------------------------------
# the lease is renewed for the whole job (defect D-5)
# ---------------------------------------------------------------------------

@requires_ffmpeg
def test_the_lease_is_renewed_during_a_slow_extraction(clip, fake_db, fake_s3, monkeypatch):
    import extractor

    monkeypatch.setattr(video_repo, "lease_seconds", lambda: 3)
    real = extractor.extract_frames

    def slow(*args, **kwargs):
        __import__("time").sleep(2.5)
        return real(*args, **kwargs)

    monkeypatch.setattr(extractor, "extract_frames", slow)
    beats = []
    real_heartbeat = video_repo.heartbeat

    async def spy(video_id, claim_id):
        beats.append(video_id)
        return await real_heartbeat(video_id, claim_id)

    monkeypatch.setattr(video_repo, "heartbeat", spy)
    assert _run(_queued(clip))["state"] == "completed"
    assert beats, "no lease renewal happened while extraction ran"


# ---------------------------------------------------------------------------
# submission rules
# ---------------------------------------------------------------------------

def test_an_unfinished_upload_cannot_be_submitted(fake_db):
    anyio.run(lambda: video_repo.record_video(
        video_id="vid_00000001", owner=OWNER, stored_filename="vid_00000001.mp4",
        original_filename="a.mp4", extension="mp4", size_bytes=None,
        extra={"upload": {"state": "pending"}},
    ))
    with pytest.raises(pipeline.UploadNotComplete):
        anyio.run(pipeline.submit, "vid_00000001")


def test_an_archived_project_refuses_submission(fake_db, fake_s3):
    from conftest import seed_finalized_video

    pid = _project()
    vid = seed_finalized_video(OWNER, project_id=pid)["video_id"]
    for doc in fake_db["projects"].docs:
        doc["lifecycle"] = "archived"
    with pytest.raises(pipeline.ProjectArchived):
        anyio.run(pipeline.submit, vid)


def test_the_account_cap_refuses_a_fourth_active_job(fake_db, fake_s3):
    from conftest import seed_finalized_video

    pid = _project()
    vids = [seed_finalized_video(OWNER, project_id=pid)["video_id"] for _ in range(4)]
    for vid in vids[:3]:
        anyio.run(pipeline.submit, vid)
    with pytest.raises(pipeline.QuotaExceeded):
        anyio.run(pipeline.submit, vids[3])
    assert _record(vids[3])["status"] == "uploaded"
    # Cancelling one frees its slot for the fourth.
    anyio.run(pipeline.cancel, vids[0], OWNER)
    anyio.run(pipeline.submit, vids[3])


def test_concurrent_submissions_never_exceed_the_cap(fake_db, fake_s3):
    from conftest import seed_finalized_video

    pid = _project()
    vids = [seed_finalized_video(OWNER, project_id=pid)["video_id"] for _ in range(8)]

    async def race():
        async def one(v):
            try:
                await pipeline.submit(v)
                return True
            except pipeline.QuotaExceeded:
                return False
        return await asyncio.gather(*(one(v) for v in vids))

    assert sum(anyio.run(race)) == 3
    assert len(_account_slots(fake_db)) == 3


def test_a_stale_slot_is_reconciled(fake_db, fake_s3):
    """A slot whose job already ended (a missed release) is freed on demand."""
    from conftest import seed_finalized_video

    pid = _project()
    vids = [seed_finalized_video(OWNER, project_id=pid)["video_id"] for _ in range(4)]
    for vid in vids[:3]:
        anyio.run(pipeline.submit, vid)
    from datetime import datetime, timedelta, timezone

    # The job ends through the real terminal transition, but its slot's
    # release is lost (a crash between the two writes).
    anyio.run(lambda: video_repo.transition(vids[0], JobState.FAILED))
    for slot in fake_db["job_slots"].docs:
        slot["acquired_at"] = datetime.now(timezone.utc) - timedelta(minutes=5)
    anyio.run(pipeline.submit, vids[3])
    assert {d["video_id"] for d in fake_db["job_slots"].docs} == set(vids[1:])


def test_a_freshly_taken_slot_is_never_reconciled_away(fake_db, fake_s3):
    """The window between taking a slot and writing `queued`: the holder is
    not active yet, but its slot must not be stolen."""
    import job_slots
    from conftest import seed_finalized_video

    pid = _project()
    vids = [seed_finalized_video(OWNER, project_id=pid)["video_id"] for _ in range(4)]
    for vid in vids[:3]:
        anyio.run(job_slots.acquire, OWNER, vid, 3)  # slots taken, jobs still `uploaded`
    with pytest.raises(job_slots.QuotaExceeded):
        anyio.run(job_slots.acquire, OWNER, vids[3], 3)


def test_cancel_of_a_finished_job_is_refused(fake_db, fake_s3):
    from conftest import seed_finalized_video

    vid = seed_finalized_video(OWNER)["video_id"]
    with pytest.raises(pipeline.PipelineError):
        anyio.run(pipeline.cancel, vid, OWNER)


# ---------------------------------------------------------------------------
# the job-slot fence is time-independent (Checkpoint B review item 3)
# ---------------------------------------------------------------------------

def _age_slots(fake_db, video_id=None, minutes=5):
    from datetime import datetime, timedelta, timezone

    for slot in fake_db["job_slots"].docs:
        if video_id is None or slot["video_id"] == video_id:
            slot["acquired_at"] = datetime.now(timezone.utc) - timedelta(minutes=minutes)


def test_a_submission_stalled_past_the_grace_cannot_over_admit(fake_db, fake_s3, monkeypatch):
    """A takes a slot, then stalls longer than RECONCILE_GRACE before writing
    `queued`. D reconciles A's slot away meanwhile. When A resumes it must be
    refused: the account never holds more than 3 active jobs."""
    from conftest import seed_finalized_video

    pid = _project()
    a, b, c, d = (seed_finalized_video(OWNER, project_id=pid)["video_id"] for _ in range(4))
    anyio.run(pipeline.submit, b)
    anyio.run(pipeline.submit, c)
    real = job_slots.acquire

    async def stalling(owner, video_id, limit, token=None):
        token = await real(owner, video_id, limit, token)
        if video_id == a and owner != job_slots.GLOBAL_OWNER:
            _age_slots(fake_db, a)               # A's stall outlasts the grace...
            await pipeline.submit(d)             # ...and D reconciles its slot away
        return token

    monkeypatch.setattr(job_slots, "acquire", stalling)
    with pytest.raises(pipeline.QuotaExceeded):
        anyio.run(pipeline.submit, a)
    active = [doc["video_id"] for doc in fake_db["videos"].docs if doc.get("status") == "queued"]
    assert sorted(active) == sorted([b, c, d])
    assert len(_account_slots(fake_db)) == 3
    assert _record(a)["status"] == "uploaded"


def test_a_submitter_that_died_holding_a_slot_is_reconciled_after_the_grace(fake_db, fake_s3):
    """Interruption: the slot was taken, `queued` was never written."""
    from conftest import seed_finalized_video

    pid = _project()
    vids = [seed_finalized_video(OWNER, project_id=pid)["video_id"] for _ in range(4)]
    anyio.run(lambda: job_slots.acquire(OWNER, vids[0], 3))   # then the process died
    for vid in vids[1:3]:
        anyio.run(pipeline.submit, vid)
    with pytest.raises(pipeline.QuotaExceeded):
        anyio.run(pipeline.submit, vids[3])     # within the grace: not reclaimed
    _age_slots(fake_db, vids[0])
    anyio.run(pipeline.submit, vids[3])
    assert {s["video_id"] for s in fake_db["job_slots"].docs} == set(vids[1:])


def test_a_long_running_jobs_slot_is_never_revoked(fake_db, fake_s3):
    """Age alone never frees a slot whose job holds it."""
    from conftest import seed_finalized_video

    pid = _project()
    vids = [seed_finalized_video(OWNER, project_id=pid)["video_id"] for _ in range(4)]
    for vid in vids[:3]:
        anyio.run(pipeline.submit, vid)
    for doc in fake_db["videos"].docs:
        if doc["video_id"] == vids[0]:
            doc["status"] = "analyzing"         # running for a long time
    _age_slots(fake_db, minutes=600)
    with pytest.raises(pipeline.QuotaExceeded):
        anyio.run(pipeline.submit, vids[3])
    assert len(_account_slots(fake_db)) == 3


# ---------------------------------------------------------------------------
# failure paths carried over from the former e2e/analyzer suites
# ---------------------------------------------------------------------------

@requires_ffmpeg
def test_a_completion_write_failure_is_never_reported_as_success(clip, fake_db, fake_s3, monkeypatch):
    vid = _queued(clip)
    real = video_repo.transition

    async def failing(video_id, target, **kwargs):
        if target is JobState.COMPLETED:
            raise RuntimeError("write lost")
        return await real(video_id, target, **kwargs)

    monkeypatch.setattr(video_repo, "transition", failing)
    assert _run(vid)["state"] == "failed"
    record = _record(vid)
    assert record["status"] == "failed" and record.get("published_attempt") is None
    assert record["error_summary"] == "Results could not be saved."


@requires_ffmpeg
def test_a_frame_storage_outage_retries_then_fails_when_attempts_run_out(clip, fake_db, fake_s3):
    vid = _queued(clip)
    fake_s3.fail_put = "SlowDown"
    first = _run(vid)
    assert first["state"] == "queued" and first["retry_scheduled"]
    for doc in fake_db["videos"].docs:
        if doc["video_id"] == vid:
            doc["attempt"] = pipeline.MAX_ATTEMPTS  # the last attempt
            doc["not_before"] = None
    assert _run(vid)["state"] == "failed"
    assert "No attempts remain" in _record(vid)["error_summary"]


@requires_ffmpeg
def test_analysis_content_is_never_logged(clip, fake_db, fake_s3, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    _run(_queued(clip))
    assert "Scripted test finding" not in caplog.text
    assert "Scripted test-provider output" not in caplog.text



@requires_ffmpeg
def test_a_cleanup_lost_to_a_dead_worker_is_finished_by_the_sweep(clip, fake_db, fake_s3, monkeypatch):
    """A worker can die after publishing but before deleting superseded rows
    (CI caught it). `cleanup_pending` survives, and the sweep finishes it -
    deleting only attempts OLDER than the published one."""
    vid = _queued(clip)
    _run(vid)
    rows = [d for d in fake_db["analysis_frames"].docs if d["video_id"] == vid]
    for d in list(rows):                          # an older and a newer stray attempt
        fake_db["analysis_frames"].docs.append({**d, "attempt": 0})
        fake_db["analysis_frames"].docs.append({**d, "attempt": 5, "status": "audited"})
    for d in fake_db["videos"].docs:
        if d["video_id"] == vid:
            d["cleanup_pending"] = True
    assert anyio.run(pipeline.sweep_superseded) == 1
    attempts = {d["attempt"] for d in fake_db["analysis_frames"].docs if d["video_id"] == vid}
    assert attempts == {1, 5}                     # newer unpublished rows stay reusable
    assert _record(vid)["cleanup_pending"] is False
    assert anyio.run(pipeline.sweep_superseded) == 0



def test_a_full_global_queue_refuses_new_work_with_a_retry_hint(fake_db, fake_s3, monkeypatch):
    """Phase 11 backpressure: 503 + Retry-After, nothing queued, no slot kept."""
    from fastapi.testclient import TestClient

    import app as app_module
    from conftest import seed_finalized_video, session_headers

    monkeypatch.setenv("MAX_QUEUED_JOBS", "2")
    monkeypatch.setenv("JOB_EXECUTION_MODE", "worker")
    config.reset_settings_cache()
    pid = _project()
    vids = [seed_finalized_video(OWNER, project_id=pid)["video_id"] for _ in range(3)]
    for vid in vids[:2]:
        anyio.run(pipeline.submit, vid)
    with pytest.raises(pipeline.QueueFull):
        anyio.run(pipeline.submit, vids[2])
    alice = session_headers(fake_db, OWNER)
    r = TestClient(app_module.app, raise_server_exceptions=False).post(
        f"/videos/{vids[2]}/analysis", headers=alice)
    assert r.status_code == 503 and r.json()["code"] == "queue_full"
    assert r.headers["Retry-After"] == "60"
    assert _record(vids[2])["status"] == "uploaded"
    assert {s["video_id"] for s in fake_db["job_slots"].docs} == set(vids[:2])
