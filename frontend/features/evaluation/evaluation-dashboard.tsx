"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { describeError } from "@/lib/api/client";
import { getEvaluation, listEvaluations, type EvaluationRun } from "@/lib/api/evaluations";
import { formatDateTime } from "@/features/projects/format";
import { useAccount, userKey } from "@/features/session/session";
import { cn } from "@/lib/utils/cn";

/** A proportion as a percentage, or the honest word when it is undefined. */
export function pct(value: number | null | undefined): string {
  return value === null || value === undefined ? "Undefined" : `${(value * 100).toFixed(1)}%`;
}

/** Who produced the findings, without internal provider or model identifiers. */
export function analysedBy(run: { provider: string; is_test_provider: boolean }): string {
  if (run.is_test_provider) return "Test provider (scripted, not a model)";
  if (run.provider === "ollama") return "Local model";
  if (run.provider === "bedrock") return "Amazon Nova";
  return "Analysis model";
}

function seconds(value: number | null | undefined): string {
  return value === null || value === undefined ? "Not measured" : `${value.toFixed(2)} s`;
}

export function interval(ci: number[] | null | undefined): string {
  return ci && ci.length === 2 ? `95% CI ${pct(ci[0])}–${pct(ci[1])}` : "No interval (n = 0)";
}

function Tile({
  label,
  value,
  n,
  ci,
  help,
}: {
  label: string;
  value: number | null | undefined;
  n: number;
  ci: number[] | null | undefined;
  help: string;
}) {
  return (
    <div className="border-ink flex flex-col gap-1 border-t pt-3">
      <span className="type-caption text-muted">{label}</span>
      <span className="type-h2">{pct(value)}</span>
      <span className="type-data text-ink-2">n = {n}</span>
      <span className="type-small text-muted">{interval(ci)}</span>
      <span className="type-small text-muted">{help}</span>
    </div>
  );
}

