"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import type { Tone } from "@/components/ui/tone";
import { ApiError, describeError } from "@/lib/api/client";
import {
  approveStep,
  cancelWorkflow,
  listWorkflows,
  rejectStep,
  retryWorkflow,
  startWorkflow,
  type WorkflowRun,
  type WorkflowStep,
} from "@/lib/api/workflows";
import { useAccount, userKey } from "@/features/session/session";
import { modelName } from "@/lib/provider";
import { InlineError } from "@/features/projects/project-dialogs";

const RUN_STATE: Record<WorkflowRun["state"], { label: string; tone: Tone }> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "info" },
  awaiting_approval: { label: "Needs your approval", tone: "warning" },
  completed: { label: "Completed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

const STEP_STATE: Record<WorkflowStep["status"], { label: string; tone: Tone }> = {
  pending: { label: "Not started", tone: "neutral" },
  awaiting_approval: { label: "Waiting for you", tone: "warning" },
  running: { label: "In progress", tone: "info" },
  completed: { label: "Done", tone: "success" },
  skipped: { label: "Skipped", tone: "neutral" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

const EFFECT: Record<WorkflowStep["effect"], string> = {
  read: "Read-only",
  spend: "Calls the analysis provider",
  create: "Creates records",
};

const active = (run: WorkflowRun | undefined) =>
  run !== undefined && ["queued", "running", "awaiting_approval"].includes(run.state);

/** One sentence per tool from its real output; nothing invented when absent. */
export function summarize(step: WorkflowStep): string | null {
  const o = step.output as Record<string, unknown> | null | undefined;
  if (!o) return null;
  const n = (v: unknown) => (typeof v === "number" ? v : Array.isArray(v) ? v.length : 0);
  switch (step.tool) {
    case "inspect_video":
      return o.analysed
        ? `Analysed: ${n(o.findings)} finding(s), checked against ${String(o.policy)}.`
        : "Not analysed yet.";
    case "start_analysis":
      return o.started ? "Analysis queued." : String(o.reason ?? "Not started.");
    case "await_analysis":
      return `Analysis published (run ${String(o.attempt)}).`;
    case "retrieve_guidance":
      return n(o.citations)
        ? `${n(o.citations)} guideline passage(s) cited for ${n(o.queries)} finding(s).`
        : String(o.note ?? "No guideline passages found.");
    case "propose_remediations":
      return `${n(o.created)} proposal(s) created, ${n(o.already_open)} already open, ${n(o.skipped)} skipped (of ${n(o.eligible)} eligible).`;
    case "plan_verification":
      return `${n(o.rules_to_recheck)} rule(s) to re-check after a correction.`;
    default:
      return null;
  }
}

function useRuns(videoId: string) {
  const { id } = useAccount();
  return useQuery({
    queryKey: userKey(id, "workflows", videoId),
    queryFn: ({ signal }) => listWorkflows(videoId, signal),
    refetchInterval: (query) => (active(query.state.data?.items[0]) ? 2000 : false),
  });
}

function useAct(videoId: string) {
  const client = useQueryClient();
  const { id } = useAccount();
  return useMutation({
    mutationFn: (action: () => Promise<WorkflowRun>) => action(),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: userKey(id, "workflows", videoId) });
      // A started analysis or new proposals change the video too.
      void client.invalidateQueries({ queryKey: userKey(id, "videos") });
    },
  });
}

function Approval({
  run,
  step,
  act,
}: {
  run: WorkflowRun;
  step: WorkflowStep;
  act: ReturnType<typeof useAct>;
}) {
  return (
    <div
      role="group"
      aria-label="Approval needed"
      className="border-warning bg-raised flex flex-col gap-3 border-l-2 p-4"
    >
      <p className="type-label">Approve this step?</p>
      <p className="type-small text-ink-2">{step.action_description}</p>
      {step.error ? <p className="type-small text-warning">{step.error}</p> : null}
      <div className="flex flex-wrap gap-3">
        <Button
          size="sm"
          loading={act.isPending}
          onClick={() =>
            act.mutate(() => approveStep(run.run_id, step.index, step.pending_action_hash ?? ""))
          }
        >
          Approve
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={act.isPending}
          onClick={() => act.mutate(() => rejectStep(run.run_id, step.index))}
        >
          Decline
        </Button>
      </div>
    </div>
  );
}

const PLANNER_INTRO = {
  rules:
    "A fixed sequence of NovaFlow’s built-in review steps. Anything that spends or creates records waits for your approval; each step shows what it did.",
  local:
    "A language model on your own hardware chooses each next step from NovaFlow’s built-in review steps. It sees only counts and states, never text from your media or documents. Fixed rules check every choice, and anything that spends or creates records waits for your approval.",
  bedrock:
    "Amazon Nova chooses each next step from NovaFlow’s built-in review steps. It sees only counts and states, never text from your media or documents. Fixed rules check every choice, and anything that spends or creates records waits for your approval.",
} as const;

function planner(step: WorkflowStep, mode: keyof typeof PLANNER_INTRO): string | null {
  if (step.planned_by === "workflow") return "Fixed first step";
  if (step.planned_by === "model")
    return mode === "bedrock" ? "Chosen by Amazon Nova" : "Chosen by the local model";
  return mode === "rules" ? null : "Chosen by the rules (fallback)";
}

