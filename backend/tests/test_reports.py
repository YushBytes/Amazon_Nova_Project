"""Project reports and analytics (upgrade Phase 10): aggregation against known
fixtures, snapshot integrity, CSV safety, authorization and ranges. In-memory
MongoDB with seeded published results."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

import anyio
import pytest
from fastapi.testclient import TestClient

import app as app_module
import reports
from conftest import seed_finalized_video, seed_published_frame, session_headers


@pytest.fixture
def client(fake_db, fake_s3):
    return TestClient(app_module.app, raise_server_exceptions=False)


@pytest.fixture
def alice(fake_db):
    return session_headers(fake_db, "alice")


def _project(client, headers, name="Launch"):
    return client.post("/projects", json={"name": name}, headers=headers).json()["project_id"]


def _published(fake_db, owner, pid, *, findings, when, provider="fixture", usage=None, name="clip.mp4"):
    vid = seed_finalized_video(owner, filename=name, project_id=pid)["video_id"]
    for number, dets in enumerate(findings):
        seed_published_frame(vid, owner, frame_number=number, detections=dets, attempt=1,
                             timestamp=float(number), provider=provider)
    for d in fake_db["videos"].docs:
        if d["video_id"] == vid:
            d.update(status="completed", published_attempt=1, published={
                "attempt": 1, "published_at": when, "provider": provider, "model_id": "m",
                "prompt_version": "baseline-v1", "policy_version": "baseline-policy-v1",
                "frames_analyzed": len(findings), "detections": sum(len(f) for f in findings),
                "usage": usage or {"provider_calls": len(findings), "calls_without_usage": 0,
                                   "input_tokens": None, "output_tokens": None,
                                   "reused_frames": 0}})
    return vid


def det(cat="competitor_branding", sev="high"):
    return {"category": cat, "category_key": cat, "description": "d", "risk_level": sev}


NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def test_a_report_aggregates_exactly_what_is_stored(client, alice, fake_db):
    pid = _project(client, alice)
    _published(fake_db, "alice", pid, findings=[[det()], [det("unsafe_content", "medium")], []],
               when=NOW)
    _published(fake_db, "alice", pid, findings=[[det(), det(sev=None)]], when=NOW,
               provider="bedrock", usage={"provider_calls": 1, "calls_without_usage": 0,
                                          "input_tokens": 3000, "output_tokens": 200,
                                          "reused_frames": 0})
    seed_finalized_video("alice", project_id=pid)                  # not analysed
    r = client.post(f"/projects/{pid}/reports", headers=alice)
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["totals"]["videos"] == 3 and rep["totals"]["analysed"] == 2
    assert rep["totals"]["findings"] == 4
    assert rep["findings_by_category"] == {"competitor_branding": 3, "unsafe_content": 1}
    assert rep["findings_by_severity"] == {"high": 2, "medium": 1, "low": 0, "unreported": 1}
    assert rep["totals"]["test_provider_results"] == 1
    assert rep["totals"]["tokens_known"] is False               # one result reported no tokens
    assert rep["totals"]["estimated_cost_usd"] is None          # unknown, never 0
    statuses = sorted(v["status"] for v in rep["videos"])
    assert statuses == ["analysed", "analysed", "uploaded"]
    assert "not a legal or regulatory certification" in rep["limitations"]


def test_a_snapshot_is_immutable_and_traceable(client, alice, fake_db):
    pid = _project(client, alice)
    _published(fake_db, "alice", pid, findings=[[det()]], when=NOW)
    first = client.post(f"/projects/{pid}/reports", headers=alice).json()
    _published(fake_db, "alice", pid, findings=[[det()]], when=NOW)     # data changes later
    again = client.get(f"/reports/{first['report_id']}", headers=alice).json()
    assert again["totals"] == first["totals"] and again["content_sha256"] == first["content_sha256"]
    second = client.post(f"/projects/{pid}/reports", headers=alice).json()
    assert second["content_sha256"] != first["content_sha256"]
    listed = client.get(f"/projects/{pid}/reports", headers=alice).json()["items"]
    assert [x["report_id"] for x in listed] == [second["report_id"], first["report_id"]]


def test_csv_export_neutralises_formulas_and_carries_the_hash(client, alice, fake_db):
    pid = _project(client, alice)
    _published(fake_db, "alice", pid, findings=[[det()]], when=NOW, name="=HYPERLINK(\"x\").mp4")
    rep = client.post(f"/projects/{pid}/reports", headers=alice).json()
    r = client.get(f"/reports/{rep['report_id']}/export.csv", headers=alice)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "no-store" in r.headers["cache-control"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][3] == rep["content_sha256"]
    filenames = [row[1] for row in rows[4:]]
    assert filenames == ["'=HYPERLINK(\"x\").mp4"]
    assert "access_token" not in r.text


@pytest.mark.parametrize("value,expected", [("=1+1", "'=1+1"), ("+x", "'+x"), ("-2", "'-2"),
                                            ("@sum", "'@sum"), ("\tx", "'\tx"), ("ok", "ok"),
                                            (None, ""), (3, "3")])
def test_csv_cell(value, expected):
    assert reports.csv_cell(value) == expected


def test_reports_are_private(client, alice, fake_db):
    pid = _project(client, alice)
    rep = client.post(f"/projects/{pid}/reports", headers=alice).json()
    mallory = session_headers(fake_db, "mallory")
    for path in (f"/reports/{rep['report_id']}", f"/reports/{rep['report_id']}/export.csv",
                 f"/projects/{pid}/reports", f"/projects/{pid}/analytics"):
        assert client.get(path, headers=mallory).status_code == 404, path
    assert client.post(f"/projects/{pid}/reports", headers=mallory).status_code == 404
    assert client.get("/reports/rpt_bad", headers=alice).status_code == 404


def test_analytics_counts_by_utc_day_and_respects_the_range(client, alice, fake_db):
    pid = _project(client, alice)
    _published(fake_db, "alice", pid, findings=[[det()], [det()]], when=NOW)
    _published(fake_db, "alice", pid, findings=[[det("offensive_text", "low")]],
               when=NOW - timedelta(days=2))
    _published(fake_db, "alice", pid, findings=[[det()]], when=NOW - timedelta(days=60))
    r = client.get(f"/projects/{pid}/analytics", params={"start": "2026-12-15", "end": "2026-12-18"},
                   headers=alice).json()
    assert r["timezone"] == "UTC" and r["videos_analysed"] == 2
    by_day = {d["date"]: d for d in r["per_day"]}
    assert list(by_day) == ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]
    assert by_day["2026-12-18"] == {"date": "2026-12-18", "analysed": 1, "findings": 2}
    assert by_day["2026-12-16"]["findings"] == 1 and by_day["2026-12-17"]["analysed"] == 0
    assert r["findings_by_severity"] == {"high": 2, "medium": 0, "low": 1, "unreported": 0}
    assert r["usage"]["input_tokens"] is None and r["usage"]["videos_without_token_counts"] == 2


@pytest.mark.parametrize("params", [{"start": "2026-12-18", "end": "2026-12-01"},
                                    {"start": "2025-01-01", "end": "2026-12-18"}])
def test_invalid_ranges_are_refused(client, alice, params):
    pid = _project(client, alice)
    assert client.get(f"/projects/{pid}/analytics", params=params, headers=alice).status_code == 422


def test_the_report_count_is_bounded(client, alice, monkeypatch):
    monkeypatch.setattr(reports, "MAX_REPORTS_PER_PROJECT", 1)
    pid = _project(client, alice)
    assert client.post(f"/projects/{pid}/reports", headers=alice).status_code == 201
    assert client.post(f"/projects/{pid}/reports", headers=alice).status_code == 409


def test_a_v2_report_lists_issues_with_evidence_links_only_at_view_time(client, alice, fake_db):
    """ADR 0030: issues per video; frame links carry a media token, so they are
    added when the report is viewed and never stored in the hashed snapshot."""
    pid = _project(client, alice)
    box = [100, 100, 400, 400]
    vid = _published(fake_db, "alice", pid, when=NOW,
                     findings=[[{**det(), "bounding_box": box}], [{**det(), "bounding_box": box}]])
    rep = client.post(f"/projects/{pid}/reports", headers=alice).json()
    assert rep["schema_version"] == "report-v2"
    video = next(v for v in rep["videos"] if v["video_id"] == vid)
    assert len(video["issues"]) == 1 and video["issues"][0]["time_label"] == "0:00–0:01"
    assert video["issues"][0]["frame_url"] and video["issues"][0]["correction"] is None
    assert rep["totals"]["issues"] == 1 and rep["totals"]["issues_resolved"] == 0
    stored = next(d for d in fake_db["reports"].docs if d["report_id"] == rep["report_id"])
    assert "access_token" not in str(stored) and "frame_url" not in str(stored)
    again = client.get(f"/reports/{rep['report_id']}", headers=alice).json()
    assert again["content_sha256"] == rep["content_sha256"]
    assert again["videos"][0]["issues"][0]["frame_url"]


def test_a_v1_snapshot_still_reads(client, alice, fake_db):
    pid = _project(client, alice)
    _published(fake_db, "alice", pid, findings=[[det()]], when=NOW)
    rep = client.post(f"/projects/{pid}/reports", headers=alice).json()
    stored = next(d for d in fake_db["reports"].docs if d["report_id"] == rep["report_id"])
    for video in stored["videos"]:
        for key in ("issues", "issues_truncated", "set_aside", "issue_counts"):
            video.pop(key, None)
    stored["schema_version"] = "report-v1"
    old = client.get(f"/reports/{rep['report_id']}", headers=alice)
    assert old.status_code == 200 and old.json()["videos"][0]["issues"] == []


def test_a_corrected_output_is_listed_under_its_source_and_not_counted_as_an_advert(client, alice, fake_db):
    pid = _project(client, alice)
    box = [100, 100, 400, 400]
    src = _published(fake_db, "alice", pid, when=NOW, findings=[[{**det(), "bounding_box": box}]])
    out = _published(fake_db, "alice", pid, when=NOW, name="clip (corrected).mp4",
                     findings=[[{**det(), "bounding_box": box}]])
    for d in fake_db["videos"].docs:
        if d["video_id"] == out:
            d.update(is_remediated_output=True, derived_from_video_id=src)
    rep = client.post(f"/projects/{pid}/reports", headers=alice).json()
    assert rep["totals"]["issues"] == 1 and rep["totals"]["corrected_versions"] == 1
    output = next(v for v in rep["videos"] if v["video_id"] == out)
    assert output["corrected_from"] == src and len(output["issues"]) == 1