function RunDetail({ runId }: { runId: string }) {
  const { id } = useAccount();
  const run = useQuery({
    queryKey: userKey(id, "evaluations", runId),
    queryFn: ({ signal }) => getEvaluation(runId, signal),
    staleTime: Infinity,
  });
  const [open, setOpen] = useState<string | null>(null);
  if (run.isPending) return <Skeleton className="h-64 w-full" />;
  if (run.isError)
    return (
      <ErrorState
        title="The run could not be loaded"
        description={describeError(run.error)}
        onRetry={() => void run.refetch()}
        retrying={run.isFetching}
      />
    );
  const r: EvaluationRun = run.data;
  const m = r.metrics;
  return (
    <section aria-labelledby="run-heading" className="flex flex-col gap-8">
      <div className="flex flex-col gap-2">
        <h2 id="run-heading" className="type-h3">
          Run of {formatDateTime(r.started_at)}
        </h2>
        <p className="type-body text-ink-2 max-w-prose">
          {analysedBy(r)} analysed {r.frames} frames from {r.clips} labelled synthetic clips. Each
          finding was compared with the known objects in that frame.
        </p>
        {r.is_test_provider ? (
          <p className="type-small border-warning text-ink-2 flex flex-wrap items-center gap-2 border-l-2 pl-3">
            <Badge tone="warning">Test provider — not Amazon Nova</Badge>
            Its findings are scripted, so these numbers measure the evaluation harness and the
            scripted adapter, not any model’s accuracy.
          </p>
        ) : null}
      </div>

      <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
        <Tile
          label="Precision"
          value={m.precision}
          n={m.precision_n}
          ci={m.precision_ci95}
          help="Of the findings reported, how many matched a labelled object."
        />
        <Tile
          label="Recall"
          value={m.recall}
          n={m.recall_n}
          ci={m.recall_ci95}
          help="Of the labelled objects in sampled frames, how many were found."
        />
        <div className="border-ink flex flex-col gap-1 border-t pt-3">
          <span className="type-caption text-muted">F1</span>
          <span className="type-h2">{pct(m.f1)}</span>
          <span className="type-small text-muted">Harmonic mean of precision and recall.</span>
        </div>
        <Tile
          label="Event recall"
          value={m.event_recall}
          n={m.events}
          ci={m.event_recall_ci95}
          help="Objects found in at least one frame."
        />
      </div>

      <dl className="border-ink grid grid-cols-2 border-t sm:grid-cols-4">
        {[
          ["True positives", m.tp],
          ["False positives", m.fp],
          ["False negatives", m.fn],
          ["Events between samples", m.events_unsampled],
          ["Without a location", m.unlocalized],
          ["Frames analysed", r.frames],
          ["Clips", r.clips],
        ].map(([term, value]) => (
          <div key={String(term)} className="border-rule border-b py-2.5 pr-3">
            <dt className="type-small text-muted">{term}</dt>
            <dd className="type-data">{value}</dd>
          </div>
        ))}
      </dl>

      <section aria-labelledby="perf-heading" className="flex flex-col gap-3">
        <h3 id="perf-heading" className="type-h4">
          Performance
        </h3>
        <dl className="border-ink grid grid-cols-1 border-t sm:grid-cols-3">
          {[
            ["Average time per frame", seconds(r.latency.mean_seconds)],
            ["Slowest 5% of frames", seconds(r.latency.p95_seconds)],
            ["Frames that failed", `${r.failed_frames} of ${r.frames}`],
          ].map(([term, value]) => (
            <div key={term} className="border-rule border-b py-2.5 pr-3">
              <dt className="type-small text-muted">{term}</dt>
              <dd className="type-data">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="limits-heading" className="flex flex-col gap-2">
        <h3 id="limits-heading" className="type-h4">
          Limitations
        </h3>
        <p className="type-small text-ink-2 max-w-prose">{r.limitations}</p>
        <p className="type-small text-ink-2 max-w-prose">
          These figures describe this synthetic set only. They do not predict accuracy on your own
          videos, so every finding still needs a person to review it.
        </p>
      </section>

      <section aria-labelledby="cat-heading" className="flex flex-col gap-3">
        <h3 id="cat-heading" className="type-h4">
          By category
        </h3>
        <table className="type-small w-full">
          <thead>
            <tr className="border-ink text-muted border-b text-left">
              <th className="py-2 font-normal">Category</th>
              <th className="font-normal">Precision</th>
              <th className="font-normal">Recall</th>
              <th className="font-normal">
                <abbr title="True positives / false positives / false negatives">TP / FP / FN</abbr>
              </th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(m.per_category).map(([cat, s]) => (
              <tr key={cat} className="border-rule border-b">
                <td className="py-2">{cat.replace(/_/g, " ")}</td>
                <td className="type-data">{pct(s.precision)}</td>
                <td className="type-data">{pct(s.recall)}</td>
                <td className="type-data">
                  {s.tp} / {s.fp} / {s.fn}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section aria-labelledby="clip-heading" className="flex flex-col gap-3">
        <h3 id="clip-heading" className="type-h4">
          By clip
        </h3>
        <ol className="border-ink border-t">
          {r.per_clip.map((c) => (
            <li key={c.clip} className="border-rule border-b">
              <button
                type="button"
                aria-expanded={open === c.clip}
                onClick={() => setOpen(open === c.clip ? null : c.clip)}
                className="hover:bg-sunken flex w-full flex-wrap items-baseline justify-between gap-2 py-2.5 text-left"
              >
                <span className="type-label">Clip {c.clip}</span>
                <span className="type-data text-ink-2">
                  {c.frames} frames · TP {c.tp} · FP {c.fp} · FN {c.fn}
                  {c.events_unsampled.length
                    ? ` · ${c.events_unsampled.length} between samples`
                    : ""}
                </span>
              </button>
              {open === c.clip ? (
                <div className="grid gap-4 pb-3 sm:grid-cols-2">
                  {(
                    [
                      ["False positives", c.false_positives],
                      ["False negatives", c.false_negatives],
                    ] as const
                  ).map(([title, items]) => (
                    <div key={title}>
                      <p className="type-caption text-muted">{title}</p>
                      {items.length ? (
                        <ul className="type-small text-ink-2">
                          {items.map((x, i) => (
                            <li key={i}>
                              {x.timestamp.toFixed(2)} s · {x.category?.replace(/_/g, " ") ?? "—"}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="type-small text-muted">None.</p>
                      )}
                    </div>
                  ))}
                </div>
              ) : null}
            </li>
          ))}
        </ol>
      </section>

      <details className="border-ink border-t pt-3">
        <summary className="type-label cursor-pointer">Technical details</summary>
        <p className="type-small text-muted mt-2 max-w-prose">
          Everything needed to reproduce this run. None of it is personal data.
        </p>
        <dl className="mt-3">
          {[
            ["Run ID", r.run_id],
            ["Dataset", `${r.dataset_version} (${r.split} split)`],
            ["Dataset SHA-256", r.dataset_sha256],
            [
              "Matching",
              `${r.matcher_version}: same category, same frame time, IoU ≥ ${r.iou_threshold}`,
            ],
            ["Provider", `${r.provider}${r.model_id ? ` · ${r.model_id}` : ""}`],
            ["Prompt", r.prompt_version ?? "Not recorded"],
            ["Sampling", r.sampling_profile],
            ["Provider calls", String(r.usage.provider_calls)],
            [
              "Tokens",
              r.usage.input_tokens !== null && r.usage.input_tokens !== undefined
                ? `${r.usage.input_tokens} in · ${r.usage.output_tokens ?? 0} out`
                : "Not reported by the provider",
            ],
            ["Ran", `${formatDateTime(r.started_at)} – ${formatDateTime(r.finished_at)}`],
          ].map(([term, value]) => (
            <div key={term} className="border-rule grid grid-cols-[9rem_1fr] gap-3 border-b py-2.5">
              <dt className="type-small text-muted">{term}</dt>
              <dd className="type-data break-all">{value}</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  );
}

export function EvaluationDashboard() {
  const { id } = useAccount();
  const runs = useQuery({
    queryKey: userKey(id, "evaluations"),
    queryFn: ({ signal }) => listEvaluations(signal),
  });
  const [selected, setSelected] = useState<string | null>(null);
  // Real-model runs first: a scripted run must never be the default reading.
  const items = runs.data?.items ?? [];
  const model = items.filter((r) => !r.is_test_provider);
  const scripted = items.filter((r) => r.is_test_provider);
  const current = selected ?? model[0]?.run_id ?? scripted[0]?.run_id ?? null;
  const list = (group: typeof items, label: string, id: string, intro: string) =>
    group.length ? (
      <section aria-labelledby={id} className="flex flex-col gap-2">
        <h2 id={id} className="type-h4">
          {label}
        </h2>
        <p className="type-small text-ink-2 max-w-prose">{intro}</p>
        <ul className="border-ink border-t">
          {group.map((run) => (
            <li key={run.run_id} className="border-rule border-b">
              <button
                type="button"
                aria-pressed={current === run.run_id}
                onClick={() => setSelected(run.run_id)}
                className={cn(
                  "flex w-full flex-wrap items-center justify-between gap-2 px-2 py-3 text-left",
                  current === run.run_id ? "bg-sunken" : "hover:bg-sunken",
                )}
              >
                <span className="flex flex-wrap items-center gap-2">
                  <span className="type-label">{formatDateTime(run.started_at)}</span>
                  <span className="type-small text-muted">
                    {analysedBy(run)} · {run.frames} frames
                  </span>
                  {run.is_test_provider ? <Badge tone="warning">Not a model</Badge> : null}
                </span>
                <span className="type-data text-ink-2">
                  P {pct(run.precision)} · R {pct(run.recall)} · F1 {pct(run.f1)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    ) : null;
  return (
    <>
      <WorkspaceHeader
        crumbs={[{ label: "System" }, { label: "Evaluation" }]}
        title="Evaluation"
        description="How accurately NovaFlow's video analysis finds known objects in a labelled synthetic test set. Runs are recorded by the NovaFlow team; this page only displays them."
      />
      {runs.isPending ? (
        <LoadingRegion label="Loading evaluation runs">
          <Skeleton className="h-24 w-full" />
        </LoadingRegion>
      ) : runs.isError ? (
        <ErrorState
          title="Evaluation results could not be loaded"
          description={describeError(runs.error)}
          onRetry={() => void runs.refetch()}
          retrying={runs.isFetching}
        />
      ) : runs.data.items.length === 0 ? (
        <EmptyState
          title="No evaluation runs yet"
          description="No accuracy measurements have been recorded for this installation."
        />
      ) : (
        <div className="flex flex-col gap-10">
          {model.length === 0 ? (
            <p className="type-small border-warning text-ink-2 border-l-2 pl-3">
              No real-model evaluation is recorded on this installation. The runs below use the
              scripted test provider and say nothing about any model&apos;s accuracy.
            </p>
          ) : null}
          {list(
            model,
            "Model evaluations",
            "model-runs-heading",
            "Real inference by an analysis model on a labelled synthetic set. Small samples: read the intervals, not just the headline figures.",
          )}
          {list(
            scripted,
            "Software test runs",
            "scripted-runs-heading",
            "The scripted test provider returns pre-written findings. These runs check the evaluation software itself and are never model accuracy.",
          )}
          {current ? <RunDetail key={current} runId={current} /> : null}
        </div>
      )}
    </>
  );
}
