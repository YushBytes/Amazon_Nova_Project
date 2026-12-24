"""Project compliance reports and analytics (upgrade Phase 10, ADR 0016).

A REPORT is an immutable snapshot built from persisted, owner-scoped records
at one instant: for each video in the project, the PUBLISHED result's
provenance (attempt, provider, model, prompt, policy version, sampling
coverage), its findings by category and severity, its policy outcomes, its
remediation and verification states, and its usage. Nothing is inferred: a
video with no published result is "not analysed", unknown cost is unknown,
and nothing in a report is a legal certification. Each snapshot carries the
SHA-256 of its own content, so an export can be traced back to it.

ANALYTICS aggregate the same records over a UTC date range, server-side,
from bounded indexed queries (at most MAX_VIDEOS videos per project).

Exports: CSV, with every cell that starts with = + - @ tab or CR prefixed by
an apostrophe (formula-injection defence). Media is never embedded or linked
by token in an export.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from db import get_database

COLLECTION = "reports"
MAX_VIDEOS = 200
MAX_REPORTS_PER_PROJECT = 100
# report-v2 (ADR 0030) adds each video's reviewable issues and rule outcomes;
# report-v1 snapshots stay readable and keep their hashes.
SCHEMA_VERSION = "report-v2"
# Bounded so a snapshot stays small; a truncated list says so.
MAX_ISSUES_PER_VIDEO = 50
LIMITATIONS = (
    "Generated from NovaFlow's stored analysis results. Findings are model judgments on "
    "sampled frames; frames between samples were not examined, and 'no findings' is not a "
    "compliance guarantee. Results from the scripted test provider are labelled and are not "
    "model output. Costs are estimates from operator-set prices where shown; otherwise "
    "unknown. This report is not a legal or regulatory certification."
)
SEVERITIES = ("high", "medium", "low")


def _utc(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _iso(value) -> str | None:
    value = _utc(value)
    return value.isoformat() if isinstance(value, datetime) else None


async def _videos(owner: str, project_id: str) -> list[dict]:
    database = await get_database()
    cursor = database["videos"].find({"owner": owner, "project_id": project_id}).sort(
        [("created_at", -1), ("video_id", -1)]).limit(MAX_VIDEOS)
    return [v async for v in cursor]


async def _published_rows(video: dict) -> list[dict]:
    import frame_store

    attempt = video.get("published_attempt")
    if attempt is None:
        return []
    rows = await frame_store.attempt_frames(video["video_id"], int(attempt))
    return [r for r in rows
            if r.get("owner") in (None, video.get("owner")) and r.get("status") == "audited"]


_ISSUE_FIELDS = ("issue_id", "source", "title", "rule_title", "time_label", "severity", "severity_source", "seen_in", "observed_by",
                 "observed", "why_it_matters", "certainty", "certainty_basis",
                 "recommended_action", "needs_review")
_DEAD = {"superseded", "rejected", "cancelled"}


def _report_issues(rows: list[dict], published: dict, rems: list[dict]) -> dict:
    """The video's issues as stored in the snapshot: no URLs, no tokens."""
    import issues as issue_model
    from remediation_state import coerce, stage_label

    built = issue_model.build(rows, published.get("policy"), published)
    latest: dict = {}
    for r in sorted(rems, key=lambda r: _utc(r.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc),
                    reverse=True):
        key = (r.get("frame_number"), r.get("detection_index"))
        if str(r.get("state")) not in _DEAD and key not in latest:
            latest[key] = r

    def slim(item: dict) -> dict:
        out = {k: item.get(k) for k in _ISSUE_FIELDS}
        ev = item.get("evidence")
        out["evidence"] = ({"frame_number": ev["frame_number"], "timestamp": ev["timestamp"],
                            "bounding_box": ev.get("bounding_box")} if ev else None)
        found = [latest[(f["frame_number"], f["detection_index"])] for f in item["findings"]
                 if (f["frame_number"], f["detection_index"]) in latest]
        if found:
            state = coerce(found[0].get("state"))
            out["correction"] = {"state": state.value, "stage": stage_label(state),
                                 "is_compliance_claim": state.is_compliance_claim}
        else:
            out["correction"] = None
        return out

    active = built["issues"]
    return {"issues": [slim(i) for i in active[:MAX_ISSUES_PER_VIDEO]],
            "issues_truncated": len(active) > MAX_ISSUES_PER_VIDEO,
            "set_aside": len(built["set_aside"]), "issue_counts": built["counts"]}


