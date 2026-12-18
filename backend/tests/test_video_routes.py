"""Project video library, findings, evidence frames and analysis actions
(upgrade Phase 3). MongoDB and S3 are the in-memory fakes."""

from __future__ import annotations

import anyio
import pytest
from fastapi.testclient import TestClient

import app as app_module
import config
from conftest import seed_finalized_video, seed_published_frame, session_headers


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


@pytest.fixture
def mallory(fake_db):
    return session_headers(fake_db, "mallory")


def _project(owner="alice", lifecycle="active", agent=None):
    import project_repo
    from conftest import _CURRENT_FAKE_DB

    pid = anyio.run(project_repo.create, owner, "Launch", "")["project_id"]
    for d in _CURRENT_FAKE_DB[0]["projects"].docs:
        if d["project_id"] == pid:
            d["lifecycle"] = lifecycle
            if agent:
                d["legacy"] = {"agent_id": agent}
    return pid


def _finding(category="competitor_branding", level="high", box=(120.0, 560.0, 420.0, 900.0), **extra):
    item = {"category": category, "category_key": category, "description": "d", **extra}
    if level:
        item["risk_level"] = level
    if box:
        item["bounding_box"] = list(box)
    return item


# ---------------------------------------------------------------------------
# library
# ---------------------------------------------------------------------------

def test_a_project_lists_only_the_callers_videos_newest_first(client, alice, fake_db):
    pid = _project()
    first = seed_finalized_video("alice", project_id=pid)["video_id"]
    second = seed_finalized_video("alice", project_id=pid)["video_id"]
    seed_finalized_video("alice", project_id=_project())  # another project
    for d in fake_db["videos"].docs:
        if d["video_id"] == first:
            d["created_at"] = d["created_at"].replace(year=2025)
    body = client.get(f"/projects/{pid}/videos", headers=alice).json()
    assert [v["video_id"] for v in body["items"]] == [second, first]


def test_the_library_pages_without_omission(client, alice):
    pid = _project()
    made = {seed_finalized_video("alice", project_id=pid)["video_id"] for _ in range(7)}
    seen, cursor = [], None
    while True:
        url = f"/projects/{pid}/videos?limit=3" + (f"&cursor={cursor}" if cursor else "")
        body = client.get(url, headers=alice).json()
        seen += [v["video_id"] for v in body["items"]]
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert sorted(seen) == sorted(made) and len(seen) == len(set(seen))


def test_a_bad_cursor_is_a_clean_400(client, alice):
    response = client.get(f"/projects/{_project()}/videos?cursor=garbage!!", headers=alice)
    assert response.status_code == 400 and response.json()["code"] == "invalid_cursor"


def test_another_users_project_library_is_404(client, mallory):
    assert client.get(f"/projects/{_project()}/videos", headers=mallory).status_code == 404


def test_an_assigned_agent_reads_the_project_but_sees_no_owner_videos(client, fake_db):
    """Videos are private to their uploader even inside a readable project."""
    pid = _project(agent="agent7")
    seed_finalized_video("alice", project_id=pid)
    agent = session_headers(fake_db, "agent7", role="agent")
    body = client.get(f"/projects/{pid}/videos", headers=agent).json()
    assert body["items"] == []


def test_unassigned_videos_are_listed_and_can_be_assigned_once(client, alice, mallory):
    legacy = seed_finalized_video("alice")["video_id"]
    assert [v["video_id"] for v in client.get("/videos/unassigned", headers=alice).json()["items"]] == [legacy]

    pid = _project()
    moved = client.post(f"/videos/{legacy}/project", json={"project_id": pid}, headers=alice)
    assert moved.status_code == 200 and moved.json()["project_id"] == pid
    again = client.post(f"/videos/{legacy}/project", json={"project_id": _project()}, headers=alice)
    assert again.status_code == 409
    assert client.post(f"/videos/{legacy}/project", json={"project_id": pid},
                       headers=mallory).status_code == 404


def test_assignment_into_an_archived_project_is_refused(client, alice):
    legacy = seed_finalized_video("alice")["video_id"]
    response = client.post(f"/videos/{legacy}/project",
                           json={"project_id": _project(lifecycle="archived")}, headers=alice)
    assert response.status_code == 409


def test_concurrent_assignment_lands_exactly_once(fake_db):
    import asyncio

    import video_repo

    legacy = seed_finalized_video("alice")["video_id"]
    a, b = _project(), _project()

    async def race():
        return await asyncio.gather(video_repo.assign_project(legacy, "alice", a),
                                    video_repo.assign_project(legacy, "alice", b))

    results = anyio.run(race)
    assert sum(r is not None for r in results) == 1


