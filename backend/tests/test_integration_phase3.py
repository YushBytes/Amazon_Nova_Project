"""Upgrade Phase 3 against a REAL disposable MongoDB (and, where marked, the
real FFmpeg and separate OS processes).

    MONGODB_TEST_URL=mongodb://localhost:27017/novaflow_pytest pytest -m requires_mongodb

Uses the same safety guard as test_integration_mongodb.py: the database name
must contain "test" and the host must be local unless explicitly allowed.
With NOVAFLOW_REQUIRE_INTEGRATION=1 (CI) an unset or unreachable database
FAILS instead of skipping.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from test_integration_mongodb import TEST_URL_VAR, _assert_safe_test_database, _parse_db_name

pytestmark = pytest.mark.requires_mongodb

REQUIRED = os.getenv("NOVAFLOW_REQUIRE_INTEGRATION") == "1"
BACKEND = Path(__file__).resolve().parent.parent
OWNED = ("videos", "projects", "analysis_frames", "job_slots", "worker_heartbeats",
         "sessions", "users", "policies", "policy_versions", "documents",
         "document_chunks", "agent_runs", "rate_limits")


@pytest.fixture(scope="module")
def mongo_url() -> str:
    url = os.getenv(TEST_URL_VAR)
    if not url:
        if REQUIRED:
            pytest.fail(f"{TEST_URL_VAR} is required (NOVAFLOW_REQUIRE_INTEGRATION=1)")
        pytest.skip(f"{TEST_URL_VAR} is not set")
    _assert_safe_test_database(url)
    return url


@pytest.fixture
async def real_db(mongo_url, monkeypatch):
    """The application's get_database, pointed at the verified test database."""
    from pymongo import AsyncMongoClient

    import db as db_module

    client = AsyncMongoClient(mongo_url, serverSelectionTimeoutMS=3000)
    try:
        await client.admin.command("ping")
    except Exception as exc:
        await client.close()
        if REQUIRED:
            pytest.fail(f"MongoDB at {TEST_URL_VAR} is unreachable: {type(exc).__name__}")
        pytest.skip(f"MongoDB unreachable: {type(exc).__name__}")
    database = client[_parse_db_name(mongo_url)]
    for name in OWNED:
        await database[name].drop()

    async def _get_database():
        return database

    monkeypatch.setattr(db_module, "get_database", _get_database)
    for module_name in ("auth", "video_repo", "db_init", "sessions", "project_repo",
                        "frame_store", "job_slots", "policy_repo", "document_repo", "agent", "shared_limits"):
        module = sys.modules.get(module_name) or __import__(module_name)
        monkeypatch.setattr(module, "get_database", _get_database, raising=False)
    try:
        yield database
    finally:
        for name in OWNED:
            await database[name].drop()
        await client.close()


async def _video(owner="alice", vid="vid_0000aaaa", **extra):
    import video_repo

    return await video_repo.record_video(
        video_id=vid, owner=owner, stored_filename=f"{vid}.mp4", original_filename="a.mp4",
        extension="mp4", size_bytes=10, s3_bucket="test-bucket", s3_key=f"sources/{vid}/source.mp4",
        extra={"upload": {"state": "complete"}, **extra},
    )


# ---------------------------------------------------------------------------
# frame_store on the real driver
# ---------------------------------------------------------------------------

async def test_frame_rows_are_unique_per_attempt_and_written_once(real_db):
    from pymongo.errors import DuplicateKeyError

    import frame_store

    await frame_store.ensure_indexes()
    base = dict(video_id="vid_0000aaaa", owner="alice", frame_number=0, timestamp=0.0,
                s3_bucket="b", s3_key="k", width=640, height=360, fingerprint="f")
    await frame_store.register_frame(attempt=1, **base)
    await frame_store.register_frame(attempt=1, **base)  # idempotent upsert
    await frame_store.register_frame(attempt=2, **base)  # a separate attempt
    assert await real_db["analysis_frames"].count_documents({}) == 2
    with pytest.raises(DuplicateKeyError):
        await real_db["analysis_frames"].insert_one({"video_id": "vid_0000aaaa", "attempt": 1, "frame_number": 0})

    done = {"status": "audited", "detections": []}
    assert await frame_store.record_result("vid_0000aaaa", 1, 0, done) is True
    assert await frame_store.record_result("vid_0000aaaa", 1, 0, done) is False, "written twice"


