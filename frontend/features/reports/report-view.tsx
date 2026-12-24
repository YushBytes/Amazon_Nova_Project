"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Printer } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { ApiError, describeError } from "@/lib/api/client";
import { downloadReportCsv, getReport, type Report } from "@/lib/api/reports";
import { formatDateTime } from "@/features/projects/format";
import { InlineError } from "@/features/projects/project-dialogs";
import { useAccount, userKey } from "@/features/session/session";
import { modelName } from "@/lib/provider";
import { cn } from "@/lib/utils/cn";
import { BarTable, known } from "./project-reports";

export function cost(r: Report): string {
  const c = r.totals.estimated_cost_usd;
  if (c === null || c === undefined)
    return "Unknown (prices not set, or a result did not report tokens)";
  const analysed = r.videos.filter((v) => v.status === "analysed");
  // Local analyses are free; never present them as a priced estimate.
  if (analysed.length && analysed.every((v) => v.cost.basis === "local"))
    return "No per-call charge (local model on your hardware)";
  return analysed.some((v) => v.cost.basis === "local")
    ? `≈ $${c.toFixed(4)} for Amazon Nova analyses (estimate from operator-set prices); local analyses have no per-call charge`
    : `≈ $${c.toFixed(4)} (estimate from operator-set prices)`;
}

type ReportVideo = Report["videos"][number];
type ReportIssue = NonNullable<ReportVideo["issues"]>[number];

const RULE_STATUS: Record<string, string> = {
  findings: "Issues found",
  no_findings: "None found in samples",
  observed: "Seen",
  not_observed: "Not seen",
  passed: "Passed",
  failed: "Failed",
  not_checked: "Not checked",
  incomplete: "Not fully checked",
};

const CERTAINTY: Record<string, string> = {
  text_confirmed: "Confirmed by text read on screen",
  close_up_confirmed: "Confirmed by a close-up reading",
  text_not_found: "Not found in the text read on screen",
  needs_confirmation: "Needs human confirmation",
  allowed_name_read: "Set aside for a check",
  measured: "Measured from the file",
  transcript: "From the speech transcript",
};

function plural(n: number, word: string) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

/** The evidence frame with its region, sized by percentages so it prints too. */
function EvidenceFrame({ issue }: { issue: ReportIssue }) {
  if (!issue.frame_url || !issue.evidence) return null;
  const [y0, x0, y1, x1] = issue.evidence.bounding_box ?? [];
  const boxed = [y0, x0, y1, x1].every((v) => typeof v === "number");
  return (
    <figure className="relative w-full max-w-xs shrink-0">
      {/* eslint-disable-next-line @next/next/no-img-element -- an authorised, token-bound frame */}
      <img
        src={issue.frame_url}
        alt={`Analysed frame at ${issue.time_label}`}
        className="border-rule block w-full border"
      />
      {boxed ? (
        <span
          aria-hidden="true"
          className="border-accent absolute border-2"
          style={{
            top: `${(y0 ?? 0) / 10}%`,
            left: `${(x0 ?? 0) / 10}%`,
            height: `${((y1 ?? 0) - (y0 ?? 0)) / 10}%`,
            width: `${((x1 ?? 0) - (x0 ?? 0)) / 10}%`,
          }}
        />
      ) : null}
    </figure>
  );
}