# ---------------------------------------------------------------------------
# one video: truthful metadata, result and cost
# ---------------------------------------------------------------------------

def test_an_unanalysed_video_has_no_result_and_no_invented_metadata(client, alice):
    vid = seed_finalized_video("alice", project_id=_project())["video_id"]
    body = client.get(f"/videos/{vid}", headers=alice).json()
    assert body["result"] is None
    assert body["media"] is None, "duration/dimensions are unknown until probed"
    assert body["job"]["state"] == "uploaded"
    assert body["playback_url"] and "access_token=" in body["playback_url"]
    assert "s3_key" not in body and "s3_bucket" not in str(body)


def test_the_result_is_labelled_when_it_came_from_the_test_provider(client, alice):
    vid = seed_finalized_video("alice", project_id=_project())["video_id"]
    seed_published_frame(vid, "alice", detections=[_finding()], provider="fixture")
    body = client.get(f"/videos/{vid}", headers=alice).json()
    assert body["result"]["is_test_provider"] is True
    findings = client.get(f"/videos/{vid}/findings", headers=alice).json()
    assert findings["is_test_provider"] is True


def test_cost_is_unknown_without_operator_prices(client, alice, fake_db):
    vid = seed_finalized_video("alice")["video_id"]
    seed_published_frame(vid, "alice")
    for d in fake_db["videos"].docs:
        if d["video_id"] == vid:
            d["published"]["usage"] = {"provider_calls": 4, "calls_without_usage": 0,
                                        "input_tokens": 4000, "output_tokens": 400, "reused_frames": 0}
    usage = client.get(f"/videos/{vid}", headers=alice).json()["result"]["usage"]
    assert usage["cost"] == {"basis": "unknown", "estimated_usd": None}


def test_cost_is_estimated_only_from_operator_prices(client, alice, fake_db, monkeypatch):
    monkeypatch.setenv("BEDROCK_PRICE_INPUT_PER_1K", "0.001")
    monkeypatch.setenv("BEDROCK_PRICE_OUTPUT_PER_1K", "0.004")
    config.reset_settings_cache()
    try:
        vid = seed_finalized_video("alice")["video_id"]
        seed_published_frame(vid, "alice")
        for d in fake_db["videos"].docs:
            if d["video_id"] == vid:
                d["published"]["usage"] = {"provider_calls": 4, "calls_without_usage": 0,
                                            "input_tokens": 4000, "output_tokens": 500, "reused_frames": 0}
        cost = client.get(f"/videos/{vid}", headers=alice).json()["result"]["usage"]["cost"]
        assert cost == {"basis": "operator_prices", "estimated_usd": 0.006}
    finally:
        config.reset_settings_cache()


def test_a_timed_out_call_makes_cost_unknown(client, alice, fake_db, monkeypatch):
    """A request with unknown usage may have been billed; no estimate."""
    monkeypatch.setenv("BEDROCK_PRICE_INPUT_PER_1K", "0.001")
    monkeypatch.setenv("BEDROCK_PRICE_OUTPUT_PER_1K", "0.004")
    config.reset_settings_cache()
    try:
        vid = seed_finalized_video("alice")["video_id"]
        seed_published_frame(vid, "alice")
        for d in fake_db["videos"].docs:
            if d["video_id"] == vid:
                d["published"]["usage"] = {"provider_calls": 5, "calls_without_usage": 1,
                                            "input_tokens": 4000, "output_tokens": 500, "reused_frames": 0}
        cost = client.get(f"/videos/{vid}", headers=alice).json()["result"]["usage"]["cost"]
        assert cost["basis"] == "unknown"
    finally:
        config.reset_settings_cache()


# ---------------------------------------------------------------------------
# findings
# ---------------------------------------------------------------------------

def test_findings_are_empty_and_unpublished_before_a_result_exists(client, alice):
    vid = seed_finalized_video("alice")["video_id"]
    body = client.get(f"/videos/{vid}/findings", headers=alice).json()
    assert body == {**body, "published": False, "items": []}