function Provenance({ step, mode }: { step: WorkflowStep; mode: keyof typeof PLANNER_INTRO }) {
  const rejected = step.rejected_proposals ?? [];
  return (
    <>
      {step.planned_by === "model" && summarize(step) ? (
        <span className="type-small text-muted">Reason given: {step.rationale}</span>
      ) : null}
      {step.fallback_reason ? (
        <span className="type-small text-muted">{step.fallback_reason}</span>
      ) : null}
      {rejected.length ? (
        <details className="type-small text-muted">
          <summary className="cursor-pointer">
            {rejected.length} proposal{rejected.length === 1 ? "" : "s"} refused by validation
          </summary>
          <ul className="mt-1 flex flex-col gap-1 pl-4">
            {rejected.map((r, i) => (
              <li key={i}>
                <span className="type-data">{r.tool}</span>: {r.reason}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {mode !== "rules" && step.planner_model ? (
        <span className="type-small text-muted">Model: {modelName(step.planner_model)}</span>
      ) : null}
    </>
  );
}

export function ReviewWorkflow({ videoId, canAct }: { videoId: string; canAct: boolean }) {
  const runs = useRuns(videoId);
  const act = useAct(videoId);
  const run = runs.data?.items[0];
  const mode = run?.planner_mode ?? "rules";
  const planning =
    run?.state === "running" &&
    mode !== "rules" &&
    run.steps.every((s) => s.status === "completed" || s.status === "skipped");
  const conflict = act.error instanceof ApiError && act.error.status === 409;

  return (
    <section aria-labelledby="workflow-heading" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id="workflow-heading" className="type-h3">
          Review workflow
        </h2>
        <p className="type-small text-ink-2">{PLANNER_INTRO[mode]}</p>
      </div>
      {runs.isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : runs.isError ? (
        <ErrorState
          title="The workflow could not be loaded"
          description={describeError(runs.error)}
          onRetry={() => void runs.refetch()}
          retrying={runs.isFetching}
        />
      ) : !run ? (
        canAct ? (
          <Button
            className="self-start"
            loading={act.isPending}
            onClick={() => act.mutate(() => startWorkflow(videoId))}
          >
            Start review
          </Button>
        ) : (
          <p className="type-small text-muted">No review has been run for this video.</p>
        )
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <StatusIndicator tone={RUN_STATE[run.state].tone} label={RUN_STATE[run.state].label} />
            <span className="type-small text-muted">
              Steps {run.usage.steps_run ?? 0} of {run.budget.max_steps} · analysis starts{" "}
              {run.usage.analysis_starts ?? 0} of {run.budget.max_analysis_starts} · proposals{" "}
              {run.usage.proposals_created ?? 0} of {run.budget.max_proposals}
            </span>
          </div>
          <ol aria-label="Workflow steps" className="border-ink border-t">
            {run.steps.map((step) => {
              const state = STEP_STATE[step.status];
              const summary = summarize(step);
              const chosenBy = planner(step, mode);
              return (
                <li key={step.index} className="border-rule flex flex-col gap-2 border-b py-3">
                  <span className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                    <span className="flex items-center gap-2">
                      <span className="type-data text-muted">
                        {String(step.index + 1).padStart(2, "0")}
                      </span>
                      <span className="type-label">{step.label}</span>
                    </span>
                    <StatusIndicator tone={state.tone} label={state.label} />
                  </span>
                  <span className="flex flex-wrap gap-2">
                    <Badge tone={step.effect === "read" ? "neutral" : "warning"}>
                      {EFFECT[step.effect]}
                    </Badge>
                    {step.approved_at ? <Badge tone="info">Approved by you</Badge> : null}
                    {chosenBy ? <Badge tone="neutral">{chosenBy}</Badge> : null}
                  </span>
                  <span className="type-small text-ink-2">{summary ?? step.rationale}</span>
                  <Provenance step={step} mode={mode} />
                  {step.status === "failed" && step.error ? (
                    <span className="type-small text-danger">{step.error}</span>
                  ) : null}
                  {step.status === "awaiting_approval" && canAct ? (
                    <Approval run={run} step={step} act={act} />
                  ) : null}
                </li>
              );
            })}
          </ol>
          {planning ? (
            <p role="status" className="type-small text-muted">
              Choosing the next step…
            </p>
          ) : null}
          {run.error && run.state === "failed" ? (
            <p role="alert" className="type-small text-danger">
              {run.error}
            </p>
          ) : null}
          {canAct ? (
            <div className="flex flex-wrap gap-3">
              {active(run) && !run.cancel_requested ? (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={act.isPending}
                  onClick={() => act.mutate(() => cancelWorkflow(run.run_id))}
                >
                  Cancel review
                </Button>
              ) : null}
              {run.retry_available ? (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={act.isPending}
                  onClick={() => act.mutate(() => retryWorkflow(run.run_id))}
                >
                  Retry from the failed step
                </Button>
              ) : null}
              {!active(run) ? (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={act.isPending}
                  onClick={() => act.mutate(() => startWorkflow(videoId))}
                >
                  Start a new review
                </Button>
              ) : null}
            </div>
          ) : null}
          {run.cancel_requested && active(run) ? (
            <p className="type-small text-muted">Stopping after the current step.</p>
          ) : null}
        </>
      )}
      <InlineError
        message={
          act.isError
            ? conflict
              ? "That action no longer applies: the workflow or the video changed. The latest state is shown."
              : describeError(act.error)
            : null
        }
      />
    </section>
  );
}
