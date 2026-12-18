# ADR 0012 — Bounded review workflows: a deterministic planner over typed tools

- Status: **Accepted** (agent, under the owner's delegated authority of
  2026-12-19), upgrade Phase 6. Resolves the Phase 6 item of CLAUDE.md
  §11.0.1 ("reassess Strands Agents before building the agent layer").

## Context

PROMPTS.md asks for meaningful, bounded, auditable multi-step workflows over
the verified pipeline, policy and retrieval tools, with human approval bound
to exact actions, persisted state, budgets, cancellation and recovery - and
no fake chat, no arbitrary shell/network/browser automation.

## Options considered

- **Strands Agents (kept unimported since upgrade Phase 1).** A model-driven
  tool loop: the model chooses tools turn by turn. That needs a paid model call
  for every planning step (authorized spend is $0), makes the plan steerable by
  injected text in findings or guideline documents, and adds a framework whose
  behaviour no test in this repository exercises. Rejected for now.
- **LangGraph.** A graph runtime with checkpointing. Our durable claim/lease
  queue (videos, remediations, documents) already provides persistence,
  fencing and recovery; a second runtime would duplicate it. Rejected.
- **A persisted state machine in our own code. Chosen.**

## Decision

1. **Plan.** `agent.plan(record)` derives the steps from the video's real
   state - no model chooses tools: `inspect_video`, then (only if unanalysed)
   `start_analysis` + `await_analysis`, then `retrieve_guidance`,
   `propose_remediations`, `plan_verification`.
2. **Tools.** An allowlisted registry (`agent.TOOLS`) with Pydantic argument
   models (`extra="forbid"`), a declared effect (read / spend / create) and an
   approval flag. An unknown tool or argument fails the step. Every lookup is by
   the run's owner. Proposals go through the same function as the remediation
   route (`remediation_routes.propose_for_finding`), so the agent has no
   path with fewer checks.
3. **Approval.** Steps that spend (`start_analysis`) or create
   (`propose_remediations`) wait for approval of an ACTION HASH over the tool,
   arguments, video job state, attempt and (for proposals) the exact target
   findings. The hash is recomputed when the step executes; any difference
   voids the approval and asks again. An approval is a revision-conditioned
   write, so it is consumed once even when two arrive together (tested on
   real MongoDB).
4. **Budgets.** At most 12 executed steps, 1 analysis start, 5 proposals,
   30 minutes waiting for an analysis. Polling while the analysis runs does
   not count as a step.
5. **Execution.** `agent_runs` in MongoDB; the worker claims a run with a
   2-minute lease and advances it until it completes, needs approval, must
   wait (`not_before` + 3 s), or fails. A dead worker's lease expires and the
   next claim resumes at the first unfinished step; steps are idempotent.
   Cancel stops before the next step (it does not cancel a running analysis -
   that is the video's own cancel). A failed run can be retried from its
   failed step, at most 3 attempts.
6. **What is shown.** Observable steps only: label, effect, status, a one-line
   rationale, the tool's actual output summarised in words, errors, approvals
   and usage against budget. There is no hidden model reasoning to show.
7. **`/execute`** (honest 501 since upgrade Phase 1) now answers **410**
   `endpoint_retired`, pointing to `POST /videos/{id}/workflows`. There is no
   free-form goal agent.

## Consequences

- Planning is free and cannot be prompt-injected; the only spending step is
  approval-gated and uses the analysis pipeline's own budgets.
- The workflow is narrow by design: one template (`compliance_review`).
  Adding a model-driven planner later would need its own ADR, authorized
  spend, and the same tool registry and approval binding.