def test_findings_carry_evidence_and_never_invent_a_box(client, alice):
    vid = seed_finalized_video("alice")["video_id"]
    seed_published_frame(vid, "alice", frame_number=2, timestamp=2.0,
                         detections=[_finding(), _finding("unsafe_content", level=None, box=None)])
    items = client.get(f"/videos/{vid}/findings", headers=alice).json()["items"]
    assert items[0]["bounding_box"] == [120.0, 560.0, 420.0, 900.0]
    assert items[0]["frame_width"] == 640 and items[0]["timestamp"] == 2.0
    assert items[1]["bounding_box"] is None
    assert items[1]["severity"] is None, "an unreported severity stays unreported"
    assert items[0]["finding_id"] == "1:2:0"
    assert "/frames/2/image?access_token=" in items[0]["frame_url"]


def test_findings_filter_by_category_and_severity(client, alice):
    vid = seed_finalized_video("alice")["video_id"]
    seed_published_frame(vid, "alice", detections=[
        _finding("competitor_branding", "high"), _finding("offensive_text", "low"),
        _finding("unsafe_content", None),
    ])
    def ask(q):
        return [f["category_key"] for f in client.get(f"/videos/{vid}/findings?{q}", headers=alice).json()["items"]]
    assert ask("category=offensive_text") == ["offensive_text"]
    assert ask("severity=high&severity=low") == ["competitor_branding", "offensive_text"]
    assert ask("severity=unreported") == ["unsafe_content"]


