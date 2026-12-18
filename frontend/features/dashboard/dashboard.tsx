"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState, UnavailableState } from "@/components/ui/states";
import { describeError } from "@/lib/api/client";
import { useAccount } from "@/features/session/session";
import { formatDateTime, formatRelative } from "@/features/projects/format";
import { CreateProjectDialog, LifecycleIndicator } from "@/features/projects/project-dialogs";
import { useProjectList, useProjectSummary } from "@/features/projects/queries";
import { UnassignedVideos } from "@/features/videos/unassigned-videos";

const RECENT = { scope: "owned", lifecycle: "active", sort: "updated", q: "", limit: 5 } as const;

function greeting(hour: number) {
  if (hour < 5) return "Working late";
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export function Dashboard() {
  const account = useAccount();
  const summary = useProjectSummary();
  const recent = useProjectList(RECENT);
  const [creating, setCreating] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const openCreate = (event: React.MouseEvent<HTMLElement>) => {
    opener.current = event.currentTarget;
    setCreating(true);
  };
  const projects = recent.data?.pages[0]?.items ?? [];

  return (
    <div className="flex flex-col gap-12">
      <header className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div className="flex flex-col gap-2">
          <p className="type-caption text-muted">Dashboard</p>
          <h1 className="type-h1">
            {greeting(new Date().getHours())}, {account.display_name}.
          </h1>
        </div>
        <Button onClick={openCreate}>
          <Plus aria-hidden="true" className="size-4" strokeWidth={1.5} />
          New project
        </Button>
      </header>
      <CreateProjectDialog open={creating} onOpenChange={setCreating} returnFocus={opener} />

      <section aria-labelledby="counts-heading">
        <h2 id="counts-heading" className="sr-only">
          Your projects in numbers
        </h2>
        {summary.isError ? (
          <ErrorState
            title="Project counts could not be loaded"
            description={describeError(summary.error)}
            onRetry={() => void summary.refetch()}
            retrying={summary.isFetching}
          />
        ) : (
          <dl
            className={`border-ink grid grid-cols-2 border-t ${summary.data?.assigned ? "md:grid-cols-3" : ""}`}
          >
            {[
              { label: "Active projects", value: summary.data?.active, href: "/projects" },
              { label: "Archived", value: summary.data?.archived, href: "/projects?view=archived" },
              ...(summary.data?.assigned
                ? [
                    {
                      label: "Shared with you",
                      value: summary.data.assigned,
                      href: "/projects?view=assigned",
                    },
                  ]
                : []),
            ].map((item) => (
              <div key={item.label} className="border-rule flex flex-col gap-1 border-b py-5 pr-6">
                <dt className="type-small text-muted">{item.label}</dt>
                <dd>
                  {item.value === undefined ? (
                    <LoadingRegion label={`Loading ${item.label.toLowerCase()}`}>
                      <Skeleton className="h-10 w-12" />
                    </LoadingRegion>
                  ) : (
                    <Link href={item.href} className="type-display hover:text-accent leading-none">
                      {item.value}
                    </Link>
                  )}
                </dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <section aria-labelledby="recent-heading" className="flex flex-col gap-4">
        <div className="flex items-end justify-between gap-4">
          <h2 id="recent-heading" className="type-h3">
            Recently updated
          </h2>
          <Link
            href="/projects"
            className="type-label text-ink-2 hover:text-ink inline-flex items-center gap-1.5 underline-offset-4 hover:underline"
          >
            All projects
            <ArrowRight aria-hidden="true" className="size-4" strokeWidth={1.5} />
          </Link>
        </div>
        {recent.isPending ? (
          <LoadingRegion label="Loading recent projects">
            <div className="flex flex-col gap-3">
              {[0, 1, 2].map((row) => (
                <Skeleton key={row} className="h-12 w-full" />
              ))}
            </div>
          </LoadingRegion>
        ) : recent.isError ? (
          <ErrorState
            title="Recent projects could not be loaded"
            description={describeError(recent.error)}
            onRetry={() => void recent.refetch()}
            retrying={recent.isFetching}
          />
        ) : projects.length === 0 ? (
          <EmptyState
            title="No projects yet"
            description="A project is the workspace your videos, brand policies and reports belong to. Create one, then upload a video to it for analysis."
            action={<Button onClick={openCreate}>Create your first project</Button>}
          />
        ) : (
          <ul className="border-ink border-t">
            {projects.map((project) => (
              <li
                key={project.project_id}
                className="border-rule flex flex-wrap items-center justify-between gap-x-6 gap-y-1 border-b py-4"
              >
                <Link
                  href={`/projects/${project.project_id}`}
                  className="type-h4 hover:text-accent min-w-0 truncate underline-offset-4 hover:underline"
                >
                  {project.name}
                </Link>
                <span className="flex items-center gap-6">
                  <LifecycleIndicator lifecycle={project.lifecycle} />
                  <time
                    dateTime={project.updated_at}
                    title={formatDateTime(project.updated_at)}
                    className="type-small text-ink-2"
                  >
                    {formatRelative(project.updated_at)}
                  </time>
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <UnassignedVideos />

      <section aria-labelledby="next-heading" className="flex flex-col gap-4">
        <h2 id="next-heading" className="type-h3">
          Not built yet
        </h2>
        <UnavailableState
          title="Brand policies"
          phase="Phase 4"
          description="Checking videos against your own brand rules. Today every video is checked against one fixed baseline policy."
        />
        <p className="type-small text-ink-2">
          Want to see what the backend is doing?{" "}
          <Link href="/status" className="text-ink underline underline-offset-4">
            System status
          </Link>{" "}
          reports its live health checks.
        </p>
      </section>
    </div>
  );
}
