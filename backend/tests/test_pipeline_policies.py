"""Analysis against a pinned brand policy version (upgrade Phase 4): real
FFmpeg, in-memory S3 and MongoDB, the scripted provider. No AWS."""

from __future__ import annotations

import anyio
import pytest

import brand_policy
import frame_store
import pipeline
import policy_repo
import video_repo
from analysis_provider import FixtureProvider
from job_state import JobState
from media import make_video

pytestmark = pytest.mark.requires_ffmpeg

OWNER = "alice"
RULES = [
    {"kind": "prohibited_visual", "title": "No rival logos", "category": "competitor",
     "severity": "high", "description": "Any rival soft-drink logo."},
    {"kind": "required_visual", "title": "Show our wordmark", "category": "presence",
     "severity": "medium", "description": "Our red wordmark."},
    {"kind": "media", "title": "At most 2 s", "category": "format", "severity": "low",
     "check": "max_duration_seconds", "value": 2},
    {"kind": "audio_content", "title": "No profanity", "category": "language",
     "severity": "high", "description": "Spoken profanity."},
]


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    from media import ffmpeg_or_skip

    ffmpeg_or_skip()
    return make_video(tmp_path_factory.mktemp("media") / "clip.mp4", seconds=4).read_bytes()


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    import config

    monkeypatch.setattr(pipeline, "MONITOR_INTERVAL_SECONDS", 0.02)
    monkeypatch.setenv("RETRY_BACKOFF_SECONDS", "0")
    config.reset_settings_cache()
    yield
    config.reset_settings_cache()


async def _published_policy(rules=RULES, name="Retail"):
    doc = await policy_repo.create(OWNER, name, "")
    valid, issues = brand_policy.validate_rules(rules)
    assert not issues
    doc = await policy_repo.conditional_update(
        doc["policy_id"], OWNER, revision=1, lifecycle="active",
        changes={"draft_rules": [r.model_dump() for r in valid]})
    updated, version = await policy_repo.publish(doc, OWNER)
    return updated, version


async def _pin(project_id, policy_id, version):
    from db import get_database

    database = await get_database()
    await database["projects"].update_one(
        {"project_id": project_id},
        {"$set": {"policy": {"policy_id": policy_id, "version": version, "name": "Retail"}}})


def _setup(clip, fake_db):
    import project_repo
    from conftest import seed_finalized_video

    async def go():
        pid = (await project_repo.create(OWNER, "Launch", ""))["project_id"]
        policy, version = await _published_policy()
        await _pin(pid, policy["policy_id"], 1)
        vid = seed_finalized_video(OWNER, data=clip, project_id=pid)["video_id"]
        return pid, policy, version, vid

    return anyio.run(go)


def _run(vid):
    return anyio.run(lambda: pipeline.run_job_async(vid, provider=FixtureProvider("standard", 0)))


def test_analysis_uses_the_version_pinned_at_submission(clip, fake_db):
    pid, policy, v1, vid = _setup(clip, fake_db)
    anyio.run(pipeline.submit, vid)

    async def change_after_submit():
        # A newer version is published and assigned while the job is queued.
        doc = await policy_repo.get_owned(policy["policy_id"], OWNER)
        doc = await policy_repo.conditional_update(
            policy["policy_id"], OWNER, revision=doc["revision"], lifecycle="active",
            changes={"draft_rules": [dict(r, title="Changed") for r in v1["rules"]]})
        await policy_repo.publish(doc, OWNER)
        await _pin(pid, policy["policy_id"], 2)

    anyio.run(change_after_submit)
    assert _run(vid)["state"] == "completed"
    record = anyio.run(video_repo.get_video, vid)
    published = record["published"]
    assert published["policy"]["version"] == 1
    assert published["policy_version"].startswith(f"{policy['policy_id']}@v1#")
    assert published["prompt_version"] == brand_policy.TEMPLATE_VERSION
    assert [r["title"] for r in published["policy"]["rules"]][0] == "No rival logos"


def test_findings_cite_rule_ids_and_every_rule_gets_an_honest_outcome(clip, fake_db):
    _, _, v1, vid = _setup(clip, fake_db)
    anyio.run(pipeline.submit, vid)
    _run(vid)
    record = anyio.run(video_repo.get_video, vid)
    prohibited, required, media_rule, audio = (r["rule_id"] for r in v1["rules"])
    rows = anyio.run(frame_store.attempt_frames, vid, record["published_attempt"])
    cited = {d.get("rule_id") for r in rows for d in r.get("detections") or []}
    assert cited == {prohibited}
    checks = {c["rule_id"]: c["status"] for c in record["published"]["policy"]["rule_checks"]}
    assert checks == {prohibited: "findings", required: "observed",
                      media_rule: "failed", audio: "not_checked"}


def test_a_different_policy_version_never_reuses_a_frame(clip, fake_db):
    common = dict(record={"s3_etag": "e"}, source_sha256="s", frame_sha256="f",
                  frame_number=1, timestamp=0.0, provider=FixtureProvider("standard", 0))
    a = pipeline.frame_fingerprint(**common, prompt_version="t", policy_version="p@v1#aa")
    b = pipeline.frame_fingerprint(**common, prompt_version="t", policy_version="p@v2#bb")
    baseline = pipeline.frame_fingerprint(**common)
    assert len({a, b, baseline}) == 3