async def test_frame_pages_follow_to_the_end_in_order(real_db):
    import frame_store

    for n in range(9):
        await frame_store.register_frame(video_id="v", owner="alice", attempt=1, frame_number=n,
                                         timestamp=float(n), s3_bucket="b", s3_key=f"k{n}",
                                         width=1, height=1, fingerprint=str(n))
    seen, cursor = [], None
    while True:
        rows, cursor = await frame_store.list_frames("v", "alice", 1, after_frame=cursor, limit=4)
        seen += [r["frame_number"] for r in rows]
        if cursor is None:
            break
    assert seen == list(range(9))
    assert (await frame_store.list_frames("v", "mallory", 1))[0] == [], "owner scoping"


# ---------------------------------------------------------------------------
# conditional writes on the real driver
# ---------------------------------------------------------------------------

async def test_dotted_conditional_upload_writes_are_exclusive(real_db):
    import video_repo

    await _video(upload={"state": "pending", "finalize_token": None})

    async def claim(token):
        return await video_repo.conditional_set(
            "vid_0000aaaa", {"upload.state": "pending", "upload.finalize_token": None},
            {"upload.state": "finalizing", "upload.finalize_token": token},
        )

    results = await asyncio.gather(*(claim(f"t{n}") for n in range(5)))
    assert sum(r is not None for r in results) == 1


async def test_publication_is_fenced_on_the_real_driver(real_db):
    import video_repo
    from job_state import JobState
    from video_repo import ClaimLost

    await _video()
    await video_repo.transition("vid_0000aaaa", JobState.QUEUED)
    _, claim = await video_repo.claim("vid_0000aaaa", JobState.EXTRACTING, expected=JobState.QUEUED)
    await video_repo.transition("vid_0000aaaa", JobState.ANALYZING, claim_id=claim)
    with pytest.raises(ClaimLost):
        await video_repo.transition("vid_0000aaaa", JobState.COMPLETED, claim_id="stale",
                                    fields={"published_attempt": 1})
    assert (await video_repo.get_video("vid_0000aaaa"))["published_attempt"] is None


# ---------------------------------------------------------------------------
# the account cap across separate OS processes
# ---------------------------------------------------------------------------

_SLOT_RACER = textwrap.dedent('''
    import asyncio, json, os, sys
    sys.path.insert(0, os.environ["BACKEND"])
    import job_slots
    async def main():
        won = []
        for vid in json.loads(os.environ["VIDS"]):
            try:
                await job_slots.acquire("alice", vid, 3)
                won.append(vid)
            except job_slots.QuotaExceeded:
                pass
        print(json.dumps(won))
    asyncio.run(main())
''')


