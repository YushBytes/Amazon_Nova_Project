"""Evaluation results (upgrade Phase 9, ADR 0015). Read-only.

Runs are created by an operator with `python evaluation.py` - never by the
API, so no request can start a billed run. Results describe the pipeline on a
synthetic dataset and contain no user data, so any signed-in account may read
them.

    GET /evaluations            the latest runs
    GET /evaluations/{run_id}   one run with per-clip drill-down
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from pymongo.errors import PyMongoError

import evaluation
import projects
from api_errors import ApiError
from auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["evaluation"])


class MetricSummary(BaseModel):
    tp: int
    fp: int
    fn: int
    # None = undefined (zero denominator), never 0 or 1.
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    precision_n: int
    recall_n: int
    precision_ci95: list[float] | None = None
    recall_ci95: list[float] | None = None


class OverallMetrics(MetricSummary):
    events: int
    events_detected: int
    events_unsampled: int
    event_recall: float | None = None
    event_recall_ci95: list[float] | None = None
    unlocalized: int
    per_category: dict[str, MetricSummary]


class Miss(BaseModel):
    timestamp: float
    category: str | None = None
    box: list[float] | None = None


class ClipResult(BaseModel):
    clip: str
    frames: int
    objects: int
    tp: int
    fp: int
    fn: int
    unlocalized: int
    events_detected: int
    events_unsampled: list[int]
    false_positives: list[Miss]
    false_negatives: list[Miss]


class Latency(BaseModel):
    mean_seconds: float | None = None
    p95_seconds: float | None = None


class EvalUsage(BaseModel):
    provider_calls: int
    input_tokens: int | None = None
    output_tokens: int | None = None


class EvaluationSummary(BaseModel):
    run_id: str
    dataset_version: str
    split: str
    provider: str
    is_test_provider: bool
    model_id: str | None = None
    sampling_profile: str
    clips: int
    frames: int
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    started_at: datetime


class EvaluationRun(BaseModel):
    run_id: str
    dataset_version: str
    dataset_sha256: str
    split: str
    matcher_version: str
    iou_threshold: float
    provider: str
    is_test_provider: bool
    model_id: str | None = None
    prompt_version: str | None = None
    sampling_profile: str
    clips: int
    frames: int
    failed_frames: int
    metrics: OverallMetrics
    per_clip: list[ClipResult]
    latency: Latency
    usage: EvalUsage
    limitations: str
    started_at: datetime
    finished_at: datetime


class EvaluationList(BaseModel):
    items: list[EvaluationSummary]


def _unavailable() -> ApiError:
    return ApiError(503, "store_unavailable", "Evaluation results are temporarily unavailable.")


@router.get("/evaluations", response_model=EvaluationList,
            responses={401: {"description": "Not signed in"}, 503: {"description": "Unavailable"}})
async def list_evaluations(user: dict = Depends(get_current_user)):
    try:
        runs = await evaluation.list_runs()
    except PyMongoError:
        logger.exception("Evaluation list failed")
        raise _unavailable()
    return EvaluationList(items=[EvaluationSummary(
        run_id=r["run_id"], dataset_version=r["dataset_version"], split=r["split"],
        provider=r["provider"], is_test_provider=r["is_test_provider"], model_id=r.get("model_id"),
        sampling_profile=r["sampling_profile"], clips=r["clips"], frames=r["frames"],
        precision=r["metrics"].get("precision"), recall=r["metrics"].get("recall"),
        f1=r["metrics"].get("f1"), started_at=projects._utc(r["started_at"]),
    ) for r in runs])


@router.get("/evaluations/{run_id}", response_model=EvaluationRun,
            responses={401: {"description": "Not signed in"}, 404: {"description": "Not found"},
                       503: {"description": "Unavailable"}})
async def get_evaluation(run_id: str, user: dict = Depends(get_current_user)):
    try:
        doc = await evaluation.get_run(run_id)
    except PyMongoError:
        logger.exception("Evaluation read failed")
        raise _unavailable()
    if doc is None:
        raise ApiError(404, "evaluation_not_found", "Evaluation run not found")
    doc = {k: v for k, v in doc.items() if k != "_id"}
    doc["started_at"] = projects._utc(doc["started_at"])
    doc["finished_at"] = projects._utc(doc["finished_at"])
    return EvaluationRun(**doc)
