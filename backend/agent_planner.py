"""Model-driven planning for agent workflows (ADR 0022), with a rule fallback.

After each finished step a language model proposes the NEXT tool call
(`{"tool", "args", "rationale"}` or `finish`). The proposal is only a
proposal: `validate` checks it against the allowlist, the tool's typed
arguments and deterministic preconditions (no second analysis, no proposals
before results, each tool once). A rejected proposal is sent back with the
reason, at most `REPLANS` times. If the model is unreachable or keeps
proposing invalid calls, `rule_next` - the ADR 0012 planner - chooses, and
the step says so. Spend and create steps still stop for the owner's
approval in `agent.advance`; the model can never approve anything.

Prompt-injection boundary: the model sees only STRUCTURED facts - counts,
states, enums and numbers. It never sees frame text, finding descriptions,
document passages or transcripts (all derived from untrusted user media),
so text inside a video or a PDF cannot steer which tool runs.

The model's short public rationale is stored and shown; no private
reasoning is requested (thinking is off) or kept.
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter

from pydantic import BaseModel, ConfigDict, Field, ValidationError

import config

logger = logging.getLogger(__name__)

REPLANS = 2                 # re-asks after a rejected proposal
PLAN_TIMEOUT_SECONDS = 120  # the run's lease is extended to cover this
FINISH = "finish"

TOOL_HELP = {
    "inspect_video": "Read the video's state and result summary.",
    "start_analysis": "Start ONE analysis of the video by the analysis model. Needs the owner's approval.",
    "await_analysis": "Wait until a started analysis has finished and its result is published.",
    "retrieve_guidance": "Search this project's guideline documents for passages about the findings. "
                         "args: max_queries (1-8).",
    "propose_remediations": "Draft correction proposals for findings at or above a severity. Creates "
                            "records for review only; needs the owner's approval. "
                            "args: min_severity ('high' or 'medium'), max_proposals (1-5).",
    "plan_verification": "List what a re-analysis of a corrected video must show.",
}

SYSTEM = """You plan a brand-compliance review of ONE video by choosing the
next tool call. You receive structured facts as JSON: the video's state,
finding counts, the steps already done with their numeric results, the
remaining budget, and the tool catalog with whether each tool is available
now and why not.

Choose exactly one action:
- a tool whose "available" is true, with arguments that fit its description;
- or "finish" when the review is complete or nothing useful remains.

Guidance: a review needs an analysis result before anything about findings.
Retrieve guidance when there are findings and the video is in a project.
Propose remediations only for findings severe enough to correct; choose
min_severity from the severities that actually occur. Plan verification when
corrections were proposed. Never repeat a step.

Respond with ONE JSON object: {"tool": "...", "args": {...}, "rationale":
"one short sentence the owner will read"}."""


class Proposal(BaseModel):
    model_config = ConfigDict(extra="ignore")
    tool: str
    args: dict = Field(default_factory=dict)
    rationale: str = ""


def args_schema(tool: str) -> dict:
    """The exact JSON schema of a tool's arguments (no extra keys)."""
    import agent

    raw = agent.TOOLS[tool]["args"].model_json_schema()
    props = {name: {k: v for k, v in spec.items() if k in ("type", "enum", "minimum", "maximum")}
             for name, spec in (raw.get("properties") or {}).items()}
    return {"type": "object", "properties": props, "additionalProperties": False}


def _schema(tools: list[str]) -> dict:
    """Decoding constraint: one branch per tool with that tool's own args."""
    empty = {"type": "object", "properties": {}, "additionalProperties": False}
    return {"anyOf": [{"type": "object",
                       "properties": {"tool": {"type": "string", "enum": [name]},
                                      "args": empty if name == FINISH else args_schema(name),
                                      "rationale": {"type": "string"}},
                       "required": ["tool", "args", "rationale"]}
                      for name in [*tools, FINISH]]}


