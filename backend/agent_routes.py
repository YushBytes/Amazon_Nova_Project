"""Agent workflow routes (upgrade Phase 6, ADR 0012). Owner-only; another
account's run or video is 404.

    POST /videos/{v}/workflows                     plan and queue a compliance review
    GET  /videos/{v}/workflows                     the video's runs (latest 20)
    GET  /workflows/{r}                            one run: steps, outputs, approvals
    POST /workflows/{r}/steps/{i}/approve          approve exactly the pending action
    POST /workflows/{r}/steps/{i}/reject           decline it (the run is cancelled)
    POST /workflows/{r}/cancel
    POST /workflows/{r}/retry                      resume a failed run at its failed step
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import PyMongoError

import agent
import projects
import video_routes
from api_errors import ApiError
from auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["workflows"])


class RejectedProposalView(BaseModel):
    tool: str
    reason: str


class StepView(BaseModel):
    index: int
    tool: str
    label: str
    effect: Literal["read", "spend", "create"]
    rationale: str
    status: Literal["pending", "awaiting_approval", "running", "completed", "skipped",
                    "failed", "cancelled"]
    requires_approval: bool
    # Present only while the step waits for approval: approve with this exact value.
    pending_action_hash: str | None = None
    action_description: str | None = None
    approved_at: datetime | None = None
    output: dict[str, Any] | None = None
    error: str | None = None
    attempts: int
    started_at: datetime | None = None
    ended_at: datetime | None = None
    # ADR 0022 provenance: who chose this step. "workflow" = the fixed first
    # step, "model" = proposed by the planning model and accepted by
    # validation, "rules" = the deterministic planner (or its fallback).
    planned_by: Literal["workflow", "model", "rules"] = "rules"
    planner_model: str | None = None
    rejected_proposals: list[RejectedProposalView] = []
    fallback_reason: str | None = None


class RunView(BaseModel):
    run_id: str
    video_id: str
    workflow: str
    state: Literal["queued", "running", "awaiting_approval", "completed", "failed", "cancelled"]
    planner_mode: Literal["local", "rules", "bedrock"] = "rules"
    steps: list[StepView]
    usage: dict[str, int]
    budget: dict[str, int]
    cancel_requested: bool
    error: str | None = None
    retry_available: bool
    created_at: datetime
    updated_at: datetime
    ended_at: datetime | None = None


class RunList(BaseModel):
    items: list[RunView]


class ApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_hash: str = Field(min_length=64, max_length=64)


def _view(run: dict) -> RunView:
    steps = []
    for s in run["steps"]:
        spec = agent.TOOLS.get(s["tool"], {"label": s["tool"], "effect": "read", "approval": False})
        waiting = s["status"] == "awaiting_approval"
        steps.append(StepView(
            index=s["index"], tool=s["tool"], label=spec["label"], effect=spec["effect"],
            rationale=s.get("rationale") or "", status=s["status"],
            requires_approval=spec["approval"],
            pending_action_hash=s.get("pending_hash") if waiting else None,
            action_description=agent.describe_action(s, s.get("preview")) if spec["approval"] else None,
            approved_at=projects._utc((s.get("approval") or {}).get("approved_at")),
            output=s.get("output"), error=s.get("error"), attempts=int(s.get("attempts") or 0),
            started_at=projects._utc(s.get("started_at")), ended_at=projects._utc(s.get("ended_at")),
            planned_by=s.get("planned_by") or "rules", planner_model=s.get("planner_model"),
            rejected_proposals=[RejectedProposalView(**r) for r in s.get("rejected_proposals") or []],
            fallback_reason=s.get("fallback_reason"),
        ))
    return RunView(
        run_id=run["run_id"], video_id=run["video_id"], workflow=run["workflow"],
        state=run["state"], planner_mode=(run.get("planner") or {}).get("mode", "rules"),
        steps=steps, usage=run["usage"], budget=run["budget"],
        cancel_requested=bool(run.get("cancel_requested")), error=run.get("error"),
        retry_available=run["state"] == "failed" and int(run.get("attempt") or 0) + 1 < agent.MAX_RUN_ATTEMPTS,
        created_at=projects._utc(run["created_at"]), updated_at=projects._utc(run["updated_at"]),
        ended_at=projects._utc(run.get("ended_at")),
    )


def _not_found() -> ApiError:
    return ApiError(404, "workflow_not_found", "Workflow not found")


def _unavailable() -> ApiError:
    return ApiError(503, "store_unavailable", "Workflows are temporarily unavailable. Try again shortly.")


_ERRORS = {401: {"description": "Not signed in"}, 404: {"description": "Not found"},
           409: {"description": "Wrong state or stale approval"}, 503: {"description": "Unavailable"}}


def _dispatch() -> None:
    """Development `inline` mode: drive runs on a thread. Worker mode: the worker does."""
    import asyncio
    import threading

    import config

    if config.get_settings().job_execution_mode != config.INLINE_MODE:
        return

    async def drive():
        while await agent.advance() is not None:
            await asyncio.sleep(0.5)

    threading.Thread(target=lambda: asyncio.run(drive()), daemon=True,
                     name="novaflow-inline-workflow").start()


async def _run(run_id: str, user: dict) -> dict:
    if not (isinstance(run_id, str) and run_id.startswith("run_") and len(run_id) == 20):
        raise _not_found()
    try:
        run = await agent.get_run(run_id, user["sub"])
    except PyMongoError:
        logger.exception("Workflow read failed")
        raise _unavailable()
    if run is None:
        raise _not_found()
    return run


@router.post("/videos/{video_id}/workflows", response_model=RunView, status_code=201,
             responses=_ERRORS)
async def start_workflow(video_id: str, user: dict = Depends(get_current_user)):
    record = await video_routes._owned_video(video_id, user)
    if record.get("project_id"):
        await video_routes._owned_project(record["project_id"], user, require_active=True)
    if (record.get("upload") or {}).get("state", "complete") != "complete":
        raise ApiError(409, "upload_not_complete", "The upload has not finished.")
    try:
        if await agent.active_run_for(video_id, user["sub"]) is not None:
            raise ApiError(409, "workflow_active", "A review is already in progress for this video.")
        run = await agent.create_run(user["sub"], record)
    except PyMongoError:
        logger.exception("Workflow create failed")
        raise _unavailable()
    _dispatch()
    return _view(run)


@router.get("/videos/{video_id}/workflows", response_model=RunList, responses=_ERRORS)
async def list_workflows(video_id: str, user: dict = Depends(get_current_user)):
    await video_routes._owned_video(video_id, user)
    try:
        runs = await agent.list_runs(video_id, user["sub"])
    except PyMongoError:
        logger.exception("Workflow list failed")
        raise _unavailable()
    return RunList(items=[_view(r) for r in runs])


@router.get("/workflows/{run_id}", response_model=RunView, responses=_ERRORS)
async def get_workflow(run_id: str, user: dict = Depends(get_current_user)):
    return _view(await _run(run_id, user))


@router.post("/workflows/{run_id}/steps/{index}/approve", response_model=RunView, responses=_ERRORS)
async def approve_step(body: ApproveBody, run_id: str, index: int = Path(ge=0, le=agent.MAX_STEPS),
                       user: dict = Depends(get_current_user)):
    run = await _run(run_id, user)
    updated = await agent.approve(run, index, body.action_hash)
    if updated is None:
        raise ApiError(409, "approval_not_applicable",
                       "This step is not waiting for that approval. Reload the workflow: it may "
                       "have been approved already, or the video changed.")
    logger.info("Workflow %s step %d approved", run_id, index)
    _dispatch()
    return _view(updated)


@router.post("/workflows/{run_id}/steps/{index}/reject", response_model=RunView, responses=_ERRORS)
async def reject_step(run_id: str, index: int = Path(ge=0, le=agent.MAX_STEPS),
                      user: dict = Depends(get_current_user)):
    run = await _run(run_id, user)
    updated = await agent.reject(run, index)
    if updated is None:
        raise ApiError(409, "approval_not_applicable", "This step is not waiting for approval.")
    return _view(updated)


@router.post("/workflows/{run_id}/cancel", response_model=RunView, responses=_ERRORS)
async def cancel_workflow(run_id: str, user: dict = Depends(get_current_user)):
    run = await _run(run_id, user)
    updated = await agent.request_cancel(run)
    if updated is None:
        raise ApiError(409, "workflow_finished", "This workflow has already finished.")
    return _view(updated)


@router.post("/workflows/{run_id}/retry", response_model=RunView, responses=_ERRORS)
async def retry_workflow(run_id: str, user: dict = Depends(get_current_user)):
    run = await _run(run_id, user)
    if run["state"] != "failed":
        raise ApiError(409, "not_retryable", "Only a failed workflow can be retried.")
    updated = await agent.retry(run)
    if updated is None:
        raise ApiError(409, "not_retryable", "This workflow has used all of its retries.")
    _dispatch()
    return _view(updated)
