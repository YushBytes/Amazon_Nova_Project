"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Skeleton, LoadingRegion } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import type { Tone } from "@/components/ui/tone";
import { describeError } from "@/lib/api/client";
import type { Issue, IssueList, Video } from "@/lib/api/videos";
import { cn } from "@/lib/utils/cn";
import { formatTimecode } from "./format";
import type { useIssues } from "./queries";

const SEVERITY: Record<string, { tone: Tone; label: string }> = {
  high: { tone: "danger", label: "High" },
  medium: { tone: "warning", label: "Medium" },
  low: { tone: "neutral", label: "Low" },
};

/** What supports an issue, in words. Never a percentage (ADR 0030). */
export const CERTAINTY_LABELS: Record<Issue["certainty"], string> = {
  text_confirmed: "Confirmed by text read on screen",
  close_up_confirmed: "Confirmed by a close-up reading",
  text_not_found: "Not found in the text read on screen",
  needs_confirmation: "Needs your confirmation",
  allowed_name_read: "Set aside for a check",
  measured: "Measured from the file",
  transcript: "From the speech transcript",
};

export function correctionLabel(issue: Issue): string {
  const c = issue.correction;
  if (!c) return issue.source === "visual" ? "Not corrected" : "Fix it in the edit";
  // Only a verified correction may be described as resolving the issue.
  return c.is_compliance_claim ? "Correction verified for this issue" : c.stage;
}

function severityLine(counts: { high: number; medium: number; low: number }): string {
  const parts = (["high", "medium", "low"] as const)
    .filter((k) => counts[k])
    .map((k) => `${counts[k]} ${k}`);
  return parts.length ? `${parts.join(" · ")} severity` : "Severity not reported";
}

export function AnalysisSummary({
  video,
  query,
  projectId,
}: {
  video: Video;
  query: ReturnType<typeof useIssues>;
  projectId: string;
}) {
  const result = video.result;
  if (!result) return null;
  const data = query.data;
  const issues = data?.issues ?? [];
  const counts = data?.counts ?? { high: 0, medium: 0, low: 0 };
  const missing = issues.filter((i) => i.source === "missing").length;
  const setAside = data?.set_aside?.length ?? 0;
  const n = issues.length;
  return (
    <section
      aria-labelledby="summary-heading"
      className="border-ink bg-raised mb-8 flex flex-col gap-3 border-t-2 px-5 py-4"
    >
      <h2 id="summary-heading" className="type-h3">
        {query.isPending
          ? "Summarising the analysis…"
          : query.isError
            ? "Analysis complete"
            : n === 0
              ? "No issues detected in the sampled frames"
              : `${n} issue${n === 1 ? "" : "s"} to review`}
      </h2>
      {/* Always one line in every state, so loading never shifts the page. */}
      {query.isError ? (
        <p className="type-body text-danger">
          The summary could not be loaded ({describeError(query.error)}). The findings below are
          unaffected.
        </p>
      ) : (
        <p className="type-body text-ink-2">
          {query.isPending
            ? "Counting issues…"
            : n === 0
              ? `Nothing needs attention${setAside ? ` · ${setAside} set aside for a check` : ""}.`
              : `${severityLine(counts)}${
                  missing ? ` · ${missing} required item${missing === 1 ? "" : "s"} not found` : ""
                }${setAside ? ` · ${setAside} set aside for a check` : ""}.`}
        </p>
      )}
      <p className="type-small text-ink-2 max-w-prose">
        Checked {result.frames_analyzed} sampled frames
        {result.policy
          ? ` against ${result.policy.name} v${result.policy.version}`
          : " with the general check (no brand policy)"}
        . Findings are model judgments unless backed by text read on screen, and an analysis with no
        issues is not proof that none exist: the model does not see frames between samples.
      </p>
      <p className="type-small text-ink">
        {/* One sentence in every state: a count-dependent line re-wrapped and shifted the page. */}
        <span className="type-label">Next: </span>
        review the issues below, confirm or dismiss each, approve any correction you need, then{" "}
        <Link href={`/projects/${projectId}/reports`} className="underline underline-offset-4">
          export a report
        </Link>
        .
      </p>
    </section>
  );
}