def _clean_rationale(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text[:240]


# ---------------------------------------------------------------------------
# Facts and preconditions (deterministic)
# ---------------------------------------------------------------------------

def _done(run: dict) -> set[str]:
    return {s["tool"] for s in run["steps"]}


def summarize(tool: str, output: dict | None) -> dict:
    """Only numbers, booleans and short enums from a step's output."""
    out = output or {}
    keep: dict = {}
    for key, value in out.items():
        if isinstance(value, bool) or isinstance(value, int):
            keep[key] = value
        elif isinstance(value, list):
            keep[key + "_count"] = len(value)
        elif key in {"job_state"} and isinstance(value, str):
            keep[key] = value[:20]
    return keep


def facts(run: dict, record: dict, findings: list[dict]) -> dict:
    import agent
    from job_state import coerce

    severities = Counter((f.get("risk_level") or "unreported") for f in findings)
    published = record.get("published") or {}
    policy = published.get("policy") or {}
    open_checks = sum(1 for c in policy.get("rule_checks", [])
                      if c.get("status") in ("findings", "not_observed", "failed"))
    tools = {}
    for name in agent.TOOLS:
        reason = precondition(name, run, record, findings)
        tools[name] = {"available": reason is None, "why_not": reason,
                       "needs_approval": agent.TOOLS[name]["approval"], "does": TOOL_HELP[name],
                       "args": args_schema(name)["properties"]}
    return {
        "video": {"analysed": record.get("published_attempt") is not None,
                  "job_state": coerce(record.get("status")).value,
                  "in_project": bool(record.get("project_id"))},
        "findings": {"total": len(findings), "by_severity": dict(severities),
                     "with_location": sum(1 for f in findings if f.get("bounding_box")),
                     "policy_checks_open": open_checks},
        "done": [{"tool": s["tool"], "status": s["status"],
                  "result": summarize(s["tool"], s.get("output"))} for s in run["steps"]],
        "budget": {"steps_left": agent.MAX_STEPS - run["usage"]["steps_run"],
                   "analysis_starts_left": 1 - run["usage"]["analysis_starts"],
                   "proposals_left": agent.MAX_PROPOSALS - run["usage"]["proposals_created"]},
        "tools": tools,
    }


def precondition(tool: str, run: dict, record: dict, findings: list[dict]) -> str | None:
    """Why `tool` may not run now, or None. The model never overrides this."""
    import agent
    from job_state import coerce

    if tool not in agent.TOOLS:
        return "not an allowed tool"
    if tool in _done(run):
        return "already done in this workflow"
    analysed = record.get("published_attempt") is not None
    state = coerce(record.get("status"))
    if tool == "start_analysis":
        if analysed:
            return "the video already has a result"
        if state.is_active:
            return "an analysis is already running"
        if run["usage"]["analysis_starts"] >= 1:
            return "the analysis budget is used"
    if tool == "await_analysis" and (analysed or not (state.is_active or "start_analysis" in _done(run))):
        return "no analysis is running" if not analysed else "the result is already published"
    if tool in ("retrieve_guidance", "propose_remediations", "plan_verification") and not analysed:
        return "needs a published analysis result"
    if tool in ("retrieve_guidance", "propose_remediations") and not findings:
        return "the result has no findings"
    if tool == "retrieve_guidance" and not record.get("project_id"):
        return "the video is not in a project"
    if tool == "propose_remediations" and run["usage"]["proposals_created"] >= agent.MAX_PROPOSALS:
        return "the proposal budget is used"
    return None


def validate(proposal: Proposal, run: dict, record: dict, findings: list[dict]) -> tuple[dict | None, str | None]:
    """(step, None) for an acceptable call, (None, None) for an acceptable
    finish, or (None, reason) to reject."""
    import agent

    if proposal.tool == FINISH:
        if record.get("published_attempt") is None and rule_next(run, record, findings) is not None:
            return None, "cannot finish before the video has a result"
        return None, None
    reason = precondition(proposal.tool, run, record, findings)
    if reason:
        return None, f"{proposal.tool}: {reason}"
    try:
        args = agent.TOOLS[proposal.tool]["args"].model_validate(proposal.args or {})
    except ValidationError:
        allowed = ", ".join(args_schema(proposal.tool)["properties"]) or "none - use {}"
        return None, (f"{proposal.tool}: arguments do not match the tool's schema "
                      f"(allowed arguments: {allowed})")
    if proposal.tool == "propose_remediations" and not agent._selected(findings, args):
        return None, f"no findings at severity {args.min_severity} or above"
    return {"tool": proposal.tool, "args": args.model_dump(),
            "rationale": _clean_rationale(proposal.rationale) or agent.TOOLS[proposal.tool]["label"]}, None


def rule_next(run: dict, record: dict, findings: list[dict]) -> dict | None:
    """ADR 0012's deterministic choice: the first rule-plan step still allowed."""
    import agent

    for step in agent.plan(record):
        if precondition(step["tool"], run, record, findings) is None:
            if step["tool"] == "propose_remediations" and not agent._selected(
                    findings, agent.ProposeArgs.model_validate(step["args"])):
                continue
            return {"tool": step["tool"], "args": step["args"], "rationale": step["rationale"]}
    return None


# ---------------------------------------------------------------------------
# Model calls
# ---------------------------------------------------------------------------

def planner_mode() -> str:
    return config.load_agent_planner()


def planner_model_id() -> str | None:
    mode = planner_mode()
    if mode == "local":
        import local_llm

        name = config.load_local_llm_model()
        try:
            return local_llm.model_identity(name)
        except local_llm.LocalModelError:
            return name
    if mode == "bedrock":
        return config.load_bedrock_model_id()
    return None


def _ask_local(messages: list[dict], schema: dict) -> str:
    import local_llm

    response = local_llm.chat(messages, model=config.load_local_llm_model(), format=schema,
                              max_tokens=300, timeout=PLAN_TIMEOUT_SECONDS)
    if response.get("done_reason") == "length":
        raise ValueError("truncated")
    return response["message"].get("content") or ""


def _ask_bedrock(messages: list[dict], schema: dict) -> str:
    """Amazon Nova through Converse (BILLED; only when AGENT_PLANNER=bedrock).
    Not live-verified: no paid call has been authorized."""
    import analysis_provider

    response = analysis_provider.bedrock_client().converse(
        modelId=config.load_bedrock_model_id(),
        system=[{"text": messages[0]["content"]}],
        messages=[{"role": m["role"], "content": [{"text": m["content"]}]} for m in messages[1:]],
        inferenceConfig={"maxTokens": 300, "temperature": 0.0},
    )
    return analysis_provider._response_text(response)


def propose(context: dict, feedback: list[str], ask=None) -> Proposal:
    """One model proposal. Raises on any transport or parse failure."""
    tools = list(context["tools"])
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps(context, sort_keys=True)}]
    for reason in feedback:
        messages.append({"role": "user", "content": "That proposal was rejected: " + reason
                         + ". Choose again from the available tools or finish."})
    if ask is None:
        ask = _ask_bedrock if planner_mode() == "bedrock" else _ask_local
    text = ask(messages, _schema(tools))
    return Proposal.model_validate(json.loads(text))


