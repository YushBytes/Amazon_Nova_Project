"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { describeError } from "@/lib/api/client";
import { createReport, getAnalytics, listReports, type Analytics } from "@/lib/api/reports";
import type { Project } from "@/lib/api/projects";
import { formatDateTime } from "@/features/projects/format";
import { InlineError } from "@/features/projects/project-dialogs";
import { ProjectNav, WithProject } from "@/features/projects/project-detail";
import { useAccount, userKey } from "@/features/session/session";

const iso = (d: Date) => d.toISOString().slice(0, 10);

/** A count, or the plain word when the data does not say. */
export function known(value: number | null | undefined, unit = ""): string {
  return value === null || value === undefined
    ? "Not reported"
    : `${value.toLocaleString()}${unit}`;
}

/** Bars drawn from a table, so the numbers are always readable as text. */
export function BarTable({
  caption,
  rows,
  label,
}: {
  caption: string;
  rows: Array<{ key: string; label: string; value: number }>;
  label: string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <table className="type-small w-full">
      <caption className="type-caption text-muted mb-2 text-left">{caption}</caption>
      <thead className="sr-only">
        <tr>
          <th>{label}</th>
          <th>Count</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} className="border-rule border-b">
            <th scope="row" className="w-40 py-1.5 pr-3 text-left font-normal">
              {r.label}
            </th>
            <td className="py-1.5">
              <span className="flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className="bg-ink h-2"
                  style={{ width: `${(r.value / max) * 100}%`, minWidth: r.value ? 2 : 0 }}
                />
                <span className="type-data">{r.value}</span>
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function AnalyticsPanel({ project }: { project: Project }) {
  const { id } = useAccount();
  const today = new Date();
  const [range, setRange] = useState({
    start: iso(new Date(today.getTime() - 29 * 86400000)),
    end: iso(today),
  });
  const [draft, setDraft] = useState(range);
  const data = useQuery({
    queryKey: userKey(id, "analytics", project.project_id, range.start, range.end),
    queryFn: ({ signal }) => getAnalytics(project.project_id, range.start, range.end, signal),
  });
  return (
    <section aria-labelledby="analytics-heading" className="flex flex-col gap-5">
      <h2 id="analytics-heading" className="type-h3">
        Analytics
      </h2>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setRange(draft);
        }}
      >
        <Input
          label="From (UTC)"
          type="date"
          value={draft.start}
          onChange={(e) => setDraft({ ...draft, start: e.target.value })}
        />
        <Input
          label="To (UTC)"
          type="date"
          value={draft.end}
          onChange={(e) => setDraft({ ...draft, end: e.target.value })}
        />
        <Button type="submit" variant="secondary">
          Show
        </Button>
      </form>
      {data.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : data.isError ? (
        <ErrorState
          title="Analytics could not be loaded"
          description={describeError(data.error)}
          onRetry={() => void data.refetch()}
          retrying={data.isFetching}
        />
      ) : (
        <AnalyticsBody a={data.data} />
      )}
    </section>
  );
}

