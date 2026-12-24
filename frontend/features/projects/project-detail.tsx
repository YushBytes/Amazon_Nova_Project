"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Archive, ArchiveRestore, Settings } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { ApiError, describeError } from "@/lib/api/client";
import type { Project } from "@/lib/api/projects";
import { cn } from "@/lib/utils/cn";
import { formatDateTime } from "./format";
import { VideoLibrary } from "@/features/videos/video-library";
import { ProjectPolicySettings, ProjectPolicySummary } from "@/features/policies/project-policy";
import { ArchiveDialog, EditProjectForm, LifecycleIndicator, useRestore } from "./project-dialogs";
import { useProject } from "./queries";

/** Loads one project and renders `children` with it, or the right state. */
export function WithProject({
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

export function ProjectNav({
  project,
  current,
}: {
  project: Project;
  current: "overview" | "knowledge" | "reports" | "settings";
}) {
  const base = `/projects/${project.project_id}`;
  const tabs = [
    { key: "overview", label: "Overview", href: base },
    { key: "knowledge", label: "Knowledge", href: `${base}/knowledge` },
    { key: "reports", label: "Reports", href: `${base}/reports` },
    { key: "settings", label: "Settings", href: `${base}/settings` },
  ] as const;
  return (
    // Wraps rather than scrolling the page at 320 px / 400% zoom (four tabs since Phase 10).
    <nav
      aria-label="Project sections"
      className="border-rule mb-8 flex flex-wrap gap-x-4 border-b sm:gap-x-6"
    >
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

export function StateNotice({ project }: { project: Project }) {
  if (project.access === "assigned") {
    return (
      <p className="type-small border-info text-ink-2 mb-6 border-l-2 pl-3">
        Shared with you read-only: this project was assigned to you in an earlier version of
        NovaFlow.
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

/** What shapes an analysis, shown until it is set up. Never blocks an upload. */
function SetupSteps({ project }: { project: Project }) {
  const base = `/projects/${project.project_id}`;
  const missing = [
    !project.brand_names?.length && {
      href: `${base}/settings`,
      label: "List your brand names",
      why: "so your own logo and products are not flagged as another company’s.",
    },
    !project.policy && {
      href: "/policies",
      label: "Add a brand policy",
      why: "to check your own rules. Without one, NovaFlow runs a general check and lists potential concerns for you to judge.",
    },
  ].filter((step) => step !== false);
  if (!missing.length || project.access !== "owner" || project.lifecycle !== "active") return null;
  return (
    <section
      aria-labelledby="setup-heading"
      className="border-info flex flex-col gap-2 border-l-2 pl-4"
    >
      <h2 id="setup-heading" className="type-label">
        For more useful results
      </h2>
      <ul className="type-small text-ink-2 flex max-w-prose flex-col gap-1">
        {missing.map((step) => (
          <li key={step.label}>
            <Link href={step.href} className="text-ink underline underline-offset-4">
              {step.label}
            </Link>{" "}
            {step.why}
          </li>
        ))}
      </ul>
    </section>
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
          <div className="grid gap-x-10 gap-y-12 lg:grid-cols-[minmax(0,1fr)_18rem]">
            <div className="flex min-w-0 flex-col gap-8">
              {project.description ? (
                <section aria-label="Brief">
                  <p className="type-body max-w-prose whitespace-pre-line">{project.description}</p>
                </section>
              ) : null}
              <SetupSteps project={project} />
              <VideoLibrary project={project} />
            </div>
            <section aria-labelledby="details">
              <h2 id="details" className="type-caption text-muted mb-3">
                Details
              </h2>
              <dl className="border-ink border-t">
                {[
                  ["State", <LifecycleIndicator key="s" lifecycle={project.lifecycle} />],
                  ["Brand policy", <ProjectPolicySummary key="p" project={project} />],
                  ["Your brand names", project.brand_names?.join(", ") || "None listed"],
                  ["Created", formatDateTime(project.created_at)],
                  ["Last updated", formatDateTime(project.updated_at)],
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
                    ? "Archiving hides the project from your active list. Nothing is deleted and you can restore it."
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