function IssueEntry({ issue }: { issue: ReportIssue }) {
  return (
    <li className="border-rule flex flex-col gap-3 border-b py-4 break-inside-avoid sm:flex-row">
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <p className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="type-data text-accent">{issue.time_label}</span>
          <span className="type-label">{issue.title}</span>
          {issue.severity ? (
            <span className="type-small text-ink-2">
              Severity {issue.severity.charAt(0).toUpperCase() + issue.severity.slice(1)}
            </span>
          ) : null}
        </p>
        <dl className="type-small grid gap-x-4 gap-y-1 sm:grid-cols-[9rem_1fr]">
          {[
            ["What was detected", issue.observed],
            ["Why it matters", issue.why_it_matters],
            [
              "How certain",
              `${CERTAINTY[issue.certainty] ?? issue.certainty}. ${issue.certainty_basis}`,
            ],
            ["Recommended action", issue.recommended_action],
            [
              "Status",
              issue.correction
                ? issue.correction.is_compliance_claim
                  ? "Correction verified for this issue"
                  : `Correction: ${issue.correction.stage}`
                : issue.needs_review
                  ? "Open; human confirmation required"
                  : "Open",
            ],
          ].map(([t, v]) => (
            <div key={t} className="contents">
              <dt className="text-muted">{t}</dt>
              <dd className="text-ink">{v}</dd>
            </div>
          ))}
        </dl>
      </div>
      <EvidenceFrame issue={issue} />
    </li>
  );
}