export function AnalyticsBody({ a }: { a: Analytics }) {
  if (a.videos_analysed === 0) {
    return (
      <EmptyState
        title="No analyses published in this range"
        description={`Nothing was published between ${a.start} and ${a.end} (UTC). That is zero analyses, not zero findings.`}
      />
    );
  }
  const cats = Object.entries(a.findings_by_category).sort((x, y) => y[1] - x[1]);
  return (
    <div className="grid gap-8 lg:grid-cols-2">
      <BarTable
        caption={`Analyses published per day (UTC), ${a.start} to ${a.end}`}
        label="Day"
        rows={a.per_day.map((d) => ({ key: d.date, label: d.date, value: d.analysed }))}
      />
      <div className="flex flex-col gap-6">
        <BarTable
          caption="Findings by category"
          label="Category"
          rows={cats.map(([k, v]) => ({ key: k, label: k.replace(/_/g, " "), value: v }))}
        />
        <BarTable
          caption="Findings by severity (as reported by the model)"
          label="Severity"
          rows={(["high", "medium", "low", "unreported"] as const).map((k) => ({
            key: k,
            label: k === "unreported" ? "Not reported" : k[0]!.toUpperCase() + k.slice(1),
            value: a.findings_by_severity[k],
          }))}
        />
        <dl className="border-ink border-t">
          {[
            ["Analyses", String(a.videos_analysed)],
            ["Model calls", String(a.usage.provider_calls)],
            ["Input tokens", known(a.usage.input_tokens)],
            ["Output tokens", known(a.usage.output_tokens)],
            ["Without token counts", `${a.usage.videos_without_token_counts} analysis(es)`],
          ].map(([t, v]) => (
            <div key={t} className="border-rule grid grid-cols-[10rem_1fr] gap-3 border-b py-2">
              <dt className="type-small text-muted">{t}</dt>
              <dd className="type-data">{v}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

function ReportsPanel({ project }: { project: Project }) {
  const { id } = useAccount();
  const client = useQueryClient();
  const router = useRouter();
  const list = useQuery({
    queryKey: userKey(id, "reports", project.project_id),
    queryFn: ({ signal }) => listReports(project.project_id, signal),
  });
  const create = useMutation({
    mutationFn: () => createReport(project.project_id),
    onSuccess: (r) => {
      void client.invalidateQueries({ queryKey: userKey(id, "reports", project.project_id) });
      router.push(`/projects/${project.project_id}/reports/${r.report_id}`);
    },
  });
  return (
    <section aria-labelledby="reports-heading" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 id="reports-heading" className="type-h3">
            Reports
          </h2>
          <p className="type-small text-ink-2 max-w-prose">
            A report is a fixed snapshot of the stored results at the moment it is generated, with a
            content hash. It is not a legal certification.
          </p>
        </div>
        <Button loading={create.isPending} onClick={() => create.mutate()}>
          Generate report
        </Button>
      </div>
      <InlineError message={create.isError ? describeError(create.error) : null} />
      {list.isPending ? (
        <LoadingRegion label="Loading reports">
          <Skeleton className="h-16 w-full" />
        </LoadingRegion>
      ) : list.isError ? (
        <ErrorState
          title="Reports could not be loaded"
          description={describeError(list.error)}
          onRetry={() => void list.refetch()}
          retrying={list.isFetching}
        />
      ) : list.data.items.length === 0 ? (
        <EmptyState
          title="No reports yet"
          description="Generate one to capture the current results."
        />
      ) : (
        <ul aria-label="Reports" className="border-ink border-t">
          {list.data.items.map((r) => (
            <li
              key={r.report_id}
              className="border-rule flex flex-wrap items-baseline justify-between gap-2 border-b py-3"
            >
              <Link
                href={`/projects/${project.project_id}/reports/${r.report_id}`}
                className="type-label underline-offset-4 hover:underline"
              >
                {formatDateTime(r.generated_at)}
              </Link>
              <span className="type-data text-ink-2">
                {r.analysed} of {r.videos} analysed · {r.findings} findings ·{" "}
                {r.content_sha256.slice(0, 10)}…
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function ProjectReports({ projectId }: { projectId: string }) {
  return (
    <WithProject projectId={projectId}>
      {(project) =>
        project.access !== "owner" ? (
          <>
            <WorkspaceHeader
              crumbs={[{ label: "Projects", href: "/projects" }, { label: project.name }]}
              title="Reports"
            />
            <ProjectNav project={project} current="reports" />
            <EmptyState
              title="Only the project’s owner can see its reports."
              description="Reports summarise the owner’s private results."
            />
          </>
        ) : (
          <>
            <title>{`Reports · ${project.name} · NovaFlow`}</title>
            <WorkspaceHeader
              crumbs={[
                { label: "Projects", href: "/projects" },
                { label: project.name, href: `/projects/${project.project_id}` },
                { label: "Reports" },
              ]}
              title="Reports"
            />
            <ProjectNav project={project} current="reports" />
            <div className="flex flex-col gap-14">
              <ReportsPanel project={project} />
              <AnalyticsPanel project={project} />
            </div>
          </>
        )
      }
    </WithProject>
  );
}