function IssueCard({
  issue,
  active,
  onSelect,
  onSeek,
}: {
  issue: Issue;
  active: boolean;
  onSelect: (issue: Issue) => void;
  onSeek: (seconds: number) => void;
}) {
  const severity = issue.severity ? SEVERITY[issue.severity] : null;
  return (
    <li className="border-rule border-b">
      <button
        type="button"
        aria-expanded={active}
        onClick={() => onSelect(issue)}
        className={cn(
          "flex w-full flex-col items-start gap-1 px-2 py-3 text-left",
          active ? "bg-sunken" : "hover:bg-sunken",
        )}
      >
        <span className="flex w-full flex-wrap items-center gap-x-3 gap-y-1">
          <span className="type-data text-accent">{issue.time_label}</span>
          <span className="type-label">{issue.title}</span>
          {severity ? <StatusIndicator tone={severity.tone} label={severity.label} /> : null}
        </span>
        <span className="type-small text-ink-2">
          {issue.rule_title ? `Rule: ${issue.rule_title} · ` : ""}
          {CERTAINTY_LABELS[issue.certainty]}
        </span>
      </button>
      {active ? (
        <dl className="flex flex-col gap-3 px-2 pb-4">
          {[
            ["What was detected", issue.observed],
            ...(issue.seen_in ? [["Where and when", issue.seen_in]] : []),
            ["Why it matters", issue.why_it_matters],
            ["How certain", issue.certainty_basis],
            ...(issue.severity
              ? [
                  [
                    "Severity",
                    `${SEVERITY[issue.severity]?.label} — ${
                      issue.severity_source === "rule"
                        ? "set by your policy rule"
                        : "the model’s estimate, not a rule of yours"
                    }`,
                  ],
                ]
              : []),
            ["Recommended action", issue.recommended_action],
            [
              "Review status",
              issue.needs_review ? "Human confirmation required" : "No review needed (measured)",
            ],
            ["Correction", correctionLabel(issue)],
          ].map(([term, value]) => (
            <div key={term} className="flex flex-col gap-0.5">
              <dt className="type-caption text-muted">{term}</dt>
              <dd className="type-small text-ink">{value}</dd>
            </div>
          ))}
          {issue.findings && issue.findings.length > 1 ? (
            <div className="flex flex-col gap-1">
              <dt className="type-caption text-muted">Seen in sampled frames</dt>
              <dd className="flex flex-wrap gap-1">
                {issue.findings.map((f) => (
                  <button
                    key={`${f.frame_number}:${f.detection_index}`}
                    type="button"
                    onClick={() => onSeek(f.timestamp)}
                    className="type-data border-rule hover:bg-sunken border px-1.5 py-0.5"
                    aria-label={`Play from ${formatTimecode(f.timestamp)}`}
                  >
                    {formatTimecode(f.timestamp)}
                  </button>
                ))}
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
    </li>
  );
}

export function IssuesRail({
  query,
  selectedId,
  onSelect,
  onSeek,
}: {
  query: ReturnType<typeof useIssues>;
  selectedId: string | null;
  onSelect: (issue: Issue) => void;
  onSeek: (seconds: number) => void;
}) {
  const data: IssueList | undefined = query.data;
  return (
    <section aria-labelledby="issues-heading" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id="issues-heading" className="type-h3">
          Issues
        </h2>
        <p className="type-small text-ink-2">
          Repeated findings of one object are grouped into one issue with its time range. Open an
          issue for the evidence, the reason and what to do.
        </p>
      </div>
      {query.isPending ? (
        <LoadingRegion label="Loading issues">
          <div className="flex flex-col gap-2">
            {[0, 1, 2].map((r) => (
              <Skeleton key={r} className="h-14 w-full" />
            ))}
          </div>
        </LoadingRegion>
      ) : query.isError ? (
        <ErrorState
          title="Issues could not be loaded"
          description={describeError(query.error)}
          onRetry={() => void query.refetch()}
          retrying={query.isFetching}
        />
      ) : !data?.issues?.length ? (
        <EmptyState
          title="No issues detected"
          description="Nothing in the sampled frames or the rule checks needs attention. This is not a guarantee: the model does not see frames between samples, and it can miss things."
        />
      ) : (
        <ol className="border-ink border-t" aria-label="Issues, most severe first">
          {data.issues.map((issue) => (
            <IssueCard
              key={issue.issue_id}
              issue={issue}
              active={selectedId === issue.issue_id}
              onSelect={onSelect}
              onSeek={onSeek}
            />
          ))}
        </ol>
      )}
      {data?.set_aside?.length ? (
        <details className="border-rule border-t pt-3">
          <summary className="type-label cursor-pointer">
            Set aside for a check ({data.set_aside.length})
          </summary>
          <p className="type-small text-ink-2 mt-2">
            Only a name you allow was read here, or the model’s own note says nothing is there.
            These are kept, not removed: confirm before ignoring them.
          </p>
          <ol className="mt-2" aria-label="Set-aside issues">
            {data.set_aside.map((issue) => (
              <IssueCard
                key={issue.issue_id}
                issue={issue}
                active={selectedId === issue.issue_id}
                onSelect={onSelect}
                onSeek={onSeek}
              />
            ))}
          </ol>
        </details>
      ) : null}
      {data?.is_test_provider ? (
        <Badge tone="warning">Test provider: these issues are scripted, not model output</Badge>
      ) : null}
    </section>
  );
}
