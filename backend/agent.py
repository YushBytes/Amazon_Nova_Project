"""Bounded, auditable agent workflows over NovaFlow's own tools (upgrade Phase 6, ADR 0012).

WHAT THIS IS
------------
A workflow is a persisted run of typed TOOL STEPS over one video:

    inspect_video -> [start_analysis* -> await_analysis] -> retrieve_guidance
                  -> propose_remediations* -> plan_verification

(* needs human approval). Two planners (ADR 0022, `AGENT_PLANNER`):
`rules` computes the whole plan deterministically from the video's state;
`local` (default) or `bedrock` lets a language model choose each next step
from structured facts only, and `agent_planner.validate` accepts or rejects
every proposal deterministically, falling back to the rule planner. Either
way the model never approves, never sees untrusted text, and only reaches
allowlisted tools. Each step runs through an ALLOWLISTED
registry with validated arguments; there is no shell, network, browser or
free-form tool. Every step records its input, output, timing, attempts and a
one-line rationale; private model reasoning is never stored or shown (there
is none: no step prompts a model to plan).

CONTROL
-------
* Approvals are bound to an ACTION HASH over the exact action and the video
  state it was computed from. If the state changes before the step executes,
  the approval is void and the step asks again. Approving twice, or with a
  stale hash, is a conflict.
* Budgets: at most MAX_STEPS executed steps, one analysis start, at most
  MAX_PROPOSALS proposals, and a wall-clock limit on waiting for analysis.
* Cancellation is checked between steps; a running analysis is NOT
  cancelled by cancelling the workflow (that is the video's own cancel).
* The executor claims a run with a lease (like the job queue). A worker that
  dies leaves a lease that expires; the next claim resumes at the first
  unfinished step. Steps are idempotent (start_analysis checks the job state;
  proposals are idempotent per finding).
* Spending: only start_analysis can cause model calls (the analysis
  pipeline's own budgets apply). It is approval-gated.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pymongo import ASCENDING, DESCENDING, ReturnDocument

from db import get_database

logger = logging.getLogger(__name__)

COLLECTION = "agent_runs"
WORKFLOW = "compliance_review"
MAX_STEPS = 12
MAX_PROPOSALS = 5
ANALYSIS_WAIT = timedelta(minutes=30)
POLL_DELAY = timedelta(seconds=3)
LEASE = timedelta(minutes=2)
MAX_RUN_ATTEMPTS = 3
TERMINAL = ("completed", "failed", "cancelled")
ACTIVE = ("queued", "running", "awaiting_approval")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AgentError(RuntimeError):
    """A step failed for a reason safe to show the owner."""


class Waiting(Exception):
    """The step is not finished (e.g. analysis still running); poll again."""


# ---------------------------------------------------------------------------
# Tools: typed arguments, declared effect, approval requirement
# ---------------------------------------------------------------------------

class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProposeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_proposals: int = Field(default=MAX_PROPOSALS, ge=1, le=MAX_PROPOSALS)
    min_severity: Literal["high", "medium"] = "high"


class GuidanceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_queries: int = Field(default=5, ge=1, le=8)


TOOLS: dict[str, dict] = {
    "inspect_video": {"args": NoArgs, "effect": "read", "approval": False,
                      "label": "Inspect the video"},
    "start_analysis": {"args": NoArgs, "effect": "spend", "approval": True,
                       "label": "Start analysis"},
    "await_analysis": {"args": NoArgs, "effect": "read", "approval": False,
                       "label": "Wait for the analysis"},
    "retrieve_guidance": {"args": GuidanceArgs, "effect": "read", "approval": False,
                          "label": "Retrieve guideline evidence"},
    "propose_remediations": {"args": ProposeArgs, "effect": "create", "approval": True,
                             "label": "Propose remediations"},
    "plan_verification": {"args": NoArgs, "effect": "read", "approval": False,
                          "label": "Plan verification"},
}


def _step(index: int, tool: str, args: dict, why: str, **provenance) -> dict:
    return {"index": index, "tool": tool, "args": args, "rationale": why, "status": "pending",
            "output": None, "error": None, "approval": None, "pending_hash": None,
            "attempts": 0, "started_at": None, "ended_at": None, **provenance}


def plan(record: dict) -> list[dict]:
    """The deterministic (rule) plan for a video in its current state."""
    analysed = record.get("published_attempt") is not None
    steps = [("inspect_video", {}, "Read the video's current state and result.")]
    if not analysed:
        steps += [
            ("start_analysis", {}, "There is no published result, so the video must be analysed. "
             "This calls the analysis provider and needs your approval."),
            ("await_analysis", {}, "Wait until every sampled frame is analysed and the result is published."),
        ]
    steps += [
        ("retrieve_guidance", {"max_queries": 5},
         "Find passages in this project's guidelines that relate to the findings."),
        ("propose_remediations", {"max_proposals": MAX_PROPOSALS, "min_severity": "high"},
         "Draft remediation proposals for high-severity findings. Creates records for you to "
         "review; nothing is changed in the video. Needs your approval."),
        ("plan_verification", {}, "List what a re-analysis would have to show after a correction."),
    ]
    return [_step(i, tool, args, why, planned_by="rules") for i, (tool, args, why) in enumerate(steps)]


def _validated(step: dict) -> BaseModel:
    spec = TOOLS.get(step.get("tool"))
    if spec is None:
        raise AgentError(f"The tool {step.get('tool')!r} is not allowed.")
    try:
        return spec["args"].model_validate(step.get("args") or {})
    except ValidationError as exc:
        raise AgentError("The step's arguments are not valid.") from exc


# ---------------------------------------------------------------------------
# Tool implementations. Each receives the run (ownership already enforced:
# every lookup is by the run's owner) and returns a JSON-able summary.
# ---------------------------------------------------------------------------

async def _video(run: dict) -> dict:
    import video_repo

    record = await video_repo.get_video(run["video_id"])
    if record.get("owner") != run["owner"]:
        raise AgentError("The video is no longer accessible.")
    return record


async def _findings(run: dict, record: dict) -> list[dict]:
    import frame_store
    import issues

    attempt = record.get("published_attempt")
    if attempt is None:
        return []
    rows = await frame_store.attempt_frames(run["video_id"], int(attempt))
    out = []
    for row in rows:
        if row.get("owner") not in (None, run["owner"]):
            continue
        for index, det in enumerate(row.get("detections") or []):
            out.append({"frame_number": int(row["frame_number"]), "detection_index": index,
                        "timestamp": float(row.get("timestamp") or 0), **det})
    # Each finding takes its issue's one severity (the brand rule's, if any),
    # and one finding per issue leads. A name the owner allows never leads.
    published = record.get("published") or {}
    built = issues.build(rows, published.get("policy"), published)
    level, leads = {}, set()
    for issue in built["issues"]:
        for f in issue["findings"]:
            level[(f["frame_number"], f["detection_index"])] = issue["severity"]
        if issue["findings"]:
            leads.add((issue["evidence"]["frame_number"], issue["evidence"]["detection_index"]))
    for f in out:
        key = (f["frame_number"], f["detection_index"])
        f["risk_level"] = level.get(key, f.get("risk_level"))
        f["lead"] = key in leads
    return out


async def tool_inspect_video(run, args) -> dict:
    record = await _video(run)
    published = record.get("published") or {}
    findings = await _findings(run, record)
    return {"job_state": record.get("status"), "analysed": record.get("published_attempt") is not None,
            "findings": len(findings),
            "policy": (published.get("policy") or {}).get("name") or "Baseline (four fixed categories)",
            "provider": published.get("provider")}


async def tool_start_analysis(run, args) -> dict:
    import pipeline
    from job_state import coerce

    record = await _video(run)
    state = coerce(record.get("status"))
    if state.is_active or record.get("published_attempt") is not None:
        return {"started": False, "reason": "Analysis is already running or finished."}
    if run["usage"]["analysis_starts"] >= 1:
        raise AgentError("The workflow's budget allows one analysis start.")
    try:
        updated = await pipeline.submit(run["video_id"], allow_retry=True)
    except pipeline.PipelineError as exc:
        raise AgentError(str(exc)) from exc
    run["usage"]["analysis_starts"] += 1
    _dispatch_job(run["video_id"])
    return {"started": True, "job_state": updated.get("status")}


def _dispatch_job(video_id: str) -> None:
    import video_routes

    video_routes._dispatch_inline(video_id)


async def tool_await_analysis(run, args) -> dict:
    from job_state import coerce

    record = await _video(run)
    state = coerce(record.get("status"))
    if state.value == "completed" and record.get("published_attempt") is not None:
        return {"job_state": "completed", "attempt": int(record["published_attempt"])}
    if state.is_terminal:
        raise AgentError(record.get("error_summary") or "The analysis did not finish.")
    deadline = run.get("wait_deadline")
    if deadline is not None and _aware(deadline) < _now():
        raise AgentError("The analysis took longer than the workflow's waiting budget.")
    raise Waiting()


async def tool_retrieve_guidance(run, args: GuidanceArgs) -> dict:
    import document_routes

    record = await _video(run)
    findings = await _findings(run, record)
    rules = {r["rule_id"]: r for r in ((record.get("published") or {}).get("policy") or {}).get("rules", [])}
    queries: list[str] = []
    for f in findings:
        rule = rules.get(f.get("rule_id") or "")
        text = (f"{rule['title']} {rule.get('description') or ''}" if rule
                else f"{f.get('category') or ''} {f.get('description') or ''}").strip()
        if text and text not in queries:
            queries.append(text)
        if len(queries) >= args.max_queries:
            break
    if not record.get("project_id"):
        return {"queries": len(queries), "citations": [], "note": "The video is not in a project."}
    citations = []
    for q in queries:
        for hit in await document_routes.search(run["owner"], record["project_id"], q, 1):
            citations.append({"query": q[:120], "filename": hit.get("filename"), "page": hit["page"],
                              "document_id": hit["document_id"],
                              "excerpt": hit.get("excerpt") or hit["text"][:300]})
    return {"queries": len(queries), "citations": citations,
            "note": None if citations else "No guideline passage was relevant enough to cite."}


SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}


def _selected(findings: list[dict], args: ProposeArgs) -> list[dict]:
    """One target per ISSUE (its clearest finding), never one per frame."""
    floor = SEVERITY_RANK[args.min_severity]
    chosen = [f for f in findings if f.get("lead", True)
              and SEVERITY_RANK.get(f.get("risk_level") or "", 0) >= floor]
    return chosen[: args.max_proposals]


async def tool_propose_remediations(run, args: ProposeArgs) -> dict:
    from fastapi import HTTPException

    import remediation_routes

    record = await _video(run)
    chosen = _selected(await _findings(run, record), args)
    created, existing, skipped = [], [], []
    for f in chosen:
        if run["usage"]["proposals_created"] >= MAX_PROPOSALS:
            skipped.append({"frame_number": f["frame_number"], "reason": "Proposal budget reached."})
            continue
        try:
            view, made = await remediation_routes.propose_for_finding(
                record, f["frame_number"], f["detection_index"], run["owner"])
        except HTTPException as exc:
            skipped.append({"frame_number": f["frame_number"], "reason": str(exc.detail)})
            continue
        if made:
            run["usage"]["proposals_created"] += 1
            created.append(view.get("remediation_id"))
        else:
            existing.append(view.get("remediation_id"))
    return {"eligible": len(chosen), "created": created, "already_open": existing, "skipped": skipped}


async def tool_plan_verification(run, args) -> dict:
    record = await _video(run)
    policy = (record.get("published") or {}).get("policy")
    checks = []
    if policy:
        for c in policy.get("rule_checks", []):
            if c["status"] in ("findings", "not_observed", "failed"):
                checks.append({"rule_id": c["rule_id"], "status_now": c["status"]})
    return {
        "rules_to_recheck": checks,
        "steps": [
            "Choose how to correct each approved proposal: blur, mask or a replacement image.",
            "Build the corrected video; the original is never modified.",
            "The corrected video is analysed in its own right; only that result can verify it.",
        ],
    }


IMPLEMENTATIONS = {
    "inspect_video": tool_inspect_video,
    "start_analysis": tool_start_analysis,
    "await_analysis": tool_await_analysis,
    "retrieve_guidance": tool_retrieve_guidance,
    "propose_remediations": tool_propose_remediations,
    "plan_verification": tool_plan_verification,
}


# ---------------------------------------------------------------------------
# Approval binding
# ---------------------------------------------------------------------------

async def action_hash(run: dict, step: dict) -> str:
    """Hash of the exact action and the state it was judged against."""
    record = await _video(run)
    basis: dict[str, Any] = {"run": run["run_id"], "step": step["index"], "tool": step["tool"],
                             "args": step.get("args") or {}, "video": run["video_id"],
                             "job_state": record.get("status"),
                             "attempt": record.get("attempt"),
                             "published_attempt": record.get("published_attempt")}
    if step["tool"] == "propose_remediations":
        args = ProposeArgs.model_validate(step.get("args") or {})
        basis["targets"] = [(f["frame_number"], f["detection_index"])
                            for f in _selected(await _findings(run, record), args)]
    return hashlib.sha256(json.dumps(basis, sort_keys=True, default=str).encode()).hexdigest()


def describe_action(step: dict, preview: dict | None = None) -> str:
    if step["tool"] == "start_analysis":
        return "Start one analysis of this video. Each sampled frame is sent to the analysis provider."
    if step["tool"] == "propose_remediations":
        n = (preview or {}).get("targets")
        # Describe the threshold this step will actually use, not the default.
        # Read, not validated: a tampered step must still render (it fails when run).
        floor = (step.get("args") or {}).get("min_severity", "high")
        which = "medium- or high-severity" if floor == "medium" else "high-severity"
        return (f"Create up to {n if n is not None else MAX_PROPOSALS} remediation proposal(s) for "
                f"{which} issues. Proposals are records for review; the video is not changed.")
    return TOOLS[step["tool"]]["label"]


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

async def ensure_indexes(database=None) -> None:
    if database is None:
        database = await get_database()
    col = database[COLLECTION]
    await col.create_index([("run_id", ASCENDING)], unique=True, name="run_id")
    await col.create_index([("owner", ASCENDING), ("video_id", ASCENDING), ("created_at", DESCENDING)],
                           name="owner_video_created")
    await col.create_index([("state", ASCENDING), ("lease_until", ASCENDING)], name="queue")


def _aware(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


async def create_run(owner: str, record: dict) -> dict:
    import agent_planner

    now = _now()
    mode = agent_planner.planner_mode()
    steps = plan(record) if mode == "rules" else [_step(
        0, "inspect_video", {}, "Every review starts by reading the video's current state.",
        planned_by="workflow")]
    run = {"run_id": "run_" + uuid.uuid4().hex[:16], "owner": owner, "video_id": record["video_id"],
           "project_id": record.get("project_id"), "workflow": WORKFLOW, "state": "queued",
           "planner": {"mode": mode},
           "steps": steps, "usage": {"analysis_starts": 0, "proposals_created": 0, "steps_run": 0},
           "budget": {"max_steps": MAX_STEPS, "max_analysis_starts": 1, "max_proposals": MAX_PROPOSALS,
                      "analysis_wait_minutes": int(ANALYSIS_WAIT.total_seconds() // 60)},
           "claim_id": None, "lease_until": None, "not_before": None, "wait_deadline": None,
           "cancel_requested": False, "attempt": 0, "error": None, "revision": 1,
           "created_at": now, "updated_at": now, "ended_at": None}
    database = await get_database()
    await database[COLLECTION].insert_one(dict(run))
    return run


async def get_run(run_id: str, owner: str) -> dict | None:
    database = await get_database()
    return await database[COLLECTION].find_one({"run_id": run_id, "owner": owner})


async def active_run_for(video_id: str, owner: str) -> dict | None:
    database = await get_database()
    return await database[COLLECTION].find_one(
        {"video_id": video_id, "owner": owner, "state": {"$in": list(ACTIVE)}})


async def list_runs(video_id: str, owner: str) -> list[dict]:
    database = await get_database()
    cursor = database[COLLECTION].find({"video_id": video_id, "owner": owner}).sort(
        "created_at", DESCENDING).limit(20)
    return [r async for r in cursor]


async def _claim(run_id: str | None = None) -> dict | None:
    database = await get_database()
    now = _now()
    query: dict = {"state": {"$in": ["queued", "running"]},
                   "$or": [{"lease_until": None}, {"lease_until": {"$lt": now}}],
                   "$and": [{"$or": [{"not_before": None}, {"not_before": {"$lte": now}}]}]}
    if run_id:
        query["run_id"] = run_id
    return await database[COLLECTION].find_one_and_update(
        query, {"$set": {"state": "running", "claim_id": uuid.uuid4().hex,
                         "lease_until": now + LEASE, "updated_at": now}},
        return_document=ReturnDocument.AFTER)


async def _save(run: dict, **fields) -> bool:
    """Fenced write of the run's steps/usage/state by the current claim."""
    database = await get_database()
    update = {"steps": run["steps"], "usage": run["usage"], "updated_at": _now(), **fields}
    result = await database[COLLECTION].update_one(
        {"run_id": run["run_id"], "claim_id": run["claim_id"]},
        {"$set": update, "$inc": {"revision": 1}})
    return getattr(result, "matched_count", 0) == 1


