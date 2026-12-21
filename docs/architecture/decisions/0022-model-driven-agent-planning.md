# ADR 0022: Model-driven workflow planning with deterministic control

- Status: **Accepted** (agent, owner directive 2026-12-21). This amends
  ADR 0012, whose planner was deterministic by decision.
- Spend: **$0** by default (local model). `AGENT_PLANNER=bedrock` is billed
  and must be opted in by name.

## Context

ADR 0012 built a durable, leased, approval-gated workflow executor, but no
model chose any tool. The owner asked for genuine model-driven planning
without giving up the controls.

## Decision

1. **Who chooses.** `AGENT_PLANNER` takes three values:
   - `local` (default): the local LLM (`LOCAL_LLM_MODEL`, which defaults to
     the ADR 0021 vision model `qwen3.5:4b`, a tool-capable model).
   - `bedrock`: Amazon Nova through Converse. Not live-verified.
   - `rules`: the ADR 0012 fixed plan.
2. **Loop.**
   - Every run starts with `inspect_video`.
   - After each finished step, `agent_planner.next_step` asks the model for
     the next call as `{tool, args, rationale}` or `finish`.
   - The executor appends the step and runs it through the unchanged
     `agent.advance` path: allowlist, typed arguments, action-hash approval
     for spend and create steps, budgets, cancellation and leases.
3. **The model proposes and code decides.**
   - `validate` checks allowlist membership, the tool's Pydantic arguments
     and state preconditions. Preconditions include: no second analysis, no
     guidance or proposals before a result, proposals only if findings exist
     at the requested severity, each tool once, and no finish before a
     result.
   - A rejected proposal is returned to the model with the reason, which
     includes the allowed arguments, at most 2 times.
   - After that, or if the model is unreachable or returns malformed JSON,
     the **rule planner chooses** and the step records `planned_by: rules`
     and the fallback reason.
4. **Constrained decoding.** The Ollama `format` schema is an `anyOf` with
   one branch per tool, each carrying that tool's own argument schema with
   `additionalProperties: false`. This was added because the real model chose
   the right tool and then **invented an argument** (`start_analysis` with
   `max_severity`), which failed validation 3 times and fell back to the
   rules. With per-tool schemas, 3 consecutive real runs of the planning
   tests passed.
5. **Injection boundary.**
   - The planner sees only structured facts: states, counts by severity, the
     numeric results of finished steps, the budget, and the tool catalog with
     availability.
   - Frame text, finding descriptions, guideline passages and transcripts
     never reach it, and a test asserts that injected text is absent from
     the context.
   - The model cannot approve anything, and spend and create steps still
     wait for the owner.
6. **Provenance.**
   - Each step stores `planned_by` (`workflow`, `model` or `rules`),
     `planner_model` (`name@digest`), `rejected_proposals` (tool and reason)
     and `fallback_reason`.
   - The model's one-line rationale is shown as "Reason given". No private
     reasoning is requested (thinking is off) or stored.
   - The UI labels every step's planner and says "Choosing the next step…"
     while planning.
7. **Lease.** Planning on a CPU can take tens of seconds, so the run's lease
   is extended to cover the planning budget before the call. A lost claim
   stops the executor (fencing is unchanged).

## Evidence

- `tests/test_agent_planner.py`: boundary, preconditions, validation,
  replanning, fallback (unreachable, garbled, persistent bad proposals),
  rules mode never calling a model, and an end-to-end route test with the
  real FFmpeg pipeline in which every approval gate still holds.
- Real local model (`requires_local_model`): it proposed a valid next step in
  each of 3 states (unanalysed, analysed with findings, after proposals),
  planned by the model and not by fallback.
- Tool-selection accuracy over a larger labelled set is measured by the
  evaluation harness (see ADR 0024).

## Consequences

- Planning adds about 3-10 s per step with the local model on the
  development host.
- A weak or absent model degrades to the ADR 0012 behaviour, visibly.