def next_step(run: dict, record: dict, findings: list[dict], ask=None) -> dict | None:
    """The next step to append (with provenance) or None to finish.

    Never raises for a model failure: it falls back to the rule planner and
    records why."""
    mode = planner_mode()
    fallback_reason = None
    rejected: list[dict] = []
    if mode != "rules":
        context = facts(run, record, findings)
        feedback: list[str] = []
        for _ in range(REPLANS + 1):
            try:
                proposal = propose(context, feedback, ask)
            except Exception as exc:  # transport, timeout, malformed JSON
                code = getattr(exc, "code", None) or type(exc).__name__
                logger.warning("Planner model unavailable (%s); using the rule planner", code)
                fallback_reason = f"The planning model was unavailable ({code})."
                break
            step, reason = validate(proposal, run, record, findings)
            if reason is None:
                if step is None:
                    return None if not rejected else _finish_marker(rejected)
                return {**step, "planned_by": "model", "planner_model": planner_model_id(),
                        "rejected_proposals": rejected}
            rejected.append({"tool": proposal.tool[:40], "reason": reason[:160]})
            feedback.append(reason)
        else:
            fallback_reason = f"The planning model's proposals were rejected {len(rejected)} times."
    step = rule_next(run, record, findings)
    if step is None:
        return None
    return {**step, "planned_by": "rules", "planner_model": None, "rejected_proposals": rejected,
            "fallback_reason": fallback_reason}


