"""Project-scoped video routes (upgrade Phase 3).

    GET    /projects/{project_id}/videos        a project's video library
    POST   /projects/{project_id}/videos        start a direct-to-S3 upload
    GET    /videos/unassigned                   the caller's videos in no project
    GET    /videos/{video_id}                   metadata, job state, result, media
    POST   /videos/{video_id}/upload/complete   finalize (optionally start analysis)
    DELETE /videos/{video_id}/upload            abandon a pending upload
    POST   /videos/{video_id}/project           put an unassigned video in a project
    POST   /videos/{video_id}/analysis          start analysis
    POST   /videos/{video_id}/analysis/retry    re-run a finished analysis
    POST   /videos/{video_id}/analysis/cancel   cancel queued / stop running
    GET    /videos/{video_id}/findings          the PUBLISHED attempt's findings
    GET    /videos/{video_id}/frames/{n}/image  an analysed frame (media token)

AUTHORIZATION
-------------
Every route resolves a server-side session (and, for unsafe methods, the CSRF
token and a trusted Origin) through `get_current_user`. Videos are private to
the account that uploaded them: every read and write names the owner. Project
rules come from Phase 2 - an assigned legacy agent may READ a project, but
upload, assignment, analysis, retry and cancellation require the project's
OWNER. Anything the caller cannot reach answers 404, never 403.

TRUTHFULNESS
------------
`result` describes the published attempt only, and is null until one exists.
`is_test_provider` is true for the fixture adapter, whose findings the UI must
label "Test provider - not Amazon Nova". Confidence is the model's own,
uncalibrated figure. Token usage is what the provider reported; cost is
estimated only from operator-configured prices and is otherwise "unknown".
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import PyMongoError

import frame_store
import ownership
import pipeline
import project_repo
import sessions
import video_repo
import video_uploads
from api_errors import ApiError
from auth import create_media_token, decode_media_token, get_current_user
from config import get_settings
from job_state import MAX_ATTEMPTS, coerce, stage_label

logger = logging.getLogger(__name__)

router = APIRouter(tags=["videos"])

PAGE_DEFAULT = 24
PAGE_MAX = 100
FINDING_PAGE_FRAMES = 60
# Failure stages whose cause is the input itself, not a transient condition.
PERMANENT_STAGES = frozenset({"validation", "source"})


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class UploadView(BaseModel):
    state: Literal["pending", "finalizing", "complete", "cancelled", "expired", "failed"]
    expires_at: datetime | None = None
    reason: str | None = None


class MediaView(BaseModel):
    duration_seconds: float
    width: int
    height: int
    frame_rate: float | None = None
    codec: str | None = None
    rotation: int = 0
    has_audio: bool = False


class JobView(BaseModel):
    state: Literal["uploaded", "queued", "extracting", "analyzing", "completed", "failed", "cancelled"]
    stage: str
    is_terminal: bool
    is_active: bool
    attempt: int
    max_attempts: int
    recovered_count: int
    frames_extracted: int | None = None
    frames_audited: int | None = None
    frames_failed: int | None = None
    frames_reused: int | None = None
    frames_truncated: bool | None = None
    error_summary: str | None = None
    failed_stage: str | None = None
    cancel_requested: bool = False
    started_at: datetime | None = None
    completed_at: datetime | None = None
    retry_available: bool


class CostView(BaseModel):
    # "local": a local model (ADR 0021) - real tokens, no per-call charge.
    basis: Literal["operator_prices", "local", "unknown"]
    estimated_usd: float | None = None


class UsageView(BaseModel):
    provider_calls: int
    calls_without_usage: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    reused_frames: int
    cost: CostView


class PolicyRuleView(BaseModel):
    rule_id: str
    kind: Literal["prohibited_visual", "required_visual", "media", "audio_content"]
    title: str
    category: str
    severity: Literal["high", "medium", "low"]
    check: str | None = None
    value: float | str | None = None
    phrases: list[str] | None = None
    phrase_mode: Literal["prohibited", "required"] | None = None
    allowed_phrases: list[str] | None = None


class TextMatchView(BaseModel):
    """A recognised on-screen line that contains a rule's listed text (ADR 0030)."""
    phrase: str
    text: str
    first_seen: float | None = None
    last_seen: float | None = None
    frame_number: int | None = None


class CitationView(BaseModel):
    """A guideline passage retrieved for a rule (Phase 5): where it is, exactly."""
    document_id: str
    filename: str
    version: int
    page: int
    start: int
    end: int
    text: str
    score: float | None = None
    excerpt: str | None = None