async def _cancel_requested(run: dict) -> bool:
    database = await get_database()
    doc = await database[COLLECTION].find_one({"run_id": run["run_id"]})
    return bool(doc and doc.get("cancel_requested"))


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------

async def advance(run_id: str | None = None) -> dict | None:
    """Claim one runnable run and execute steps until it finishes, needs
    approval, must wait, or fails. Returns the run after, or None if nothing
    was claimable."""
    run = await _claim(run_id)
    if run is None:
        return None
    release = {"claim_id": None, "lease_until": None}
    while True:
        step = next((s for s in run["steps"] if s["status"] not in ("completed", "skipped")), None)
        if step is None:
            if (run.get("planner") or {}).get("mode", "rules") == "rules":
                break
            try:
                step = await _plan_next(run)
            except _ClaimLost:
                logger.warning("Lost the claim on workflow %s while planning", run["run_id"])
                return run
            except AgentError as exc:
                await _save(run, state="failed", error=str(exc), ended_at=_now(), **release)
                return run
            except Exception:
                logger.exception("Planning workflow %s failed", run["run_id"])
                await _save(run, state="failed", error="Planning the next step failed. You can retry.",
                            ended_at=_now(), **release)
                return run
            if step is None:
                break
        if await _cancel_requested(run):
            for s in run["steps"]:
                if s["status"] in ("pending", "awaiting_approval", "running"):
                    s["status"] = "cancelled"
            await _save(run, state="cancelled", ended_at=_now(), **release)
            return run
        if run["usage"]["steps_run"] >= MAX_STEPS:
            step["status"] = "failed"
            step["error"] = "The workflow reached its step budget."
            await _save(run, state="failed", error=step["error"], ended_at=_now(), **release)
            return run
        try:
            args = _validated(step)
            spec = TOOLS[step["tool"]]
            if spec["approval"]:
                current = await action_hash(run, step)
                approval = step.get("approval") or {}
                if approval.get("action_hash") != current:
                    stale = bool(approval)
                    step["status"] = "awaiting_approval"
                    step["approval"] = None
                    step["pending_hash"] = current
                    step["error"] = ("The video changed after you approved this step; approve "
                                     "it again.") if stale else None
                    if step["tool"] == "propose_remediations":
                        record = await _video(run)
                        step["preview"] = {"targets": len(_selected(await _findings(run, record), args))}
                    await _save(run, state="awaiting_approval", **release)
                    return run
            if step["tool"] == "await_analysis" and run.get("wait_deadline") is None:
                run["wait_deadline"] = _now() + ANALYSIS_WAIT
            step["status"] = "running"
            step["attempts"] += 1
            step["started_at"] = step["started_at"] or _now()
            run["usage"]["steps_run"] += 1
            output = await IMPLEMENTATIONS[step["tool"]](run, args)
        except Waiting:
            run["usage"]["steps_run"] -= 1      # polling is not a new step
            step["attempts"] -= 1
            step["status"] = "running"
            await _save(run, state="running", not_before=_now() + POLL_DELAY,
                        wait_deadline=run.get("wait_deadline"), **release)
            return run
        except AgentError as exc:
            step["status"] = "failed"
            step["error"] = str(exc)
            step["ended_at"] = _now()
            await _save(run, state="failed", error=str(exc), ended_at=_now(), **release)
            return run
        except Exception:
            logger.exception("Workflow step %s failed", step.get("tool"))
            step["status"] = "failed"
            step["error"] = "The step failed unexpectedly. You can retry the workflow."
            step["ended_at"] = _now()
            await _save(run, state="failed", error=step["error"], ended_at=_now(), **release)
            return run
        step["status"] = "completed"
        step["output"] = output
        step["error"] = None
        step["ended_at"] = _now()
        if not await _save(run):
            logger.warning("Lost the claim on workflow %s", run["run_id"])
            return run
    await _save(run, state="completed", ended_at=_now(), **release)
    run["state"] = "completed"
    return run