async def _published_findings(video: dict, rows: list[dict] | None = None) -> list[dict]:
    rows = rows if rows is not None else await _published_rows(video)
    out = []
    for row in rows:
        for det in row.get("detections") or []:
            out.append({"category": det.get("category_key") or "other",
                        "severity": det.get("risk_level"), "rule_id": det.get("rule_id"),
                        "timestamp": float(row.get("timestamp") or 0)})
    return out


async def _remediations(owner: str, video_ids: list[str]) -> dict[str, list[dict]]:
    if not video_ids:
        return {}
    database = await get_database()
    out: dict[str, list[dict]] = defaultdict(list)
    async for r in database["remediations"].find({"owner": owner, "video_id": {"$in": video_ids}}):
        out[r["video_id"]].append(r)
    return out


def _cost(usage: dict | None, provider: str | None = None) -> dict:
    import config

    if provider == "ollama" and usage:
        return {"basis": "local", "estimated_usd": 0.0}

    settings = config.get_settings()
    prices = (settings.bedrock_price_input_per_1k, settings.bedrock_price_output_per_1k)
    if (not usage or None in prices or usage.get("input_tokens") is None
            or usage.get("calls_without_usage")):
        return {"basis": "unknown", "estimated_usd": None}
    est = usage["input_tokens"] / 1000 * prices[0] + (usage.get("output_tokens") or 0) / 1000 * prices[1]
    return {"basis": "operator_prices", "estimated_usd": round(est, 6)}


def _severity_counts(findings: list[dict]) -> dict[str, int]:
    counts = Counter(f.get("severity") if f.get("severity") in SEVERITIES else "unreported"
                     for f in findings)
    return {k: counts.get(k, 0) for k in (*SEVERITIES, "unreported")}


