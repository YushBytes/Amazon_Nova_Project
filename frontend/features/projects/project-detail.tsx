"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Archive, ArchiveRestore, Settings } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState, UnavailableState } from "@/components/ui/states";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { ApiError, describeError } from "@/lib/api/client";
import type { Project } from "@/lib/api/projects";
import { cn } from "@/lib/utils/cn";
import { formatDateTime } from "./format";
import { VideoLibrary } from "@/features/videos/video-library";
import { ProjectPolicySettings, ProjectPolicySummary } from "@/features/policies/project-policy";
import { ArchiveDialog, EditProjectForm, LifecycleIndicator, useRestore } from "./project-dialogs";
import { useProject } from "./queries";

const PLANNED: ReadonlyArray<{ title: string; phase: string; description: string }> = [
  {
    title: "Knowledge base",
    phase: "Phase 5",
    description: "Brand guidelines and reference documents for context.",
  },
  {
    title: "Findings and corrections",
    phase: "Phase 8",
    description: "Review findings and approve corrected versions.",
  },
  { title: "Reports", phase: "Phase 10", description: "Compliance reports for this project." },
];

/** Loads one project and renders `children` with it, or the right state. */
function WithProject({
  projectId,
  children,
}: {
  projectId: string;
  children: (project: Project) => React.ReactNode;
}) {
  const query = useProject(projectId);
  if (query.data) return <>{children(query.data)}</>;
  if (query.isError) {
    const missing = query.error instanceof ApiError && query.error.status === 404;
    return (
      <>
        <WorkspaceHeader
          crumbs={[{ label: "Projects", href: "/projects" }, { label: "Not available" }]}
          title={missing ? "Project not found" : "Project unavailable"}
        />
        {missing ? (
          // One message for "never existed" and "belongs to someone else": the
          // page must not confirm that another account's project exists.
          <EmptyState
            title="There is no project at this address that you can open."
            description="It may have been mistyped, or it belongs to another account."
            action={
              <Button asChild variant="secondary">
                <Link href="/projects">Back to projects</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState
            title="The project could not be loaded"
            description={describeError(query.error)}
            onRetry={() => void query.refetch()}
            retrying={query.isFetching}
          />
        )}
      </>
    );
  }
  return (
    <LoadingRegion label="Loading project">
      <div className="flex flex-col gap-4">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-10 w-80 max-w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    </LoadingRegion>
  );
}

function ProjectNav({ project, current }: { project: Project; current: "overview" | "settings" }) {
  const base = `/projects/${project.project_id}`;
  const tabs = [
    { key: "overview", label: "Overview", href: base },
    { key: "settings", label: "Settings", href: `${base}/settings` },
  ] as const;
  return (
    <nav aria-label="Project sections" className="border-rule mb-8 flex gap-6 border-b">
      {tabs.map((tab) => (
        <Link
          key={tab.key}
          href={tab.href}
          aria-current={tab.key === current ? "page" : undefined}
          className={cn(
            "type-label -mb-px border-b-2 py-2.5",
            tab.key === current
              ? "border-ink text-ink"
              : "text-muted hover:text-ink border-transparent",
          )}
        >
          {tab.label}
        </Link>
      ))}
    </nav>
  );
}

function StateNotice({ project }: { project: Project }) {
  if (project.access === "assigned") {
    return (
      <p className="type-small border-info text-ink-2 mb-6 border-l-2 pl-3">
        Shared with you read-only: this project was assigned to you in the retired marketplace.
      </p>
    );
  }
  if (project.lifecycle === "archived") {
    return (
      <p className="type-small border-warning text-ink-2 mb-6 border-l-2 pl-3">
        Archived {project.archived_at ? formatDateTime(project.archived_at) : ""}. Restore it to
        make changes.
      </p>
    );
  }
  return null;
}

function LifecycleActions({ project, onArchived }: { project: Project; onArchived?: () => void }) {
  const [archiving, setArchiving] = useState(false);
  const archiveButton = useRef<HTMLButtonElement>(null);
  const { restore, pending } = useRestore();
  if (project.access !== "owner") return null;
  return project.lifecycle === "active" ? (
    <>
      <Button ref={archiveButton} variant="secondary" onClick={() => setArchiving(true)}>
        <Archive aria-hidden="true" className="size-4" strokeWidth={1.5} />
        Archive
      </Button>
      <ArchiveDialog
        returnFocus={archiveButton}
        project={project}
        open={archiving}
        onOpenChange={setArchiving}
        onArchived={onArchived}
      />
    </>
  ) : (
    <Button variant="secondary" loading={pending} onClick={() => restore(project)}>
      <ArchiveRestore aria-hidden="true" className="size-4" strokeWidth={1.5} />
      Restore
    </Button>
  );
}

export function ProjectOverview({ projectId }: { projectId: string }) {
  return (
    <WithProject projectId={projectId}>
      {(project) => (
        <>
          <title>{`${project.name} · NovaFlow`}</title>
          <WorkspaceHeader
            crumbs={[{ label: "Projects", href: "/projects" }, { label: project.name }]}
            title={project.name}
            actions={
              <div className="flex flex-wrap gap-3">
                {project.access === "owner" && project.lifecycle === "active" ? (
                  <Button asChild variant="secondary">
                    <Link href={`/projects/${project.project_id}/settings`}>
                      <Settings aria-hidden="true" className="size-4" strokeWidth={1.5} />
                      Edit
                    </Link>
                  </Button>
                ) : null}
                <LifecycleActions project={project} />
              </div>
            }
          />
          <ProjectNav project={project} current="overview" />
          <StateNotice project={project} />
          <div className="grid gap-10 lg:grid-cols-[minmax(0,2fr)_minmax(16rem,1fr)]">
            <section aria-labelledby="brief" className="flex flex-col gap-3">
              <h2 id="brief" className="type-caption text-muted">
                Brief
              </h2>
              {project.description ? (
                <p className="type-body max-w-prose whitespace-pre-line">{project.description}</p>
              ) : (
                <p className="type-body text-muted">No description yet.</p>
              )}
            </section>
            <section aria-labelledby="details">
              <h2 id="details" className="type-caption text-muted mb-3">
                Details
              </h2>
              <dl className="border-ink border-t">
                {[
                  ["State", <LifecycleIndicator key="s" lifecycle={project.lifecycle} />],
                  ["Brand policy", <ProjectPolicySummary key="p" project={project} />],
                  ["Created", formatDateTime(project.created_at)],
                  ["Last updated", formatDateTime(project.updated_at)],
                  [
                    "Project ID",
                    <span key="i" className="type-data break-all">
                      {project.project_id}
                    </span>,
                  ],
                ].map(([term, value]) => (
                  <div
                    key={String(term)}
                    className="border-rule grid grid-cols-[7.5rem_1fr] gap-3 border-b py-3"
                  >
                    <dt className="type-small text-muted">{term}</dt>
                    <dd className="type-small text-ink">{value}</dd>
                  </div>
                ))}
              </dl>
            </section>
          </div>
          <div className="mt-12">
            <VideoLibrary project={project} />
          </div>
          <section aria-labelledby="coming" className="mt-14 flex flex-col gap-4">
            <h2 id="coming" className="type-h3">
              What this project will hold
            </h2>
            <p className="type-body text-ink-2 max-w-prose">
              These parts of a project are not built yet. Each names the phase that builds it.
            </p>
            <ul className="grid gap-4 md:grid-cols-2">
              {PLANNED.map((item) => (
                <li key={item.title}>
                  <UnavailableState {...item} />
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </WithProject>
  );
}

export function ProjectSettings({ projectId }: { projectId: string }) {
  const router = useRouter();
  return (
    <WithProject projectId={projectId}>
      {(project) => (
        <>
          <title>{`Settings · ${project.name} · NovaFlow`}</title>
          <WorkspaceHeader
            crumbs={[
              { label: "Projects", href: "/projects" },
              { label: project.name, href: `/projects/${project.project_id}` },
              { label: "Settings" },
            ]}
            title="Project settings"
          />
          <ProjectNav project={project} current="settings" />
          <StateNotice project={project} />
          <div className="flex flex-col gap-12">
            <section aria-labelledby="details-heading" className="flex flex-col gap-4">
              <h2 id="details-heading" className="type-h3">
                Details
              </h2>
              {project.access === "owner" && project.lifecycle === "active" ? (
                <EditProjectForm project={project} />
              ) : (
                <p className="type-body text-ink-2">
                  {project.access === "owner"
                    ? "Restore this project to edit its details."
                    : "You can read this project but not change it."}
                </p>
              )}
            </section>
            <ProjectPolicySettings project={project} />
            {project.access === "owner" ? (
              <section
                aria-labelledby="lifecycle-heading"
                className="border-rule flex flex-col items-start gap-3 border-t pt-8"
              >
                <h2 id="lifecycle-heading" className="type-h3">
                  {project.lifecycle === "active" ? "Archive" : "Restore"}
                </h2>
                <p className="type-body text-ink-2 max-w-prose">
                  {project.lifecycle === "active"
                    ? "Archiving hides the project from your active list. Nothing is deleted and you can restore it. Projects cannot be deleted permanently yet."
                    : "Restoring returns the project to your active list, ready to edit."}
                </p>
                <LifecycleActions
                  project={project}
                  onArchived={() => router.push("/projects?view=archived")}
                />
              </section>
            ) : null}
          </div>
        </>
      )}
    </WithProject>
  );
}