class _ClaimLost(Exception):
    pass


async def _plan_next(run: dict) -> dict | None:
    """Ask the planner for the next step and append it, or None to finish."""
    import asyncio

    import agent_planner

    if run["usage"]["steps_run"] >= MAX_STEPS or len(run["steps"]) >= MAX_STEPS:
        return None
    record = await _video(run)
    findings = await _findings(run, record)
    # The model call can take a while on a CPU; hold the lease through it.
    hold = LEASE + timedelta(seconds=agent_planner.PLAN_TIMEOUT_SECONDS * (agent_planner.REPLANS + 1))
    if not await _save(run, lease_until=_now() + hold):
        raise _ClaimLost()
    decided = await asyncio.to_thread(agent_planner.next_step, run, record, findings)
    if decided is None:
        return None
    step = _step(len(run["steps"]), decided["tool"], decided["args"], decided["rationale"],
                 planned_by=decided["planned_by"], planner_model=decided.get("planner_model"),
                 rejected_proposals=decided.get("rejected_proposals") or [],
                 fallback_reason=decided.get("fallback_reason"))
    run["steps"].append(step)
    if not await _save(run, lease_until=_now() + LEASE):
        raise _ClaimLost()
    return step


async def _step_update(run: dict, index: int, mutate, run_fields: dict) -> dict | None:
    """Revision-conditioned read-modify-write of one step: exactly one of two
    concurrent decisions on the same run wins, the other matches nothing."""
    database = await get_database()
    current = await database[COLLECTION].find_one({"run_id": run["run_id"], "owner": run["owner"]})
    if current is None or current["state"] != "awaiting_approval":
        return None
    if not 0 <= index < len(current["steps"]):
        return None
    step = current["steps"][index]
    if step["status"] != "awaiting_approval" or not mutate(step):
        return None
    return await database[COLLECTION].find_one_and_update(
        {"run_id": run["run_id"], "revision": current["revision"]},
        {"$set": {"steps": current["steps"], "updated_at": _now(), **run_fields},
         "$inc": {"revision": 1}},
        return_document=ReturnDocument.AFTER)