class RuleCheckView(BaseModel):
    rule_id: str
    kind: Literal["prohibited_visual", "required_visual", "media", "audio_content"]
    # Never "compliant": see brand_policy.evaluate for what each one claims.
    status: Literal["findings", "no_findings", "observed", "not_observed",
                    "passed", "failed", "not_checked", "incomplete"]
    detail: str
    # Visual rules with listed text (ADR 0030): what decided the outcome.
    checked_by: Literal["recognised_text", "model"] | None = None
    # Spoken-phrase rules: seconds at which a listed phrase was first heard.
    first_heard: float | None = None
    text_matches: list[TextMatchView] = []
    # Guideline passages supporting the rule, if the project has any that
    # clear the relevance threshold. Empty is "no supporting passage".
    evidence: list[CitationView] = []


class ResultPolicyView(BaseModel):
    """The exact published policy version this result was checked against."""
    policy_id: str
    version: int
    name: str
    content_sha256: str
    rules: list[PolicyRuleView]
    rule_checks: list[RuleCheckView]
    guidance_unavailable: bool = False


class SampleView(BaseModel):
    timestamp: float
    reason: Literal["fixed", "scene", "text"]


class TextProbeView(BaseModel):
    """Listed words were also looked for between samples (ADR 0033)."""
    fps: int
    complete: bool


class SamplingView(BaseModel):
    """What the analysed frames cover (upgrade Phase 7)."""
    profile: Literal["fixed", "adaptive"]
    fixed: int
    scene: int
    text: int = 0
    text_probe: TextProbeView | None = None
    max_gap_seconds: float
    samples: list[SampleView] = []


class AudioView(BaseModel):
    """Sound vs silence from FFmpeg silencedetect - NOT speech or content."""
    silent_segments: list[list[float]]
    silent_seconds: float
    audible_seconds: float
    method: str


class TranscriptSegmentView(BaseModel):
    start: float
    end: float
    text: str
    avg_logprob: float | None = None
    no_speech_prob: float | None = None


class TranscriptView(BaseModel):
    """Local English speech-to-text (ADR 0020). Not exhaustive; may mishear."""
    status: Literal["transcribed", "no_audio", "disabled", "failed"]
    model: str | None = None
    language: str | None = None
    segments: list[TranscriptSegmentView] = []
    truncated: bool = False


class TextItemView(BaseModel):
    text: str
    first_seen: float
    last_seen: float
    frames: int
    # The engine's score, not a calibrated probability.
    confidence: float | None = None
    box: list[float] | None = None
    frame_number: int | None = None


class OnScreenTextView(BaseModel):
    """Distinct text lines recognised in analysed frames (ADR 0020)."""
    engine: str
    frames_read: int
    frames_failed: int
    items: list[TextItemView] = []
    truncated: bool = False


class ResultView(BaseModel):
    attempt: int
    published_at: datetime | None = None
    provider: str
    is_test_provider: bool
    model_id: str | None = None
    prompt_version: str | None = None
    policy_version: str | None = None
    frames_analyzed: int
    frames_reused: int
    frames_truncated: bool
    sample_fps: int | None = None
    detections: int
    usage: UsageView | None = None
    # None: the fixed baseline policy (policy_version says which).
    policy: ResultPolicyView | None = None
    # None for results published before upgrade Phase 7.
    sampling: SamplingView | None = None
    audio: AudioView | None = None
    # None for results published before ADR 0020, or with OCR off.
    transcript: TranscriptView | None = None
    on_screen_text: OnScreenTextView | None = None


class VideoView(BaseModel):
    video_id: str
    project_id: str | None = None
    original_filename: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    created_at: datetime
    updated_at: datetime
    upload: UploadView
    media: MediaView | None = None
    job: JobView
    result: ResultView | None = None
    playback_url: str | None = None
    # ADR 0027: "original", "derivative" (a browser-compatible copy is
    # served; the original is unchanged) or "failed" (the copy could not be
    # made, so the original is served and may not play).
    playback_source: Literal["original", "derivative", "failed"] = "original"
    playback_note: str | None = None
    thumbnail_url: str | None = None


class VideoPage(BaseModel):
    items: list[VideoView]
    next_cursor: str | None = None


class UploadStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(min_length=1, max_length=1024)
    size_bytes: int = Field(gt=0)


class UploadGrant(BaseModel):
    url: str
    fields: dict[str, str]
    expires_at: datetime
    max_bytes: int


class UploadStarted(BaseModel):
    video: VideoView
    upload: UploadGrant


class UploadComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The owner's explicit "Upload and analyze" consent (decision M7).
    start_analysis: bool = False


class UploadCompleted(BaseModel):
    video: VideoView
    analysis_started: bool
    analysis_error: str | None = None
    analysis_error_code: str | None = None


class AssignProject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=64)