async def build_snapshot(owner: str, project: dict) -> dict:
    videos = await _videos(owner, project["project_id"])
    remediations = await _remediations(owner, [v["video_id"] for v in videos])
    rows = []
    totals = Counter()
    by_category: Counter = Counter()
    by_severity: Counter = Counter()
    usage_known = True
    for video in videos:
        published = video.get("published") or {}
        analysed = video.get("published_attempt") is not None
        frame_rows = await _published_rows(video) if analysed else []
        findings = await _published_findings(video, frame_rows) if analysed else []
        cats = Counter(f["category"] for f in findings)
        sev = _severity_counts(findings)
        by_category.update(cats)
        by_severity.update(sev)
        usage = published.get("usage") if analysed else None
        cost = _cost(usage, published.get("provider"))
        if analysed and (not usage or usage.get("input_tokens") is None):
            usage_known = False
        rems = remediations.get(video["video_id"], [])
        rem_states = Counter(r.get("state") for r in rems)
        policy = published.get("policy") or {}
        review = (_report_issues(frame_rows, published, rems) if analysed
                  else {"issues": [], "issues_truncated": False, "set_aside": 0,
                        "issue_counts": {s: 0 for s in SEVERITIES}})
        titles = {r["rule_id"]: r for r in policy.get("rules", [])}
        rows.append({
            "video_id": video["video_id"],
            "filename": video.get("original_filename") or video["video_id"],
            # A corrected output names its source (ADR 0030) so a report reads
            # as adverts and their corrections, not as unrelated videos.
            "corrected_from": video.get("derived_from_video_id") if video.get("is_remediated_output") else None,
            "status": "analysed" if analysed else (video.get("status") or "unknown"),
            "published_attempt": video.get("published_attempt"),
            "published_at": _iso(published.get("published_at")),
            "provider": published.get("provider"),
            "is_test_provider": published.get("provider") == "fixture",
            "model_id": published.get("model_id"),
            "prompt_version": published.get("prompt_version"),
            "policy_version": published.get("policy_version"),
            "policy_name": policy.get("name"),
            "duration_seconds": (video.get("media") or {}).get("duration_seconds"),
            "frames_analyzed": published.get("frames_analyzed"),
            "sampling": {k: (published.get("sampling") or {}).get(k)
                         for k in ("profile", "fixed", "scene", "max_gap_seconds")}
            if published.get("sampling") else None,
            "findings": len(findings),
            "findings_by_category": dict(cats),
            "findings_by_severity": sev,
            "rule_checks": [{"rule_id": c["rule_id"], "status": c["status"],
                             "title": (titles.get(c["rule_id"]) or {}).get("title"),
                             "kind": c.get("kind"), "detail": c.get("detail")}
                            for c in policy.get("rule_checks", [])],
            **review,
            "remediations": dict(rem_states),
            "verified_corrections": rem_states.get("verified", 0),
            "usage": {"provider_calls": (usage or {}).get("provider_calls"),
                      "input_tokens": (usage or {}).get("input_tokens"),
                      "output_tokens": (usage or {}).get("output_tokens")} if analysed else None,
            "cost": cost,
        })
        totals["videos"] += 1
        totals["analysed"] += int(analysed)
        totals["findings"] += len(findings)
        totals["provider_calls"] += int((usage or {}).get("provider_calls") or 0)
        totals["input_tokens"] += int((usage or {}).get("input_tokens") or 0)
        totals["output_tokens"] += int((usage or {}).get("output_tokens") or 0)
        totals["verified_corrections"] += rem_states.get("verified", 0)
        if not video.get("is_remediated_output"):
            # Headline counts are about the adverts; outputs are listed under them.
            totals["issues"] += len(review["issues"])
            totals["issues_needing_review"] += sum(1 for i in review["issues"] if i["needs_review"])
            totals["issues_resolved"] += sum(
                1 for i in review["issues"] if (i["correction"] or {}).get("is_compliance_claim"))
        else:
            totals["corrected_versions"] += 1
        totals["test_provider_results"] += int(published.get("provider") == "fixture")
    costs = [r["cost"]["estimated_usd"] for r in rows if r["status"] == "analysed"]
    body = {
        "schema_version": SCHEMA_VERSION,
        "project": {"project_id": project["project_id"], "name": project["name"],
                    "policy": project.get("policy")},
        "videos": rows,
        "totals": {**dict(totals),
                   "tokens_known": usage_known,
                   "estimated_cost_usd": (round(sum(costs), 6)
                                          if costs and all(c is not None for c in costs) else None)},
        "findings_by_category": dict(by_category),
        "findings_by_severity": {k: by_severity.get(k, 0) for k in (*SEVERITIES, "unreported")},
        "truncated": len(videos) >= MAX_VIDEOS,
        "limitations": LIMITATIONS,
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
    return {"report_id": "rpt_" + uuid.uuid4().hex[:16], "owner": owner,
            "project_id": project["project_id"], "generated_at": datetime.now(timezone.utc),
            "content_sha256": digest, **body}


async def save(report: dict) -> None:
    database = await get_database()
    await database[COLLECTION].insert_one(dict(report))


async def count(owner: str, project_id: str) -> int:
    database = await get_database()
    return await database[COLLECTION].count_documents({"owner": owner, "project_id": project_id})


async def list_reports(owner: str, project_id: str) -> list[dict]:
    database = await get_database()
    cursor = database[COLLECTION].find({"owner": owner, "project_id": project_id}).sort(
        "generated_at", -1).limit(50)
    return [r async for r in cursor]


async def get(report_id: str, owner: str) -> dict | None:
    database = await get_database()
    return await database[COLLECTION].find_one({"report_id": report_id, "owner": owner})


async def ensure_indexes(database=None) -> None:
    if database is None:
        database = await get_database()
    await database[COLLECTION].create_index("report_id", unique=True, name="report_id")
    await database[COLLECTION].create_index(
        [("owner", 1), ("project_id", 1), ("generated_at", -1)], name="owner_project_generated")


_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value) -> str:
    """A spreadsheet-safe cell: formula-looking text is neutralised."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_DANGEROUS) else text


def to_csv(report: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["report_id", report["report_id"], "content_sha256", report["content_sha256"],
                     "generated_at", _iso(report["generated_at"])])
    writer.writerow(["note", csv_cell(report["limitations"])])
    writer.writerow([])
    header = ["video_id", "filename", "status", "published_attempt", "provider", "test_provider",
              "model_id", "prompt_version", "policy_version", "frames_analyzed", "findings",
              "high", "medium", "low", "unreported", "verified_corrections", "provider_calls",
              "input_tokens", "output_tokens", "cost_basis", "estimated_usd"]
    writer.writerow(header)
    for v in report["videos"]:
        sev = v.get("findings_by_severity") or {}
        usage = v.get("usage") or {}
        writer.writerow([csv_cell(x) for x in (
            v["video_id"], v["filename"], v["status"], v.get("published_attempt"),
            v.get("provider"), v.get("is_test_provider"), v.get("model_id"),
            v.get("prompt_version"), v.get("policy_version"), v.get("frames_analyzed"),
            v["findings"], sev.get("high"), sev.get("medium"), sev.get("low"),
            sev.get("unreported"), v.get("verified_corrections"), usage.get("provider_calls"),
            usage.get("input_tokens"), usage.get("output_tokens"),
            (v.get("cost") or {}).get("basis"), (v.get("cost") or {}).get("estimated_usd"))])
    return out.getvalue()


async def analytics(owner: str, project_id: str, start: date, end: date) -> dict:
    """Per-day counts over [start, end] (UTC dates), from published results."""
    lo = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    hi = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
    database = await get_database()
    days = {(start + timedelta(days=i)).isoformat(): {"analysed": 0, "findings": 0}
            for i in range((end - start).days + 1)}
    by_category: Counter = Counter()
    by_severity: Counter = Counter()
    calls = in_tok = out_tok = 0
    unknown_usage = 0
    cursor = database["videos"].find(
        {"owner": owner, "project_id": project_id, "published_attempt": {"$ne": None}}
    ).limit(MAX_VIDEOS)
    analysed = 0
    async for video in cursor:
        published_at = _utc((video.get("published") or {}).get("published_at"))
        if not isinstance(published_at, datetime) or not (lo <= published_at < hi):
            continue
        findings = await _published_findings(video)
        day = published_at.date().isoformat()
        days[day]["analysed"] += 1
        days[day]["findings"] += len(findings)
        by_category.update(f["category"] for f in findings)
        by_severity.update(_severity_counts(findings))
        usage = (video.get("published") or {}).get("usage") or {}
        calls += int(usage.get("provider_calls") or 0)
        if usage.get("input_tokens") is None:
            unknown_usage += 1
        else:
            in_tok += int(usage["input_tokens"])
            out_tok += int(usage.get("output_tokens") or 0)
        analysed += 1
    return {"start": start.isoformat(), "end": end.isoformat(), "timezone": "UTC",
            "videos_analysed": analysed,
            "per_day": [{"date": d, **v} for d, v in days.items()],
            "findings_by_category": dict(by_category),
            "findings_by_severity": {k: by_severity.get(k, 0) for k in (*SEVERITIES, "unreported")},
            "usage": {"provider_calls": calls, "input_tokens": in_tok if analysed - unknown_usage else None,
                      "output_tokens": out_tok if analysed - unknown_usage else None,
                      "videos_without_token_counts": unknown_usage}}