async def approve(run: dict, index: int, given_hash: str) -> dict | None:
    """Record approval of step `index` for exactly `given_hash`. None if the
    step is not awaiting approval or the hash is not the pending one."""
    def mutate(step):
        if step.get("pending_hash") != given_hash:
            return False
        step["approval"] = {"action_hash": given_hash, "approved_at": _now()}
        step["status"] = "pending"
        return True

    return await _step_update(run, index, mutate, {"state": "queued"})


async def reject(run: dict, index: int) -> dict | None:
    def mutate(step):
        step["status"] = "cancelled"
        step["error"] = "You declined this step."
        return True

    return await _step_update(run, index, mutate, {"state": "cancelled", "ended_at": _now()})


async def request_cancel(run: dict) -> dict | None:
    """Queued/awaiting runs cancel now; a running one stops before its next step."""
    database = await get_database()
    col = database[COLLECTION]
    done = await col.find_one_and_update(
        {"run_id": run["run_id"], "state": {"$in": ["queued", "awaiting_approval"]},
         "claim_id": None},
        {"$set": {"state": "cancelled", "cancel_requested": True, "ended_at": _now(),
                  "updated_at": _now()}, "$inc": {"revision": 1}},
        return_document=ReturnDocument.AFTER)
    if done is not None:
        return done
    return await col.find_one_and_update(
        {"run_id": run["run_id"], "state": {"$in": list(ACTIVE)}},
        {"$set": {"cancel_requested": True, "updated_at": _now()}},
        return_document=ReturnDocument.AFTER)


async def retry(run: dict) -> dict | None:
    """A failed run resumes at its failed step (bounded)."""
    if int(run.get("attempt") or 0) + 1 >= MAX_RUN_ATTEMPTS:
        return None
    steps = run["steps"]
    for s in steps:
        if s["status"] == "failed":
            s["status"] = "pending"
            s["error"] = None
    database = await get_database()
    return await database[COLLECTION].find_one_and_update(
        {"run_id": run["run_id"], "state": "failed", "revision": run["revision"]},
        {"$set": {"state": "queued", "steps": steps, "error": None, "ended_at": None,
                  "wait_deadline": None, "updated_at": _now()},
         "$inc": {"attempt": 1, "revision": 1}},
        return_document=ReturnDocument.AFTER)


__all__ = ("ACTIVE", "AgentError", "IMPLEMENTATIONS", "MAX_PROPOSALS", "MAX_STEPS", "TOOLS",
           "action_hash", "active_run_for", "advance", "approve", "create_run", "describe_action",
           "ensure_indexes", "get_run", "list_runs", "plan", "reject", "request_cancel", "retry")