def _finish_marker(rejected: list[dict]) -> None:
    # A finish after rejections is still a finish; the rejections are logged
    # (counts only) because there is no step to attach them to.
    logger.info("Planner finished after %d rejected proposal(s)", len(rejected))
    return None


__all__ = ("FINISH", "Proposal", "REPLANS", "facts", "next_step", "planner_mode",
           "planner_model_id", "precondition", "propose", "rule_next", "summarize", "validate")


# ---------------------------------------------------------------------------
# Tool-selection evaluation (ADR 0024): `python agent_planner.py --evaluate`
# ---------------------------------------------------------------------------

def _case_state(case: dict) -> tuple[dict, dict, list[dict]]:
    run = {"run_id": "run_eval", "owner": "eval", "video_id": "vid_eval",
           "steps": [{"index": i, "tool": t, "status": "completed", "args": {}, "output": {}}
                     for i, t in enumerate(case["done"])],
           "usage": {"analysis_starts": int("start_analysis" in case["done"]),
                     "proposals_created": 0, "steps_run": len(case["done"])}}
    record = {"video_id": "vid_eval", "status": case["status"],
              "project_id": "prj_eval" if case["project"] else None,
              "published_attempt": 1 if case["analysed"] else None, "published": {}}
    findings = [{"frame_number": i, "detection_index": 0, "risk_level": s,
                 "bounding_box": [100, 100, 300, 300]} for i, s in enumerate(case["severities"])]
    return run, record, findings


def evaluate(path=None, ask=None) -> dict:
    """Score tool selection on labelled cases. Counts the FIRST proposal (the
    model's own choice) and the final outcome after validation/replanning."""
    import time
    from pathlib import Path

    path = Path(path or Path(__file__).parent / "evaluation" / "planner-v1.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for case in data["cases"]:
        run, record, findings = _case_state(case)
        first: dict = {}

        def recording(messages, schema, _first=first):
            text = (ask or (_ask_bedrock if planner_mode() == "bedrock" else _ask_local))(messages, schema)
            if not _first:
                _first["text"] = text
            return text

        started = time.perf_counter()
        step = next_step(run, record, findings, recording)
        seconds = time.perf_counter() - started
        try:
            proposal = Proposal.model_validate(json.loads(first.get("text") or "{}"))
            chosen = proposal.tool
            valid = validate(proposal, run, record, findings)[1] is None
        except Exception:
            chosen, valid = None, False
        final = FINISH if step is None else step["tool"]
        rows.append({"id": case["id"], "accept": case["accept"], "first": chosen,
                     "first_valid": valid, "first_correct": chosen in case["accept"],
                     "final": final, "final_correct": final in case["accept"],
                     "by_model": step is None or step["planned_by"] == "model",
                     "seconds": round(seconds, 2)})
    n = len(rows)
    rate = lambda key: round(sum(r[key] for r in rows) / n, 3)  # noqa: E731
    return {"dataset": data["version"], "cases": n, "planner": planner_mode(),
            "model_id": planner_model_id(),
            "first_proposal_valid": rate("first_valid"), "first_proposal_correct": rate("first_correct"),
            "final_correct": rate("final_correct"), "planned_by_model": rate("by_model"),
            "mean_seconds": round(sum(r["seconds"] for r in rows) / n, 2), "rows": rows}


if __name__ == "__main__":
    import sys

    if "--evaluate" in sys.argv:
        print(json.dumps(evaluate(), indent=1))
