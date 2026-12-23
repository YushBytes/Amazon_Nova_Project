"use client";

import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { queueCounts, rowsFor, summarize, type HealthSnapshot } from "./interpret";
import { useSystemHealth } from "./use-system-health";

const timeFormat = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export function StatusPanel() {
  const { snapshot, refreshing, refresh } = useSystemHealth();
  // ONE live region that exists from the first render and only changes its
  // text: screen readers often skip text inside a newly inserted live region.
  const summary = snapshot ? summarize(snapshot) : null;
  const announcement = !summary
    ? "Checking NovaFlow…"
    : refreshing
      ? "Checking again…"
      : `${summary.title}. ${summary.description}`;

  return (
    <Card aria-labelledby="service-health-title">
      <header className="border-rule flex flex-wrap items-start justify-between gap-4 border-b px-5 py-4">
        <div className="flex flex-col gap-1">
          <h2 id="service-health-title" className="type-h4">
            Service health
          </h2>
          <p className="type-small text-muted">
            {snapshot ? <>Last checked {timeFormat.format(snapshot.checkedAt)}</> : "Checking…"}
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={refresh}
          loading={refreshing}
          disabled={!snapshot}
        >
          {refreshing ? null : (
            <RefreshCw aria-hidden="true" className="size-4" strokeWidth={1.5} />
          )}
          Check again
        </Button>
      </header>
      <p role="status" className="sr-only">
        {announcement}
      </p>
      <CardBody>{snapshot ? <Loaded snapshot={snapshot} /> : <Loading />}</CardBody>
    </Card>
  );
}

function Loading() {
  return (
    <div aria-busy="true" className="flex flex-col gap-4 py-2">
      <Skeleton className="h-7 w-64" />
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} className="h-12 w-full" />
      ))}
    </div>
  );
}

function Loaded({ snapshot }: { snapshot: HealthSnapshot }) {
  const summary = summarize(snapshot);
  const rows = rowsFor(snapshot);
  const counts = queueCounts(snapshot);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <StatusIndicator tone={summary.tone} label={summary.title} size="large" />
        <p className="type-body text-ink-2">{summary.description}</p>
      </div>

      <table className="w-full border-collapse text-left">
        <caption className="sr-only">Service health checks</caption>
        <thead>
          <tr className="border-ink border-t">
            <th scope="col" className="type-caption text-muted py-2 pr-4 font-medium">
              Check
            </th>
            <th scope="col" className="type-caption text-muted py-2 pr-4 font-medium">
              State
            </th>
            <th
              scope="col"
              className="type-caption text-muted hidden py-2 font-medium md:table-cell"
            >
              Detail
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.source} className="border-rule border-t align-top">
              <th scope="row" className="py-3 pr-4 font-normal">
                <span className="type-label block">{row.name}</span>
              </th>
              <td className="py-3 pr-4">
                <StatusIndicator tone={row.tone} label={row.label} />
                <p className="type-small text-ink-2 mt-1 md:hidden">{row.detail}</p>
              </td>
              <td className="type-small text-ink-2 hidden py-3 md:table-cell">{row.detail}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {counts ? (
        <section aria-labelledby="queue-title" className="flex flex-col gap-3">
          <h3 id="queue-title" className="type-caption text-muted">
            Jobs by state
          </h3>
          <dl className="grid grid-cols-2 gap-px border border-rule bg-rule sm:grid-cols-3 xl:grid-cols-6">
            {counts.map(([state, count]) => (
              <div key={state} className="bg-raised flex flex-col gap-1 px-3 py-2">
                <dt className="type-caption text-muted">{state}</dt>
                <dd className="type-h3">{count}</dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}

      <p className="type-small text-muted border-rule border-t pt-4">
        These checks cover the NovaFlow service and its database. They do not test video analysis or
        media storage, so a passing status does not guarantee an analysis will succeed.
      </p>
    </div>
  );
}