def test_a_missing_pinned_version_fails_the_job_instead_of_falling_back(clip, fake_db):
    _, policy, _, vid = _setup(clip, fake_db)
    anyio.run(pipeline.submit, vid)
    fake_db["policy_versions"].docs.clear()          # e.g. an operator restore went wrong
    assert _run(vid)["state"] == JobState.FAILED.value
    record = anyio.run(video_repo.get_video, vid)
    assert record["failed_stage"] == "policy" and record.get("published_attempt") is None


def test_an_unpinned_project_still_uses_the_baseline_policy(clip, fake_db):
    import project_repo
    from conftest import seed_finalized_video
    import prompts

    pid = anyio.run(project_repo.create, OWNER, "Plain", "")["project_id"]
    vid = seed_finalized_video(OWNER, data=clip, project_id=pid)["video_id"]
    anyio.run(pipeline.submit, vid)
    _run(vid)
    published = anyio.run(video_repo.get_video, vid)["published"]
    assert published["policy"] is None
    assert published["policy_version"] == prompts.POLICY_VERSION
    assert published["prompt_version"] == prompts.PROMPT_VERSION


def test_the_api_shows_the_pinned_policy_outcomes_and_finding_rules(clip, fake_db):
    from fastapi.testclient import TestClient

    import app as app_module
    from conftest import session_headers

    _, policy, v1, vid = _setup(clip, fake_db)
    anyio.run(pipeline.submit, vid)
    _run(vid)
    alice = session_headers(fake_db, OWNER)
    client = TestClient(app_module.app, raise_server_exceptions=False)
    result = client.get(f"/videos/{vid}", headers=alice).json()["result"]
    assert result["policy"]["policy_id"] == policy["policy_id"]
    assert {c["status"] for c in result["policy"]["rule_checks"]} == {
        "findings", "observed", "failed", "not_checked"}
    findings = client.get(f"/videos/{vid}/findings", headers=alice).json()["items"]
    assert findings and {f["rule_id"] for f in findings} == {v1["rules"][0]["rule_id"]}


def test_rule_outcomes_cite_the_projects_guideline_passages(clip, fake_db, fake_s3):
    """Phase 5: each rule is matched against the project's indexed guidelines
    (retrieval only, no model call); unrelated rules get no citation."""
    import document_ingest
    import document_repo
    from pdfs import GUIDELINES, make_pdf

    pid, policy, v1, vid = _setup(clip, fake_db)

    async def add_guidelines():
        data = make_pdf(GUIDELINES)
        key = document_ingest.document_key(pid, "doc_00000000000000aa", "pdf")
        fake_s3.put_object(Bucket="test-bucket", Key=key, Body=data)
        await document_repo.create(owner=OWNER, project_id=pid, filename="guide.pdf", ext="pdf",
                                   size=len(data), sha256="x", s3_bucket="test-bucket", s3_key=key,
                                   document_id="doc_00000000000000aa")
        assert await document_ingest.ingest_one()

    anyio.run(add_guidelines)
    anyio.run(pipeline.submit, vid)
    _run(vid)
    checks = {c["rule_id"]: c for c in
              anyio.run(video_repo.get_video, vid)["published"]["policy"]["rule_checks"]}
    rival = checks[v1["rules"][0]["rule_id"]]["evidence"]   # "No rival logos ... soft-drink logo"
    assert rival and rival[0]["filename"] == "guide.pdf" and rival[0]["page"] in (1, 2)
    profanity = checks[v1["rules"][3]["rule_id"]]["evidence"]  # nothing about profanity
    assert profanity == []


def test_a_retrieval_failure_never_fails_a_complete_analysis(clip, fake_db, monkeypatch):
    import document_routes

    _, _, _, vid = _setup(clip, fake_db)

    async def broken(*_a, **_k):
        raise RuntimeError("index unavailable")

    monkeypatch.setattr(document_routes, "search", broken)
    anyio.run(pipeline.submit, vid)
    assert _run(vid)["state"] == "completed"
    policy = anyio.run(video_repo.get_video, vid)["published"]["policy"]
    assert policy["guidance_unavailable"] is True
    assert all("evidence" not in c for c in policy["rule_checks"])


def test_issues_consolidate_the_published_findings_for_the_owner_only(clip, fake_db):
    """ADR 0030: one issue per object and time range, the rule's own words as the
    reason, the failed file rule as its own issue, and 404 for another account."""
    from fastapi.testclient import TestClient

    import app as app_module
    from conftest import session_headers

    _, _, v1, vid = _setup(clip, fake_db)
    anyio.run(pipeline.submit, vid)
    _run(vid)
    client = TestClient(app_module.app, raise_server_exceptions=False)
    alice = session_headers(fake_db, OWNER)
    body = client.get(f"/videos/{vid}/issues", headers=alice).json()
    findings = client.get(f"/videos/{vid}/findings", headers=alice).json()["items"]
    visual = [i for i in body["issues"] if i["source"] == "visual"]
    assert visual and len(visual) <= len(findings)         # never more issues than findings
    assert sum(len(i["findings"]) for i in visual) == len(findings)  # nothing dropped
    assert visual[0]["why_it_matters"].startswith("Your rule “No rival logos”")
    assert visual[0]["frame_url"] and visual[0]["needs_review"]
    assert any(i["source"] == "file" and i["certainty"] == "measured" for i in body["issues"])
    mallory = session_headers(fake_db, "mallory")
    assert client.get(f"/videos/{vid}/issues", headers=mallory).status_code == 404
    assert client.get(f"/videos/{vid}/issues").status_code == 401
