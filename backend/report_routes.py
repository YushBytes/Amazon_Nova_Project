"""Project reports and analytics (upgrade Phase 10, ADR 0016). Owner-only.

    POST /projects/{p}/reports            take a snapshot now
    GET  /projects/{p}/reports            the project's snapshots (latest 50)
    GET  /reports/{r}                     one snapshot
    GET  /reports/{r}/export.csv          CSV (formula-injection safe)
    GET  /projects/{p}/analytics?start=&end=   UTC date range, at most 366 days
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel
from pymongo.errors import PyMongoError

import projects
import reports
import video_routes
from api_errors import ApiError
from auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["reports"])


class SeverityCounts(BaseModel):
    high: int
    medium: int
    low: int
    unreported: int


class CostEstimate(BaseModel):
    basis: str
    estimated_usd: float | None = None


class ReportUsage(BaseModel):
    provider_calls: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class ReportSampling(BaseModel):
    profile: str | None = None
    fixed: int | None = None
    scene: int | None = None
    max_gap_seconds: float | None = None


class ReportRuleCheck(BaseModel):
    rule_id: str
    status: str
    # report-v2 (ADR 0030); absent on report-v1 snapshots.
    title: str | None = None
    kind: str | None = None
    detail: str | None = None


class ReportEvidence(BaseModel):
    frame_number: int
    timestamp: float
    bounding_box: list[float] | None = None


class ReportCorrection(BaseModel):
    state: str
    stage: str
    is_compliance_claim: bool


class ReportIssue(BaseModel):
    issue_id: str
    source: str
    title: str
    rule_title: str | None = None
    time_label: str
    severity: str | None = None
    observed: str
    why_it_matters: str
    certainty: str
    certainty_basis: str
    recommended_action: str
    needs_review: bool
    evidence: ReportEvidence | None = None
    correction: ReportCorrection | None = None
    # Added when the report is VIEWED (short-lived media token); never stored.
    frame_url: str | None = None


class IssueSeverityCounts(BaseModel):
    high: int = 0
    medium: int = 0
    low: int = 0


class ReportVideo(BaseModel):
    video_id: str
    filename: str
    status: str
    published_attempt: int | None = None
    published_at: str | None = None
    provider: str | None = None
    is_test_provider: bool
    model_id: str | None = None
    prompt_version: str | None = None
    policy_version: str | None = None
    policy_name: str | None = None
    duration_seconds: float | None = None
    frames_analyzed: int | None = None
    sampling: ReportSampling | None = None
    findings: int
    findings_by_category: dict[str, int]
    findings_by_severity: SeverityCounts
    rule_checks: list[ReportRuleCheck]
    remediations: dict[str, int]
    verified_corrections: int
    usage: ReportUsage | None = None
    cost: CostEstimate
    corrected_from: str | None = None
    issues: list[ReportIssue] = []
    issues_truncated: bool = False
    set_aside: int = 0
    issue_counts: IssueSeverityCounts = IssueSeverityCounts()


class ReportTotals(BaseModel):
    videos: int = 0
    analysed: int = 0
    findings: int = 0
    provider_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    verified_corrections: int = 0
    test_provider_results: int = 0
    issues: int = 0
    issues_needing_review: int = 0
    issues_resolved: int = 0
    corrected_versions: int = 0
    tokens_known: bool
    estimated_cost_usd: float | None = None


class ReportProject(BaseModel):
    project_id: str
    name: str
    policy: projects.ProjectPolicy | None = None


class ReportView(BaseModel):
    report_id: str
    project_id: str
    generated_at: datetime
    content_sha256: str
    schema_version: str
    project: ReportProject
    videos: list[ReportVideo]
    totals: ReportTotals
    findings_by_category: dict[str, int]
    findings_by_severity: SeverityCounts
    truncated: bool
    limitations: str


class ReportSummary(BaseModel):
    report_id: str
    generated_at: datetime
    content_sha256: str
    videos: int
    analysed: int
    findings: int


class ReportList(BaseModel):
    items: list[ReportSummary]


class DayCount(BaseModel):
    date: str
    analysed: int
    findings: int


class AnalyticsUsage(BaseModel):
    provider_calls: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    videos_without_token_counts: int


class AnalyticsView(BaseModel):
    start: str
    end: str
    timezone: str
    videos_analysed: int
    per_day: list[DayCount]
    findings_by_category: dict[str, int]
    findings_by_severity: SeverityCounts
    usage: AnalyticsUsage


_ERRORS = {401: {"description": "Not signed in"}, 404: {"description": "Not found"},
           503: {"description": "Unavailable"}}


def _unavailable() -> ApiError:
    return ApiError(503, "store_unavailable", "Reports are temporarily unavailable. Try again shortly.")


def _view(doc: dict, user: dict | None = None) -> ReportView:
    data = {k: v for k, v in doc.items() if k not in ("_id", "owner")}
    data["generated_at"] = projects._utc(data["generated_at"])
    view = ReportView(**data)
    if user is not None:
        # Evidence links carry a short-lived media token, so they are made per
        # view and never written into the hashed snapshot.
        from auth import create_media_token

        for video in view.videos:
            if not any(i.evidence for i in video.issues):
                continue
            token = create_media_token(user["sub"], video.video_id, user["sid"])
            for issue in video.issues:
                if issue.evidence:
                    issue.frame_url = video_routes._frame_url(
                        video.video_id, issue.evidence.frame_number, token)
    return view


@router.post("/projects/{project_id}/reports", response_model=ReportView, status_code=201,
             responses={**_ERRORS, 409: {"description": "Limit reached"}})
async def create_report(project_id: str, user: dict = Depends(get_current_user)):
    project = await video_routes._owned_project(project_id, user, require_active=False)
    try:
        if await reports.count(user["sub"], project_id) >= reports.MAX_REPORTS_PER_PROJECT:
            raise ApiError(409, "report_limit",
                           f"A project keeps at most {reports.MAX_REPORTS_PER_PROJECT} reports.")
        doc = await reports.build_snapshot(user["sub"], project)
        await reports.save(doc)
    except PyMongoError:
        logger.exception("Report generation failed")
        raise _unavailable()
    return _view(doc, user)


@router.get("/projects/{project_id}/reports", response_model=ReportList, responses=_ERRORS)
async def list_project_reports(project_id: str, user: dict = Depends(get_current_user)):
    await video_routes._owned_project(project_id, user, require_active=False)
    try:
        docs = await reports.list_reports(user["sub"], project_id)
    except PyMongoError:
        logger.exception("Report list failed")
        raise _unavailable()
    return ReportList(items=[ReportSummary(
        report_id=d["report_id"], generated_at=projects._utc(d["generated_at"]),
        content_sha256=d["content_sha256"], videos=d["totals"].get("videos", 0),
        analysed=d["totals"].get("analysed", 0), findings=d["totals"].get("findings", 0))
        for d in docs])


async def _owned_report(report_id: str, user: dict) -> dict:
    if not (isinstance(report_id, str) and report_id.startswith("rpt_") and len(report_id) == 20):
        raise ApiError(404, "report_not_found", "Report not found")
    try:
        doc = await reports.get(report_id, user["sub"])
    except PyMongoError:
        logger.exception("Report read failed")
        raise _unavailable()
    if doc is None:
        raise ApiError(404, "report_not_found", "Report not found")
    return doc


@router.get("/reports/{report_id}", response_model=ReportView, responses=_ERRORS)
async def get_report(report_id: str, user: dict = Depends(get_current_user)):
    return _view(await _owned_report(report_id, user), user)


@router.get("/reports/{report_id}/export.csv", responses={**_ERRORS, 200: {"content": {"text/csv": {}}}})
async def export_report(report_id: str, user: dict = Depends(get_current_user)):
    doc = await _owned_report(report_id, user)
    return Response(
        content=reports.to_csv(doc), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{doc["report_id"]}.csv"',
                 "Cache-Control": "no-store"})


@router.get("/projects/{project_id}/analytics", response_model=AnalyticsView,
            responses={**_ERRORS, 422: {"description": "Invalid range"}})
async def project_analytics(project_id: str, user: dict = Depends(get_current_user),
                            start: date | None = Query(default=None),
                            end: date | None = Query(default=None)):
    await video_routes._owned_project(project_id, user, require_active=False)
    today = datetime.now(timezone.utc).date()
    end = end or today
    start = start or (end - timedelta(days=29))
    if start > end:
        raise ApiError(422, "invalid_range", "The start date must not be after the end date.")
    if (end - start).days > 365:
        raise ApiError(422, "invalid_range", "A range can cover at most 366 days.")
    try:
        data = await reports.analytics(user["sub"], project_id, start, end)
    except PyMongoError:
        logger.exception("Analytics failed")
        raise _unavailable()
    return AnalyticsView(**data)