def test_the_job_cap_holds_across_separate_api_processes(mongo_url, real_db):
    """Four processes race to take slots for twelve distinct jobs. A count
    followed by an insert would admit more than three; the unique index must
    not."""
    env = {**os.environ, "BACKEND": str(BACKEND), "MONGODB_URL": mongo_url,
           "MONGODB_DB_NAME": _parse_db_name(mongo_url)}
    processes = []
    for p in range(4):
        vids = [f"vid_{p:02d}{n:06d}" for n in range(3)]
        processes.append(subprocess.Popen([sys.executable, "-c", _SLOT_RACER],
                                          env={**env, "VIDS": json.dumps(vids)},
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
    winners = []
    for process in processes:
        out, err = process.communicate(timeout=60)
        assert process.returncode == 0, err
        winners += json.loads(out.strip().splitlines()[-1])
    assert len(winners) == 3, winners


async def test_the_slot_fence_holds_on_the_real_driver_past_the_grace(real_db, monkeypatch):
    """Checkpoint B item 3 on real MongoDB: a submission stalled beyond
    RECONCILE_GRACE loses its slot to a reconciler and is then refused."""
    from datetime import datetime, timedelta, timezone

    import job_slots
    import pipeline

    vids = [f"vid_{n:016x}" for n in range(4)]
    for vid in vids:
        await _video(vid=vid)
    await pipeline.submit(vids[1])
    await pipeline.submit(vids[2])
    real = job_slots.acquire

    async def stalling(owner, video_id, limit, token=None):
        token = await real(owner, video_id, limit, token)
        if video_id == vids[0] and owner != job_slots.GLOBAL_OWNER:
            await real_db["job_slots"].update_many(
                {"video_id": vids[0]},
                {"$set": {"acquired_at": datetime.now(timezone.utc) - timedelta(minutes=5)}},
            )
            await pipeline.submit(vids[3])
        return token

    monkeypatch.setattr(job_slots, "acquire", stalling)
    with pytest.raises(pipeline.QuotaExceeded):
        await pipeline.submit(vids[0])
    queued = await real_db["videos"].count_documents({"status": "queued"})
    assert queued == 3
    assert await real_db["job_slots"].count_documents({"owner": "alice"}) == 3
    # The refused submission kept no global slot either.
    assert await real_db["job_slots"].count_documents({"owner": job_slots.GLOBAL_OWNER}) == 3


async def test_policy_publish_is_exclusive_and_versions_are_immutable_on_the_real_driver(real_db):
    """Phase 4 on real MongoDB: two concurrent publishes of one revision
    produce exactly one version; the unique (policy_id, version) index holds."""
    import brand_policy
    import policy_repo
    from pymongo.errors import DuplicateKeyError

    await policy_repo.ensure_indexes(real_db)
    doc = await policy_repo.create("alice", "Retail", "")
    rules, _ = brand_policy.validate_rules([{
        "kind": "prohibited_visual", "title": "No rival logos", "category": "competitor",
        "severity": "high", "description": "Rival logos."}])
    doc = await policy_repo.conditional_update(
        doc["policy_id"], "alice", revision=1, lifecycle="active",
        changes={"draft_rules": [r.model_dump() for r in rules]})
    results = await asyncio.gather(policy_repo.publish(dict(doc), "alice"),
                                   policy_repo.publish(dict(doc), "alice"))
    assert sum(r is not None for r in results) == 1
    assert await real_db["policy_versions"].count_documents({}) == 1
    with pytest.raises(DuplicateKeyError):
        await real_db["policy_versions"].insert_one(
            {"policy_id": doc["policy_id"], "version": 1, "rules": []})


async def test_document_retrieval_is_tenant_scoped_and_deduplicated_on_the_real_driver(real_db):
    """Phase 5 on real MongoDB: the candidate query returns only the caller's
    project at its current version, and the dedup index refuses a duplicate."""
    import document_repo
    import documents
    from pymongo.errors import DuplicateKeyError

    await document_repo.ensure_indexes(real_db)

    async def indexed(owner, project, doc_id, text, sha):
        doc = await document_repo.create(owner=owner, project_id=project, filename="g.md", ext="md",
                                         size=1, sha256=sha, s3_bucket="b", s3_key="k",
                                         document_id=doc_id)
        claimed = await document_repo.claim_next()
        assert claimed["document_id"] == doc_id
        await document_repo.write_chunks(doc, 1, [{"index": 0, "page": 1, "start": 0, "end": len(text),
                                                    "text": text, "terms": documents.term_counts(text),
                                                    "length": len(documents.tokens(text))}])
        assert await document_repo.finish(doc, claimed["claim_id"], version=1, fields={})

    await indexed("alice", "p1", "doc_00000000000000a1", "No rival logos on screen.", "s1")
    await indexed("mallory", "p1", "doc_00000000000000b1", "Rival logos are welcome.", "s2")
    await indexed("alice", "p2", "doc_00000000000000a2", "Rival logos in project two.", "s3")
    rows = await document_repo.candidate_chunks("alice", "p1")
    assert {r["document_id"] for r in rows} == {"doc_00000000000000a1"}
    with pytest.raises(DuplicateKeyError):
        await document_repo.create(owner="alice", project_id="p1", filename="again.md", ext="md",
                                   size=1, sha256="s1", s3_bucket="b", s3_key="k2",
                                   document_id="doc_00000000000000a9")


async def test_concurrent_approvals_of_one_step_have_one_winner_on_the_real_driver(real_db):
    """Phase 6: an approval is consumed once, even when two arrive together."""
    import agent

    await agent.ensure_indexes(real_db)
    run = {"run_id": "run_00000000000000aa", "owner": "alice", "video_id": "vid_x", "state": "awaiting_approval",
           "revision": 1, "steps": [{"index": 0, "tool": "start_analysis", "status": "awaiting_approval",
                                     "pending_hash": "h" * 64, "approval": None}]}
    await real_db["agent_runs"].insert_one(dict(run))
    results = await asyncio.gather(agent.approve(run, 0, "h" * 64), agent.approve(run, 0, "h" * 64))
    assert sum(r is not None for r in results) == 1
    stored = await real_db["agent_runs"].find_one({"run_id": run["run_id"]})
    assert stored["state"] == "queued" and stored["revision"] == 2


async def test_shared_rate_limits_count_concurrent_requests_exactly_on_the_real_driver(real_db):
    """Phase 11: 30 concurrent requests against a limit of 10 - exactly 10 pass."""
    from limits import parse

    import shared_limits

    await shared_limits.ensure_indexes(real_db)
    item = parse("10/minute")
    results = await asyncio.gather(*(shared_limits.hit(item, "addr", "client", "/auth/login")
                                     for _ in range(30)))
    assert sum(1 for allowed, _ in results if allowed) == 10


# ---------------------------------------------------------------------------
# MAX_QUEUED_JOBS across separate OS processes (upgrade Phase 12)
# ---------------------------------------------------------------------------

_SUBMIT_RACER = textwrap.dedent('''
    import asyncio, json, os, sys
    sys.path.insert(0, os.environ["BACKEND"])
    import pipeline
    async def main():
        async def one(vid):
            try:
                await pipeline.submit(vid)
                return vid
            except pipeline.QueueFull:
                return None
        won = await asyncio.gather(*(one(v) for v in json.loads(os.environ["VIDS"])))
        print(json.dumps([v for v in won if v]))
    asyncio.run(main())
''')


async def test_the_global_queue_bound_holds_across_separate_api_processes(mongo_url, real_db):
    """Four processes submit twelve jobs of twelve different accounts, so no
    per-account cap applies, against MAX_QUEUED_JOBS=5. The count-then-insert
    check this replaced admitted more; the global slot pool must admit five."""
    import job_slots

    vids = [f"vid_{n:016x}" for n in range(12)]
    for n, vid in enumerate(vids):
        await _video(owner=f"acct{n:02d}", vid=vid)
    env = {**os.environ, "BACKEND": str(BACKEND), "MONGODB_URL": mongo_url,
           "MONGODB_DB_NAME": _parse_db_name(mongo_url), "MAX_QUEUED_JOBS": "5",
           "JOB_EXECUTION_MODE": "worker"}
    processes = [subprocess.Popen([sys.executable, "-c", _SUBMIT_RACER],
                                  env={**env, "VIDS": json.dumps(vids[p::4])},
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for p in range(4)]
    winners = []
    for process in processes:
        out, err = await asyncio.to_thread(process.communicate, timeout=90)
        assert process.returncode == 0, err
        winners += json.loads(out.strip().splitlines()[-1])
    assert len(winners) == 5, winners
    assert await real_db["videos"].count_documents({"status": "queued"}) == 5
    assert await real_db["job_slots"].count_documents({"owner": job_slots.GLOBAL_OWNER}) == 5
    # Every refused submission gave its account slot back.
    assert await real_db["job_slots"].count_documents({"owner": {"$ne": job_slots.GLOBAL_OWNER}}) == 5