class SecondLookView(BaseModel):
    # Text the local model read on a close-up of the region. Its yes/no
    # judgment is deliberately NOT exposed: it measured unreliable (ADR 0024).
    read: str


class FindingView(BaseModel):
    finding_id: str
    frame_number: int
    detection_index: int
    timestamp: float
    category: str
    category_key: str
    description: str
    severity: Literal["high", "medium", "low"] | None = None
    model_confidence: float | None = None
    bounding_box: list[float] | None = None
    # The policy rule this finding cites (custom policies only); None for a
    # baseline finding or one the model did not attribute to a known rule.
    rule_id: str | None = None
    # The local model's crop-level re-reading (ADR 0024); evidence only.
    second_look: SecondLookView | None = None
    frame_width: int | None = None
    frame_height: int | None = None
    frame_url: str | None = None


class IssueEvidenceView(BaseModel):
    frame_number: int
    detection_index: int | None = None
    timestamp: float
    bounding_box: list[float] | None = None


class IssueFindingRef(BaseModel):
    frame_number: int
    detection_index: int
    timestamp: float


class IssueCorrectionView(BaseModel):
    """The newest live correction of any finding in the issue, if one exists."""
    remediation_id: str
    state: str
    stage: str
    is_compliance_claim: bool


class SuggestedCorrectionView(BaseModel):
    """Region and time covering every sighting; the owner reviews and edits it."""
    bounding_box: list[float]
    start_seconds: float
    end_seconds: float
    motion: Literal["static", "tracked"]


class IssueView(BaseModel):
    """One reviewable issue (ADR 0030): consolidated findings or a rule outcome.

    `certainty` is qualitative and names its basis; nothing here is a
    probability, and no issue is a legal finding of non-compliance.
    """
    issue_id: str
    source: Literal["visual", "missing", "file", "audio", "text"]
    title: str
    rule_id: str | None = None
    rule_title: str | None = None
    category_key: str | None = None
    start: float | None = None
    end: float | None = None
    time_label: str
    severity: Literal["high", "medium", "low"] | None = None
    # "rule": the brand owner's own level. "model": only a suggestion.
    severity_source: Literal["rule", "model"] = "rule"
    where: str | None = None
    seen_in: str | None = None
    observed: str
    # Whose words `observed` are.
    observed_by: Literal["model", "text_recognition", "check"] = "check"
    why_it_matters: str
    suggested_correction: SuggestedCorrectionView | None = None
    certainty: Literal["text_confirmed", "close_up_confirmed", "text_not_found",
                       "needs_confirmation", "allowed_name_read", "measured", "transcript"]
    certainty_basis: str
    recommended_action: str
    needs_review: bool
    evidence: IssueEvidenceView | None = None
    findings: list[IssueFindingRef] = []
    correction: IssueCorrectionView | None = None
    frame_url: str | None = None


class IssueCounts(BaseModel):
    high: int
    medium: int
    low: int


class IssueList(BaseModel):
    video_id: str
    published: bool
    attempt: int | None = None
    is_test_provider: bool = False
    issues: list[IssueView] = []
    set_aside: list[IssueView] = []
    counts: IssueCounts = IssueCounts(high=0, medium=0, low=0)
    finding_count: int = 0


class FindingPage(BaseModel):
    video_id: str
    published: bool
    attempt: int | None = None
    provider: str | None = None
    is_test_provider: bool = False
    items: list[FindingView]
    next_cursor: int | None = None
    frames_in_page: int = 0