def test_paging_through_findings_returns_every_finding(client, alice, fake_db, monkeypatch):
    import video_routes

    monkeypatch.setattr(video_routes, "FINDING_PAGE_FRAMES", 2)
    vid = seed_finalized_video("alice")["video_id"]
    for n in range(5):
        seed_published_frame(vid, "alice", frame_number=n, timestamp=float(n),
                             detections=[_finding()] if n % 2 == 0 else [])
    seen, cursor = [], None
    while True:
        url = f"/videos/{vid}/findings" + (f"?cursor={cursor}" if cursor is not None else "")
        body = client.get(url, headers=alice).json()
        seen += [f["frame_number"] for f in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == [0, 2, 4]


def test_findings_come_only_from_the_published_attempt(client, alice, fake_db):
    vid = seed_finalized_video("alice")["video_id"]
    seed_published_frame(vid, "alice", detections=[_finding("competitor_branding")])
    fake_db["analysis_frames"].insert_raw({
        "video_id": vid, "owner": "alice", "attempt": 2, "frame_number": 3, "status": "audited",
        "timestamp": 3.0, "detections": [_finding("offensive_text")],
    })
    keys = [f["category_key"] for f in client.get(f"/videos/{vid}/findings", headers=alice).json()["items"]]
    assert keys == ["competitor_branding"]


# ---------------------------------------------------------------------------
# evidence frames (media token)
# ---------------------------------------------------------------------------

def _frame_url(client, headers, vid):
    return client.get(f"/videos/{vid}/findings", headers=headers).json()["items"][0]["frame_url"]


def test_an_evidence_frame_is_served_to_its_owner(client, alice, fake_s3):
    vid = seed_finalized_video("alice")["video_id"]
    seed_published_frame(vid, "alice", detections=[_finding()])
    fake_s3.seed("test-bucket", f"frames/{vid}/a1/frame_0003.jpg", b"\xff\xd8jpeg\xff\xd9")
    url = _frame_url(client, alice, vid).split("8000", 1)[1]
    response = client.get(url)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in response.headers["cache-control"]


def test_an_evidence_frame_needs_a_token_for_that_video_and_a_live_session(client, alice, fake_db, fake_s3):
    from conftest import media_token_for

    vid = seed_finalized_video("alice")["video_id"]
    other = seed_finalized_video("alice")["video_id"]
    seed_published_frame(vid, "alice", detections=[_finding()])
    fake_s3.seed("test-bucket", f"frames/{vid}/a1/frame_0003.jpg", b"\xff\xd8x\xff\xd9")
    assert client.get(f"/videos/{vid}/frames/3/image").status_code == 401
    wrong = media_token_for("alice", other)
    assert client.get(f"/videos/{vid}/frames/3/image?access_token={wrong}").status_code == 404
    mallory = media_token_for("mallory", vid)
    assert client.get(f"/videos/{vid}/frames/3/image?access_token={mallory}").status_code == 404
    token = media_token_for("alice", vid)
    for doc in fake_db["sessions"].docs:
        doc["revoked_at"] = doc["created_at"]
    assert client.get(f"/videos/{vid}/frames/3/image?access_token={token}").status_code == 401


def test_an_unpublished_attempts_frame_is_not_served(client, alice, fake_db, fake_s3):
    from conftest import media_token_for

    vid = seed_finalized_video("alice")["video_id"]
    fake_db["analysis_frames"].insert_raw({
        "video_id": vid, "owner": "alice", "attempt": 1, "frame_number": 0,
        "status": "audited", "s3_bucket": "test-bucket", "s3_key": "frames/x.jpg",
    })
    token = media_token_for("alice", vid)
    assert client.get(f"/videos/{vid}/frames/0/image?access_token={token}").status_code == 404


# ---------------------------------------------------------------------------
# analysis actions
# ---------------------------------------------------------------------------

def test_start_retry_and_cancel_follow_the_state_machine(client, alice):
    vid = seed_finalized_video("alice", project_id=_project())["video_id"]
    assert client.post(f"/videos/{vid}/analysis/retry", headers=alice).status_code == 409
    started = client.post(f"/videos/{vid}/analysis", headers=alice)
    assert started.status_code == 200 and started.json()["job"]["state"] == "queued"
    again = client.post(f"/videos/{vid}/analysis", headers=alice)
    assert again.status_code == 409 and again.json()["code"] == "analysis_running"
    cancelled = client.post(f"/videos/{vid}/analysis/cancel", headers=alice)
    assert cancelled.status_code == 200 and cancelled.json()["job"]["state"] == "cancelled"
    assert cancelled.json()["job"]["retry_available"] is True
    retried = client.post(f"/videos/{vid}/analysis/retry", headers=alice)
    assert retried.status_code == 200 and retried.json()["job"]["attempt"] == 2
    assert client.post(f"/videos/{vid}/analysis/cancel", headers=alice).status_code == 200
    assert client.post(f"/videos/{vid}/analysis/cancel", headers=alice).status_code == 409


def test_cancelling_a_running_job_flags_it_for_the_worker(client, alice, fake_db):
    vid = seed_finalized_video("alice")["video_id"]
    client.post(f"/videos/{vid}/analysis", headers=alice)
    for d in fake_db["videos"].docs:
        if d["video_id"] == vid:
            d["status"] = "analyzing"
    body = client.post(f"/videos/{vid}/analysis/cancel", headers=alice).json()
    assert body["job"]["state"] == "analyzing" and body["job"]["cancel_requested"] is True


def test_the_account_cap_answers_429(client, alice):
    pid = _project()
    vids = [seed_finalized_video("alice", project_id=pid)["video_id"] for _ in range(4)]
    for vid in vids[:3]:
        assert client.post(f"/videos/{vid}/analysis", headers=alice).status_code == 200
    response = client.post(f"/videos/{vids[3]}/analysis", headers=alice)
    assert response.status_code == 429 and response.json()["code"] == "quota_exceeded"


def test_an_archived_project_refuses_analysis_but_still_reads(client, alice, fake_db):
    pid = _project()
    vid = seed_finalized_video("alice", project_id=pid)["video_id"]
    seed_published_frame(vid, "alice", detections=[_finding()])
    for d in fake_db["projects"].docs:
        d["lifecycle"] = "archived"
    for d in fake_db["videos"].docs:
        d["status"] = "completed"
    assert client.post(f"/videos/{vid}/analysis/retry", headers=alice).status_code == 409
    assert client.get(f"/videos/{vid}/findings", headers=alice).json()["items"]
    assert client.get(f"/projects/{pid}/videos", headers=alice).status_code == 200


def test_an_unfinished_upload_cannot_be_analysed(client, alice, fake_s3):
    pid = _project()
    body = client.post(f"/projects/{pid}/videos", json={"filename": "a.mp4", "size_bytes": 10},
                       headers=alice).json()
    response = client.post(f"/videos/{body['video']['video_id']}/analysis", headers=alice)
    assert response.status_code == 409 and response.json()["code"] == "upload_not_complete"


def test_responses_are_not_cached(client, alice):
    vid = seed_finalized_video("alice")["video_id"]
    assert client.get(f"/videos/{vid}", headers=alice).headers["cache-control"] == "no-store"



@pytest.mark.parametrize("stage,retryable", [("validation", False), ("source", False),
                                             ("analysis", True), ("persistence", True)])
def test_retry_is_not_offered_for_a_permanent_input_failure(client, alice, fake_db, stage, retryable):
    vid = seed_finalized_video("alice")["video_id"]
    for d in fake_db["videos"].docs:
        if d["video_id"] == vid:
            d.update(status="failed", attempt=1, failed_stage=stage)
    assert client.get(f"/videos/{vid}", headers=alice).json()["job"]["retry_available"] is retryable
