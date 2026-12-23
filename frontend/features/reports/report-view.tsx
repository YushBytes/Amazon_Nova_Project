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

export function ReportBody({ report: r }: { report: Report }) {
  return (
    <article className="flex flex-col gap-10">
      <p className="type-small text-ink-2 border-warning max-w-prose border-l-2 pl-3">
        {r.limitations}
      </p>
      <dl className="border-ink grid grid-cols-2 border-t sm:grid-cols-4">
        {[
          ["Videos", String(r.totals.videos ?? 0)],
          ["Analysed", String(r.totals.analysed ?? 0)],
          ["Findings", String(r.totals.findings ?? 0)],
          ["Verified corrections", String(r.totals.verified_corrections ?? 0)],
          ["Model calls", String(r.totals.provider_calls ?? 0)],
          [
            "Tokens",
            r.totals.tokens_known
              ? `${r.totals.input_tokens ?? 0} in · ${r.totals.output_tokens ?? 0} out`
              : "Not reported for every result",
          ],
          ["Cost", cost(r)],
          ["Test-provider results", String(r.totals.test_provider_results ?? 0)],
        ].map(([t, v]) => (
          <div key={t} className="border-rule border-b py-2.5 pr-3">
            <dt className="type-small text-muted">{t}</dt>
            <dd className="type-small">{v}</dd>
          </div>
        ))}
      </dl>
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
      <section aria-labelledby="videos-heading" className="flex flex-col gap-3">
        <h2 id="videos-heading" className="type-h3">
          Videos
        </h2>
        {/* Focusable so keyboard users can scroll the wide table (WCAG 2.1.1). */}
        <div
          role="region"
          aria-labelledby="videos-heading"
          tabIndex={0}
          className="overflow-x-auto"
        >
          <table className="type-small w-full min-w-[48rem]">
            <thead>
              <tr className="border-ink text-muted border-b text-left">
                {[
                  "Video",
                  "Status",
                  "Analysed by",
                  "Policy",
                  "Frames",
                  "Findings (H/M/L/?)",
                  "Corrections verified",
                  "Tokens",
                ].map((h) => (
                  <th key={h} scope="col" className="py-2 pr-3 font-normal">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {r.videos.map((v) => (
                <tr key={v.video_id} className="border-rule border-b align-top">
                  <th scope="row" className="py-2 pr-3 text-left font-normal">
                    {v.filename}
                  </th>
                  <td className="pr-3">
                    {v.status === "analysed"
                      ? `Analysed (run ${v.published_attempt})`
                      : `Not analysed (${v.status})`}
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
                  <td className="pr-3">{v.policy_name ?? (v.policy_version ? "Baseline" : "—")}</td>
                  <td className="type-data pr-3">{known(v.frames_analyzed)}</td>
                  <td className="type-data pr-3">
                    {v.findings} ({v.findings_by_severity.high}/{v.findings_by_severity.medium}/
                    {v.findings_by_severity.low}/{v.findings_by_severity.unreported})
                  </td>
                  <td className="type-data pr-3">{v.verified_corrections}</td>
                  <td className="type-data">{v.usage ? known(v.usage.input_tokens) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {r.truncated ? (
          <p className="type-small text-warning">Only the newest 200 videos are included.</p>
        ) : null}
      </section>
      <p className="type-small text-muted">
        Report {r.report_id} · content SHA-256{" "}
        <span className="type-data break-all">{r.content_sha256}</span>
      </p>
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
        description={`Snapshot generated ${formatDateTime(r.generated_at)}${r.project.policy ? ` · policy ${r.project.policy.name} v${r.project.policy.version}` : " · baseline policy"}.`}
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