function VideoSection({ video, source }: { video: ReportVideo; source?: ReportVideo }) {
  const issues = video.issues ?? [];
  const analysed = video.status === "analysed";
  const heading = `video-${video.video_id}`;
  return (
    <section
      aria-labelledby={heading}
      className={cn(
        "flex flex-col gap-3 break-inside-avoid-page",
        source && "border-rule ml-4 border-l pl-4",
      )}
    >
      <h3 id={heading} className={source ? "type-label" : "type-h4"}>
        {source ? `Corrected version of ${source.filename}` : video.filename}
      </h3>
      {source ? (
        <p className="type-small text-ink-2">
          A new video built from an approved correction and analysed in its own right. Its issues
          are listed here and are not counted again in the summary.
        </p>
      ) : null}
      <p className="type-small text-ink-2">
        {analysed
          ? [
              `${known(video.frames_analyzed)} sampled frames`,
              video.duration_seconds ? `${video.duration_seconds.toFixed(0)} s long` : null,
              video.policy_name
                ? `checked against ${video.policy_name}`
                : "general check, no brand policy",
              video.is_test_provider
                ? "test provider (scripted, not model output)"
                : video.model_id
                  ? `analysed by ${modelName(video.model_id)}`
                  : null,
            ]
              .filter(Boolean)
              .join(" · ")
          : `Not analysed (${video.status}).`}
      </p>
      {analysed && video.rule_checks.length && video.rule_checks[0]?.title !== undefined ? (
        <table className="type-small w-full">
          <caption className="type-caption text-muted mb-1 text-left">Rule outcomes</caption>
          <tbody>
            {video.rule_checks.map((c) => (
              <tr key={c.rule_id} className="border-rule border-b align-top">
                <th scope="row" className="py-1.5 pr-3 text-left font-normal">
                  {c.title ?? "Rule"}
                </th>
                <td className="pr-3 whitespace-nowrap">
                  {c.status === "findings" &&
                  video.set_aside &&
                  !video.issues_truncated &&
                  !issues.some((i) => i.rule_title === c.title)
                    ? "Set aside for a check"
                    : (RULE_STATUS[c.status] ?? c.status)}
                </td>
                <td className="text-ink-2">{c.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {analysed ? (
        issues.length ? (
          <ol aria-label={`Issues in ${video.filename}`} className="border-ink border-t">
            {issues.map((i) => (
              <IssueEntry key={i.issue_id} issue={i} />
            ))}
          </ol>
        ) : (
          <p className="type-small text-ink-2">
            No issues detected in the sampled frames. This is not proof that none exist.
          </p>
        )
      ) : null}
      {video.issues_truncated ? (
        <p className="type-small text-warning">Only the first 50 issues are listed.</p>
      ) : null}
      {video.set_aside ? (
        <p className="type-small text-ink-2">
          {plural(video.set_aside, "finding")} set aside: an allowed name was read, or the model
          noted nothing there. See the video in NovaFlow.
        </p>
      ) : null}
    </section>
  );
}

export function ReportBody({ report: r }: { report: Report }) {
  const t = r.totals;
  const issues = t.issues ?? 0;
  const resolved = t.issues_resolved ?? 0;
  const v2 = r.schema_version !== "report-v1";
  return (
    <article className="flex flex-col gap-10">
      <section aria-labelledby="exec-heading" className="flex flex-col gap-3">
        <h2 id="exec-heading" className="type-h3">
          Summary
        </h2>
        <p className="type-body text-ink max-w-prose">
          {`${t.analysed ?? 0} of ${plural(t.videos ?? 0, "video")} analysed. `}
          {v2
            ? issues
              ? `${plural(issues, "issue")} found; ${t.issues_needing_review ?? 0} need human confirmation; ${resolved} resolved by a verified correction; ${issues - resolved} still open.${t.corrected_versions ? ` ${plural(t.corrected_versions, "corrected version")} listed under ${t.corrected_versions === 1 ? "its advert" : "their adverts"}.` : ""}`
              : "No issues were detected in the sampled frames."
            : `${plural(t.findings ?? 0, "finding")} recorded. This report predates issue summaries.`}
        </p>
        <p className="type-small text-ink-2 border-warning max-w-prose border-l-2 pl-3">
          {r.limitations}
        </p>
      </section>

      {v2 ? (
        <section aria-labelledby="videos-heading" className="flex flex-col gap-8">
          <h2 id="videos-heading" className="type-h3">
            Videos and issues
          </h2>
          {r.videos
            .filter(
              (v) => !v.corrected_from || !r.videos.some((s) => s.video_id === v.corrected_from),
            )
            .map((v) => (
              <div key={v.video_id} className="flex flex-col gap-6">
                <VideoSection video={v} />
                {r.videos
                  .filter((o) => o.corrected_from === v.video_id)
                  .map((o) => (
                    <VideoSection key={o.video_id} video={o} source={v} />
                  ))}
              </div>
            ))}
          {r.truncated ? (
            <p className="type-small text-warning">Only the newest 200 videos are included.</p>
          ) : null}
        </section>
      ) : null}

      <div className="grid gap-8 lg:grid-cols-2">
        <BarTable
          caption="Findings by category"
          label="Category"
          rows={Object.entries(r.findings_by_category).map(([k, v]) => ({
            key: k,
            label: k.replace(/_/g, " "),
            value: v,
          }))}
        />
        <BarTable
          caption="Findings by severity"
          label="Severity"
          rows={(["high", "medium", "low", "unreported"] as const).map((k) => ({
            key: k,
            label: k === "unreported" ? "Not reported" : k[0]!.toUpperCase() + k.slice(1),
            value: r.findings_by_severity[k],
          }))}
        />
      </div>

      <details className="border-rule border-t pt-3" open={!v2}>
        <summary className="type-label cursor-pointer">Technical details and integrity</summary>
        <dl className="border-ink mt-3 grid grid-cols-2 border-t sm:grid-cols-4">
          {[
            ["Videos", String(t.videos ?? 0)],
            ["Analysed", String(t.analysed ?? 0)],
            ["Findings (per frame)", String(t.findings ?? 0)],
            ["Verified corrections", String(t.verified_corrections ?? 0)],
            ["Model calls", String(t.provider_calls ?? 0)],
            [
              "Tokens",
              t.tokens_known
                ? `${t.input_tokens ?? 0} in · ${t.output_tokens ?? 0} out`
                : "Not reported for every result",
            ],
            ["Cost", cost(r)],
            ["Test-provider results", String(t.test_provider_results ?? 0)],
          ].map(([term, value]) => (
            <div key={term} className="border-rule border-b py-2.5 pr-3">
              <dt className="type-small text-muted">{term}</dt>
              <dd className="type-small">{value}</dd>
            </div>
          ))}
        </dl>
        {/* Focusable so keyboard users can scroll the wide table (WCAG 2.1.1). */}
        <div
          role="region"
          aria-label="Videos, per-video figures"
          tabIndex={0}
          className="mt-4 overflow-x-auto"
        >
          <table className="type-small w-full min-w-[40rem]">
            <thead>
              <tr className="border-ink text-muted border-b text-left">
                {["Video", "Status", "Analysed by", "Frames", "Findings (H/M/L/?)", "Tokens"].map(
                  (h) => (
                    <th key={h} scope="col" className="py-2 pr-3 font-normal">
                      {h}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {r.videos.map((v) => (
                <tr key={v.video_id} className="border-rule border-b align-top">
                  <th scope="row" className="py-2 pr-3 text-left font-normal">
                    {v.filename}
                  </th>
                  <td className="pr-3">
                    {v.status === "analysed" ? "Analysed" : `Not analysed (${v.status})`}
                  </td>
                  <td className="pr-3">
                    {v.is_test_provider ? (
                      <Badge tone="warning">Test provider</Badge>
                    ) : v.model_id ? (
                      modelName(v.model_id)
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="type-data pr-3">{known(v.frames_analyzed)}</td>
                  <td className="type-data pr-3">
                    {v.findings} ({v.findings_by_severity.high}/{v.findings_by_severity.medium}/
                    {v.findings_by_severity.low}/{v.findings_by_severity.unreported})
                  </td>
                  <td className="type-data">{v.usage ? known(v.usage.input_tokens) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="type-small text-muted mt-3">
          Report {r.report_id} · content SHA-256{" "}
          <span className="type-data break-all">{r.content_sha256}</span>
        </p>
      </details>
    </article>
  );
}

export function ReportView({ projectId, reportId }: { projectId: string; reportId: string }) {
  const { id } = useAccount();
  const query = useQuery({
    queryKey: userKey(id, "report", reportId),
    queryFn: ({ signal }) => getReport(reportId, signal),
    staleTime: Infinity,
  });
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const crumbs = [
    { label: "Projects", href: "/projects" },
    { label: query.data?.project.name ?? "Project", href: `/projects/${projectId}` },
    { label: "Reports", href: `/projects/${projectId}/reports` },
  ];
  if (query.isError) {
    const missing = query.error instanceof ApiError && query.error.status === 404;
    return (
      <>
        <WorkspaceHeader
          crumbs={[...crumbs, { label: "Not available" }]}
          title="Report not found"
        />
        {missing ? (
          <EmptyState
            title="There is no report at this address that you can open."
            description="It may belong to another account."
          />
        ) : (
          <ErrorState
            title="The report could not be loaded"
            description={describeError(query.error)}
            onRetry={() => void query.refetch()}
            retrying={query.isFetching}
          />
        )}
      </>
    );
  }
  if (!query.data)
    return (
      <LoadingRegion label="Loading report">
        <Skeleton className="h-64 w-full" />
      </LoadingRegion>
    );
  const r = query.data;
  return (
    <>
      <title>{`Report · ${r.project.name} · NovaFlow`}</title>
      <WorkspaceHeader
        crumbs={[...crumbs, { label: formatDateTime(r.generated_at) }]}
        title={`${r.project.name}: compliance report`}
        description={`Snapshot generated ${formatDateTime(r.generated_at)}${r.project.policy ? ` · policy ${r.project.policy.name} v${r.project.policy.version}` : " · general check, no brand policy"}.`}
        actions={
          <div className="flex flex-wrap gap-2 print:hidden">
            <Button
              variant="secondary"
              onClick={async () => {
                setDownloadError(null);
                try {
                  const blob = await downloadReportCsv(r.report_id);
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = `${r.report_id}.csv`;
                  a.click();
                  URL.revokeObjectURL(url);
                } catch (e) {
                  setDownloadError(describeError(e));
                }
              }}
            >
              <Download aria-hidden="true" className="size-4" strokeWidth={1.5} />
              Download CSV
            </Button>
            <Button variant="secondary" onClick={() => window.print()}>
              <Printer aria-hidden="true" className="size-4" strokeWidth={1.5} />
              Print or save as PDF
            </Button>
          </div>
        }
      />
      <InlineError message={downloadError} />
      <ReportBody report={r} />
    </>
  );
}