_ERRORS = {
    401: {"description": "Not signed in"},
    404: {"description": "Not found or not accessible"},
    503: {"description": "Store unavailable"},
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _utc(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _video_not_found() -> ApiError:
    return ApiError(404, "video_not_found", "Video not found")


def _project_not_found() -> ApiError:
    return ApiError(404, "project_not_found", "Project not found")


def _unavailable() -> ApiError:
    return ApiError(503, "store_unavailable", "Videos are temporarily unavailable. Try again shortly.")


def _api_base() -> str:
    return os.getenv("API_URL", "http://localhost:8000").rstrip("/")


def _cost(usage: dict | None, provider: str | None = None) -> CostView:
    if provider == "ollama" and usage:
        return CostView(basis="local", estimated_usd=0.0)
    settings = get_settings()
    prices = (settings.bedrock_price_input_per_1k, settings.bedrock_price_output_per_1k)
    if (
        usage is None or prices[0] is None or prices[1] is None
        or usage.get("input_tokens") is None or usage.get("calls_without_usage")
    ):
        return CostView(basis="unknown")
    estimate = (usage["input_tokens"] / 1000) * prices[0] + (usage["output_tokens"] / 1000) * prices[1]
    return CostView(basis="operator_prices", estimated_usd=round(estimate, 6))


def _usage_view(usage: dict | None, provider: str | None = None) -> UsageView | None:
    if not usage:
        return None
    return UsageView(
        provider_calls=int(usage.get("provider_calls") or 0),
        calls_without_usage=int(usage.get("calls_without_usage") or 0),
        input_tokens=usage.get("input_tokens"),
        output_tokens=usage.get("output_tokens"),
        reused_frames=int(usage.get("reused_frames") or 0),
        cost=_cost(usage, provider),
    )


def _upload_view(record: dict) -> UploadView:
    upload = record.get("upload")
    if upload is None:
        # Pre-Phase-3 records were uploaded through the API in one request.
        return UploadView(state="complete")
    return UploadView(state=upload.get("state") or "failed",
                      expires_at=_utc(upload.get("expires_at")),
                      reason=upload.get("reason"))


def _job_view(record: dict) -> JobView:
    state = coerce(record.get("status"))
    attempt = int(record.get("attempt") or 0)
    return JobView(
        state=state.value,
        stage=stage_label(state),
        is_terminal=state.is_terminal,
        is_active=state.is_active,
        attempt=attempt,
        max_attempts=MAX_ATTEMPTS,
        recovered_count=int(record.get("recovered_count") or 0),
        frames_extracted=record.get("frames_extracted"),
        frames_audited=record.get("frames_audited"),
        frames_failed=record.get("frames_failed"),
        frames_reused=record.get("frames_reused"),
        frames_truncated=record.get("frames_truncated"),
        error_summary=record.get("error_summary"),
        failed_stage=record.get("failed_stage"),
        cancel_requested=bool(record.get("cancel_requested")),
        started_at=_utc(record.get("started_at")),
        completed_at=_utc(record.get("completed_at")),
        # A permanent input failure (unreadable, over a limit, source gone)
        # fails identically every time: retrying only spends an attempt.
        retry_available=(
            state.is_terminal and state.value != "uploaded" and attempt < MAX_ATTEMPTS
            and not (state.value == "failed" and record.get("failed_stage") in PERMANENT_STAGES)
        ),
    )


def _result_view(record: dict) -> ResultView | None:
    published = record.get("published")
    if not published or record.get("published_attempt") is None:
        return None
    return ResultView(
        attempt=int(published["attempt"]),
        published_at=_utc(published.get("published_at")),
        provider=published.get("provider") or "bedrock",
        is_test_provider=published.get("provider") == "fixture",
        model_id=published.get("model_id"),
        prompt_version=published.get("prompt_version"),
        policy_version=published.get("policy_version"),
        frames_analyzed=int(published.get("frames_analyzed") or 0),
        frames_reused=int(published.get("frames_reused") or 0),
        frames_truncated=bool(published.get("frames_truncated")),
        sample_fps=published.get("sample_fps"),
        detections=int(published.get("detections") or 0),
        usage=_usage_view(published.get("usage"), published.get("provider")),
        policy=ResultPolicyView(**published["policy"]) if published.get("policy") else None,
        sampling=SamplingView(**published["sampling"]) if published.get("sampling") else None,
        audio=AudioView(**published["audio"]) if published.get("audio") else None,
        transcript=(TranscriptView(**published["transcript"])
                    if published.get("transcript") else None),
        on_screen_text=(OnScreenTextView(**published["on_screen_text"])
                        if published.get("on_screen_text") else None),
    )


def _media_view(record: dict) -> MediaView | None:
    media = record.get("media")
    if not media:
        return None
    try:
        return MediaView(**{k: media.get(k) for k in MediaView.model_fields if k in media})
    except Exception:
        return None


def _frame_url(video_id: str, frame_number: int, token: str) -> str:
    return f"{_api_base()}/videos/{video_id}/frames/{frame_number}/image?access_token={token}"


async def _view(record: dict, user: dict, *, with_thumbnail: bool = True) -> VideoView:
    upload = _upload_view(record)
    token = None
    playback = None
    if upload.state == "complete" and record.get("s3_key"):
        token = create_media_token(user["sub"], record["video_id"], user["sid"])
        playback = (
            f"{_api_base()}/uploads/{record.get('stored_filename')}?access_token={token}"
        )
    thumbnail = None
    if with_thumbnail and token and record.get("published_attempt") is not None:
        first = await frame_store.first_frame(
            record["video_id"], user["sub"], int(record["published_attempt"])
        )
        if first is not None:
            thumbnail = _frame_url(record["video_id"], int(first["frame_number"]), token)
    return VideoView(
        video_id=record["video_id"],
        project_id=record.get("project_id"),
        original_filename=record.get("original_filename"),
        content_type=record.get("content_type"),
        size_bytes=record.get("size_bytes"),
        created_at=_utc(record["created_at"]),
        updated_at=_utc(record["updated_at"]),
        upload=upload,
        media=_media_view(record),
        job=_job_view(record),
        result=_result_view(record),
        playback_url=playback,
        playback_source=(record.get("playback") or {}).get("status") or "original",
        playback_note=(record.get("playback") or {}).get("reason"),
        thumbnail_url=thumbnail,
    )


async def _owned_video(video_id: str, user: dict) -> dict:
    try:
        return await ownership.require_video_owner(video_id, user)
    except ApiError:
        raise
    except PyMongoError:
        logger.exception("Video read failed")
        raise _unavailable()
    except Exception as exc:  # HTTPException 400/404 from ownership
        if getattr(exc, "status_code", None) in (400, 404):
            raise _video_not_found()
        raise


async def _owned_project(project_id: str, user: dict, *, require_active: bool) -> dict:
    """The caller's OWN project (assigned agents never pass)."""
    if not project_repo.is_project_id(project_id):
        raise _project_not_found()
    try:
        database = await project_repo.get_database()
        doc = await database[project_repo.COLLECTION].find_one(
            {"project_id": project_id, "owner": user["sub"]}
        )
    except PyMongoError:
        logger.exception("Project read failed")
        raise _unavailable()
    if doc is None:
        raise _project_not_found()
    if require_active and doc.get("lifecycle") != project_repo.ACTIVE:
        raise ApiError(409, "project_archived",
                       "This project is archived. Restore it to upload or analyse videos.")
    return doc


def _pipeline_error(exc: pipeline.PipelineError) -> ApiError:
    status = {
        "analysis_running": 409, "retry_limit": 429, "quota_exceeded": 429,
        "upload_not_complete": 409, "project_archived": 409, "source_unavailable": 409,
        "queue_full": 503,
    }.get(exc.code, 409)
    headers = {"Retry-After": "60"} if exc.code == "queue_full" else None
    return ApiError(status, exc.code, str(exc), headers=headers)


def _allowed_extension(filename: str) -> str:
    from pathlib import Path

    allowed = get_settings().allowed_video_extensions
    suffix = Path(str(filename).replace("\\", "/")).suffix.lower().lstrip(".")
    if not suffix or not suffix.isalnum() or suffix not in allowed:
        raise ApiError(400, "unsupported_type",
                       f"Unsupported file type. Supported: {', '.join(sorted(allowed))}.")
    return suffix


# ---------------------------------------------------------------------------
# Library
# ---------------------------------------------------------------------------

@router.get("/projects/{project_id}/videos", response_model=VideoPage,
            responses={**_ERRORS, 400: {"description": "Invalid cursor"}})
async def list_project_videos(
    project_id: str,
    user: dict = Depends(get_current_user),
    limit: int = Query(default=PAGE_DEFAULT, ge=1, le=PAGE_MAX),
    cursor: str | None = Query(default=None, max_length=200),
):
    """The caller's videos in a project they can read, newest first."""
    if not project_repo.is_project_id(project_id):
        raise _project_not_found()
    try:
        project = await project_repo.get_readable(project_id, user["sub"])
        if project is None:
            raise _project_not_found()
        rows, next_cursor = await video_repo.list_page(
            user["sub"], project_id=project_id, limit=limit, cursor=cursor
        )
        items = [await _view(r, user) for r in rows]
    except video_repo.InvalidCursor:
        raise ApiError(400, "invalid_cursor", "This list position is no longer valid. Start again.")
    except PyMongoError:
        logger.exception("Video list failed")
        raise _unavailable()
    return VideoPage(items=items, next_cursor=next_cursor)


@router.get("/videos/unassigned", response_model=VideoPage, responses=_ERRORS)
async def list_unassigned_videos(
    user: dict = Depends(get_current_user),
    limit: int = Query(default=PAGE_DEFAULT, ge=1, le=PAGE_MAX),
    cursor: str | None = Query(default=None, max_length=200),
):
    """The caller's videos that belong to no project (pre-Phase-3 uploads)."""
    try:
        rows, next_cursor = await video_repo.list_page(
            user["sub"], project_id=None, limit=limit, cursor=cursor
        )
        items = [await _view(r, user) for r in rows]
    except video_repo.InvalidCursor:
        raise ApiError(400, "invalid_cursor", "This list position is no longer valid. Start again.")
    except PyMongoError:
        logger.exception("Video list failed")
        raise _unavailable()
    return VideoPage(items=items, next_cursor=next_cursor)


# ---------------------------------------------------------------------------
# Upload
# ---------------------------------------------------------------------------

@router.post("/projects/{project_id}/videos", response_model=UploadStarted, status_code=201,
             responses={**_ERRORS, 400: {"description": "Unsupported file"},
                        409: {"description": "Project archived"},
                        413: {"description": "File too large"}})
async def start_upload(project_id: str, body: UploadStart, user: dict = Depends(get_current_user)):
    """Create a pending video and a short-lived grant to upload it to storage.

    Nothing about the filename reaches a key: the extension is checked against
    the allowlist and the stored names are server-generated. The declared size
    is checked here and again, against the stored object, at finalization.
    """
    await _owned_project(project_id, user, require_active=True)
    extension = _allowed_extension(body.filename)
    limit = get_settings().max_upload_bytes
    if body.size_bytes > limit:
        raise ApiError(413, "upload_too_large",
                       f"The file exceeds the maximum upload size of {limit} bytes.")
    try:
        record, grant = await video_uploads.start(
            owner=user["sub"], project_id=project_id, filename=body.filename,
            size_bytes=body.size_bytes, extension=extension,
        )
    except video_uploads.UploadError as exc:
        raise ApiError(exc.status, exc.code, exc.detail)
    except PyMongoError:
        logger.exception("Upload start failed")
        raise _unavailable()
    return UploadStarted(video=await _view(record, user), upload=UploadGrant(**grant))


@router.post("/videos/{video_id}/upload/complete", response_model=UploadCompleted,
             responses={**_ERRORS, 409: {"description": "Not finalizable"},
                        413: {"description": "Too large"}, 422: {"description": "Rejected"}})
async def complete_upload(video_id: str, body: UploadComplete, user: dict = Depends(get_current_user)):
    """Accept the staged object as this video's source. Idempotent."""
    record = await _owned_video(video_id, user)
    project_active = await pipeline.project_is_active(record.get("project_id"), user["sub"])
    try:
        record = await video_uploads.finalize(record, project_active=project_active)
    except video_uploads.UploadError as exc:
        raise ApiError(exc.status, exc.code, exc.detail)
    except PyMongoError:
        logger.exception("Upload finalization failed")
        raise _unavailable()

    started = False
    error = code = None
    if body.start_analysis and coerce(record.get("status")).value == "uploaded":
        try:
            record = await pipeline.submit(video_id, allow_retry=False)
            started = True
        except pipeline.PipelineError as exc:
            # The upload is accepted either way; the reason is reported, and
            # the owner can start analysis explicitly later.
            error, code = str(exc), exc.code
    return UploadCompleted(video=await _view(record, user), analysis_started=started,
                           analysis_error=error, analysis_error_code=code)


@router.delete("/videos/{video_id}/upload", response_model=VideoView,
               responses={**_ERRORS, 409: {"description": "Not pending"}})
async def cancel_upload(video_id: str, user: dict = Depends(get_current_user)):
    """Abandon a pending upload. A finalized video is never touched."""
    record = await _owned_video(video_id, user)
    updated = await video_uploads.cancel(record)
    if updated is None:
        raise ApiError(409, "upload_not_pending", "This upload is not in progress.")
    return await _view(updated, user)


@router.post("/videos/{video_id}/project", response_model=VideoView,
             responses={**_ERRORS, 409: {"description": "Already in a project"}})
async def assign_video_project(video_id: str, body: AssignProject, user: dict = Depends(get_current_user)):
    """Move one of the caller's unassigned videos into one of their projects."""
    record = await _owned_video(video_id, user)
    await _owned_project(body.project_id, user, require_active=True)
    if record.get("project_id"):
        raise ApiError(409, "already_assigned", "This video already belongs to a project.")
    updated = await video_repo.assign_project(video_id, user["sub"], body.project_id)
    if updated is None:
        raise ApiError(409, "already_assigned", "This video already belongs to a project.")
    return await _view(updated, user)


# ---------------------------------------------------------------------------
# One video and its analysis
# ---------------------------------------------------------------------------

@router.get("/videos/{video_id}", response_model=VideoView, responses=_ERRORS)
async def get_video(video_id: str, user: dict = Depends(get_current_user)):
    record = await _owned_video(video_id, user)
    return await _view(record, user)


async def _analysis_action(video_id: str, user: dict, *, retry: bool) -> VideoView:
    record = await _owned_video(video_id, user)
    if record.get("project_id"):
        await _owned_project(record["project_id"], user, require_active=True)
    state = coerce(record.get("status"))
    if retry and state.value == "uploaded":
        raise ApiError(409, "analysis_not_started",
                       "This video has not been analysed yet; start an analysis instead.")
    if not retry and state.is_terminal:
        raise ApiError(409, "analysis_finished",
                       "This analysis has finished; use retry to run it again.")
    try:
        updated = await pipeline.submit(video_id, allow_retry=retry)
    except pipeline.PipelineError as exc:
        raise _pipeline_error(exc)
    except PyMongoError:
        # Nothing was queued that the caller can rely on: say so, never 200.
        logger.exception("Analysis submission failed")
        raise _unavailable()
    _dispatch_inline(video_id)
    return await _view(updated, user)


def _dispatch_inline(video_id: str) -> None:
    """Development `inline` mode only: run the job on a thread. The job is
    already durably queued, so this cannot lose work; in `worker` mode a
    separate process claims it."""
    import config
    import threading

    if get_settings().job_execution_mode == config.INLINE_MODE:
        threading.Thread(target=pipeline.run_job, args=(video_id,), daemon=True,
                         name=f"novaflow-inline-{video_id}").start()


@router.post("/videos/{video_id}/analysis", response_model=VideoView,
             responses={**_ERRORS, 409: {"description": "Not startable"},
                        429: {"description": "Quota or attempts exhausted"}})
async def start_analysis(video_id: str, user: dict = Depends(get_current_user)):
    return await _analysis_action(video_id, user, retry=False)


@router.post("/videos/{video_id}/analysis/retry", response_model=VideoView,
             responses={**_ERRORS, 409: {"description": "Not retryable"},
                        429: {"description": "Quota or attempts exhausted"}})
async def retry_analysis(video_id: str, user: dict = Depends(get_current_user)):
    return await _analysis_action(video_id, user, retry=True)


@router.post("/videos/{video_id}/analysis/cancel", response_model=VideoView,
             responses={**_ERRORS, 409: {"description": "Nothing to cancel"}})
async def cancel_analysis(video_id: str, user: dict = Depends(get_current_user)):
    """Cancel a queued job, or ask a running one to stop at its next boundary.

    A model request already in flight cannot be interrupted: it completes and
    is billed, and its result is discarded (never published).
    """
    record = await _owned_video(video_id, user)
    if record.get("project_id"):
        await _owned_project(record["project_id"], user, require_active=False)
    try:
        updated = await pipeline.cancel(video_id, user["sub"])
    except pipeline.PipelineError as exc:
        raise ApiError(409, "nothing_to_cancel", str(exc))
    return await _view(updated, user)


@router.get("/videos/{video_id}/findings", response_model=FindingPage,
            responses={**_ERRORS, 400: {"description": "Invalid filter"}})
async def list_findings(
    video_id: str,
    user: dict = Depends(get_current_user),
    cursor: int | None = Query(default=None, ge=-1, le=100_000),
    category: list[str] = Query(default=[]),
    severity: list[Literal["high", "medium", "low", "unreported"]] = Query(default=[]),
):
    """Findings of the PUBLISHED attempt, in frame order, paged by frame.

    Filtering happens after the page is read, so a page can hold fewer
    matches than frames; `next_cursor` is still exact, and following it to the
    end returns every matching finding - nothing is silently omitted.
    """
    record = await _owned_video(video_id, user)
    published = record.get("published_attempt")
    if published is None:
        return FindingPage(video_id=video_id, published=False, items=[])
    attempt = int(published)
    provider = (record.get("published") or {}).get("provider")
    token = create_media_token(user["sub"], video_id, user["sid"])
    try:
        rows, next_cursor = await frame_store.list_frames(
            video_id, user["sub"], attempt, after_frame=cursor, limit=FINDING_PAGE_FRAMES
        )
    except PyMongoError:
        logger.exception("Findings read failed")
        raise _unavailable()

    wanted_categories = set(category)
    wanted_severity = set(severity)
    items: list[FindingView] = []
    for row in rows:
        if row.get("status") != frame_store.STATUS_AUDITED:
            continue
        number = int(row["frame_number"])
        for index, det in enumerate(row.get("detections") or []):
            key = det.get("category_key") or "other"
            level = det.get("risk_level")
            if wanted_categories and key not in wanted_categories:
                continue
            if wanted_severity and (level or "unreported") not in wanted_severity:
                continue
            items.append(FindingView(
                finding_id=f"{attempt}:{number}:{index}",
                frame_number=number,
                detection_index=index,
                timestamp=float(row.get("timestamp") or 0),
                category=str(det.get("category") or ""),
                category_key=key,
                description=str(det.get("description") or ""),
                severity=level if level in ("high", "medium", "low") else None,
                model_confidence=det.get("confidence"),
                bounding_box=det.get("bounding_box"),
                rule_id=det.get("rule_id"),
                second_look=(SecondLookView(read=str(det["second_look"].get("read") or ""))
                             if isinstance(det.get("second_look"), dict) else None),
                frame_width=row.get("width"),
                frame_height=row.get("height"),
                frame_url=_frame_url(video_id, number, token),
            ))
    return FindingPage(
        video_id=video_id, published=True, attempt=attempt, provider=provider,
        is_test_provider=provider == "fixture", items=items,
        next_cursor=next_cursor, frames_in_page=len(rows),
    )


# Live correction states, newest first wins; finished-but-dead records are not shown.
_DEAD_CORRECTIONS = {"superseded", "rejected", "cancelled"}


@router.get("/videos/{video_id}/issues", response_model=IssueList, responses=_ERRORS)
async def list_issues(video_id: str, user: dict = Depends(get_current_user)):
    """The published analysis as reviewable issues (ADR 0030).

    Derived at read time from the stored frames and rule outcomes, so every
    existing result gets it and nothing is persisted twice.
    """
    import issues as issue_model
    import remediation_repo

    record = await _owned_video(video_id, user)
    published = record.get("published_attempt")
    if published is None:
        return IssueList(video_id=video_id, published=False)
    attempt = int(published)
    provider = (record.get("published") or {}).get("provider")
    try:
        rows, cursor = [], None
        while True:
            page, cursor = await frame_store.list_frames(
                video_id, user["sub"], attempt, after_frame=cursor, limit=FINDING_PAGE_FRAMES)
            rows += [r for r in page if r.get("status") == frame_store.STATUS_AUDITED]
            if cursor is None:
                break
        corrections = await remediation_repo.list_for_video(video_id, user["sub"])
    except PyMongoError:
        logger.exception("Issues read failed")
        raise _unavailable()
    published_result = record.get("published") or {}
    built = issue_model.build(rows, published_result.get("policy"), published_result)
    latest: dict[tuple[int, int], dict] = {}
    for rec in corrections:  # newest first
        key = (rec.get("frame_number"), rec.get("detection_index"))
        if str(rec.get("state")) not in _DEAD_CORRECTIONS and key not in latest:
            latest[key] = remediation_repo.view(rec)
    token = create_media_token(user["sub"], video_id, user["sid"])

    def view(item: dict) -> IssueView:
        found = [latest[(f["frame_number"], f["detection_index"])] for f in item["findings"]
                 if (f["frame_number"], f["detection_index"]) in latest]
        correction = None
        if found:
            c = found[0]
            correction = IssueCorrectionView(remediation_id=c["remediation_id"], state=c["state"],
                                             stage=c["stage"],
                                             is_compliance_claim=bool(c["is_compliance_claim"]))
        evidence = item.get("evidence")
        return IssueView(**{k: v for k, v in item.items() if k != "correction"},
                         correction=correction,
                         frame_url=_frame_url(video_id, evidence["frame_number"], token) if evidence else None)

    return IssueList(
        video_id=video_id, published=True, attempt=attempt, is_test_provider=provider == "fixture",
        issues=[view(i) for i in built["issues"]], set_aside=[view(i) for i in built["set_aside"]],
        counts=IssueCounts(**built["counts"]), finding_count=built["finding_count"])


@router.get("/videos/{video_id}/frames/{frame_number}/image",
            responses={200: {"content": {"image/jpeg": {}}}, **_ERRORS})
async def frame_image(video_id: str, frame_number: int, access_token: str | None = Query(default=None)):
    """One analysed frame of the PUBLISHED attempt, for `<img>` (media token).

    Same rules as playback: the token names this video and a session that is
    still active, and the video must belong to the token's subject.
    """
    ownership.validate_video_id(video_id)
    if not access_token:
        raise ApiError(401, "not_authenticated", "Could not validate credentials")
    claims = decode_media_token(access_token)
    if claims.get("vid") != video_id:
        raise _video_not_found()
    try:
        if not await sessions.is_active(claims["sid"]):
            raise ApiError(401, "not_authenticated", "Could not validate credentials")
        record = await video_repo.get_video(video_id)
    except video_repo.OwnershipUnknown:
        raise _video_not_found()
    except (sessions.SessionStoreUnavailable, PyMongoError):
        raise _unavailable()
    if record.get("owner") != claims.get("sub") or record.get("published_attempt") is None:
        raise _video_not_found()
    row = await frame_store.get_frame(
        video_id, claims["sub"], int(record["published_attempt"]), frame_number
    )
    if row is None or not row.get("s3_key"):
        raise _video_not_found()

    def _read() -> bytes:
        import source_store

        return source_store.s3_client().get_object(
            Bucket=row["s3_bucket"], Key=row["s3_key"]
        )["Body"].read(8 * 1024 * 1024)

    try:
        data = await run_in_threadpool(_read)
    except Exception:
        logger.exception("Frame image read failed")
        raise ApiError(502, "storage_unavailable", "The frame is temporarily unavailable.")
    return Response(content=data, media_type="image/jpeg",
                    headers={"X-Content-Type-Options": "nosniff",
                             "Cache-Control": "private, no-store"})


__all__ = ("router",)
