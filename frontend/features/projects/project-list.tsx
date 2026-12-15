"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { MoreHorizontal, Plus, Search, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { controlClasses } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { Tabs, TabsContent, TabsList } from "@/components/ui/tabs";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { describeError } from "@/lib/api/client";
import {
  PROJECT_LIMITS,
  type Lifecycle,
  type Project,
  type ProjectListParams,
  type ProjectScope,
  type ProjectSort,
} from "@/lib/api/projects";
import { cn } from "@/lib/utils/cn";
import { formatDateTime, formatRelative } from "./format";
import {
  ArchiveDialog,
  CreateProjectDialog,
  LifecycleIndicator,
  useRestore,
} from "./project-dialogs";
import { useProjectList, useProjectSummary } from "./queries";

type View = "active" | "archived" | "assigned";

function readParams(search: URLSearchParams): { view: View; sort: ProjectSort; q: string } {
  const view = search.get("view");
  const sort = search.get("sort");
  return {
    view: view === "archived" || view === "assigned" ? view : "active",
    sort: sort === "name" ? "name" : "updated",
    q: (search.get("q") ?? "").slice(0, PROJECT_LIMITS.search),
  };
}

function toListParams(view: View, sort: ProjectSort, q: string): ProjectListParams {
  const scope: ProjectScope = view === "assigned" ? "assigned" : "owned";
  const lifecycle: Lifecycle = view === "archived" ? "archived" : "active";
  return { scope, lifecycle, sort, q };
}

/** Debounce typing so a search does not fire a request per keystroke. */
function useDebounced(value: string, ms: number) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}

export function ProjectList() {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const { view, sort, q } = readParams(search);
  const [text, setText] = useState(q);
  const debounced = useDebounced(text.trim(), 300);
  const [creating, setCreating] = useState(false);
  // Whichever button opened "New project" gets focus back when it closes.
  const opener = useRef<HTMLElement | null>(null);
  const openCreate = (event: React.MouseEvent<HTMLElement>) => {
    opener.current = event.currentTarget;
    setCreating(true);
  };
  const summary = useProjectSummary();

  // The URL is the state: reload, back/forward and shared links all work.
  function setParams(next: Partial<{ view: View; sort: ProjectSort; q: string }>) {
    const merged = { view, sort, q, ...next };
    const params = new URLSearchParams();
    if (merged.view !== "active") params.set("view", merged.view);
    if (merged.sort !== "updated") params.set("sort", merged.sort);
    if (merged.q) params.set("q", merged.q);
    const query = params.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }
  useEffect(() => {
    if (debounced !== q) setParams({ q: debounced });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only react to typing
  }, [debounced]);

  const list = useProjectList(toListParams(view, sort, q));
  const items: Project[] = list.data?.pages.flatMap((page) => page.items) ?? [];
  const assigned = summary.data?.assigned ?? 0;
  const tabs = [
    { value: "active", label: summary.data ? `Active (${summary.data.active})` : "Active" },
    { value: "archived", label: summary.data ? `Archived (${summary.data.archived})` : "Archived" },
    ...(assigned > 0 || view === "assigned"
      ? [{ value: "assigned", label: `Shared with you (${assigned})` }]
      : []),
  ];

  return (
    <>
      <WorkspaceHeader
        crumbs={[{ label: "Workspace" }, { label: "Projects" }]}
        title="Projects"
        description="Each project is a private workspace. Videos, brand policies and reports attach to projects as those phases are built."
        actions={
          <Button onClick={openCreate}>
            <Plus aria-hidden="true" className="size-4" strokeWidth={1.5} />
            New project
          </Button>
        }
      />
      <CreateProjectDialog open={creating} onOpenChange={setCreating} returnFocus={opener} />

      <Tabs value={view} onValueChange={(value) => setParams({ view: value as View })}>
        <TabsList label="Project state" tabs={tabs} />
        <TabsContent value={view} tabIndex={-1} className="outline-none">
          <div className="mt-6 flex flex-col gap-4 md:flex-row md:items-end">
            <div className="flex flex-1 flex-col gap-1.5">
              <label htmlFor="project-search" className="type-label">
                Search by name
              </label>
              <div className="relative">
                <Search
                  aria-hidden="true"
                  className="text-muted pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
                  strokeWidth={1.5}
                />
                <input
                  id="project-search"
                  type="search"
                  value={text}
                  maxLength={PROJECT_LIMITS.search}
                  onChange={(event) => setText(event.target.value)}
                  className={cn(controlClasses, "h-10 pr-10 pl-9")}
                  autoComplete="off"
                />
                {text ? (
                  <button
                    type="button"
                    aria-label="Clear search"
                    onClick={() => setText("")}
                    className="text-muted hover:text-ink absolute inset-y-0 right-0 flex w-10 items-center justify-center"
                  >
                    <X aria-hidden="true" className="size-4" strokeWidth={1.5} />
                  </button>
                ) : null}
              </div>
            </div>
            <div className="md:w-52">
              <Select
                label="Sort"
                value={sort}
                onValueChange={(value) => setParams({ sort: value as ProjectSort })}
                options={[
                  { value: "updated", label: "Recently updated" },
                  { value: "name", label: "Name, A to Z" },
                ]}
              />
            </div>
          </div>

          <ProjectResults
            view={view}
            q={q}
            list={list}
            items={items}
            onCreate={openCreate}
            onClearSearch={() => setText("")}
          />
        </TabsContent>
      </Tabs>
    </>
  );
}

function ProjectResults({
  view,
  q,
  list,
  items,
  onCreate,
  onClearSearch,
}: {
  view: View;
  q: string;
  list: ReturnType<typeof useProjectList>;
  items: Project[];
  onCreate: (event: React.MouseEvent<HTMLElement>) => void;
  onClearSearch: () => void;
}) {
  if (list.isPending) {
    return (
      <LoadingRegion label="Loading projects">
        <div className="border-ink mt-6 border-t">
          {[0, 1, 2].map((row) => (
            <div key={row} className="border-rule flex flex-col gap-2 border-b py-5">
              <Skeleton className="h-5 w-56" />
              <Skeleton className="h-4 w-80 max-w-full" />
            </div>
          ))}
        </div>
      </LoadingRegion>
    );
  }
  if (list.isError && items.length === 0) {
    return (
      <div className="mt-6">
        <ErrorState
          title="Projects could not be loaded"
          description={describeError(list.error)}
          onRetry={() => void list.refetch()}
          retrying={list.isFetching}
        />
      </div>
    );
  }

  const refreshing = list.isFetching && !list.isFetchingNextPage;
  let summaryText = "";
  if (q)
    summaryText = `${items.length}${list.hasNextPage ? "+" : ""} ${items.length === 1 ? "project matches" : "projects match"} “${q}”`;
  else
    summaryText = `${items.length}${list.hasNextPage ? "+" : ""} ${items.length === 1 ? "project" : "projects"} shown`;

  return (
    <div className="mt-6 flex flex-col gap-4">
      <p role="status" aria-live="polite" className="type-small text-muted">
        {refreshing ? "Updating…" : items.length ? summaryText : ""}
      </p>
      {items.length === 0 ? (
        q ? (
          <EmptyState
            title={`No projects match “${q}”`}
            description="Search looks for these characters anywhere in a project's name."
            action={
              <Button variant="secondary" onClick={onClearSearch}>
                Clear search
              </Button>
            }
          />
        ) : view === "archived" ? (
          <EmptyState
            title="Nothing archived"
            description="Archived projects appear here. Archiving keeps everything and can be undone."
          />
        ) : view === "assigned" ? (
          <EmptyState
            title="Nothing shared with you"
            description="Projects from the retired marketplace that were assigned to you appear here, read-only."
          />
        ) : (
          <EmptyState
            title="No projects yet"
            description="Create a project to start a workspace. Video analysis will attach to projects when it is built."
            action={<Button onClick={onCreate}>Create your first project</Button>}
          />
        )
      ) : (
        <ul aria-label="Projects" className={cn("border-ink border-t", refreshing && "opacity-70")}>
          {items.map((project) => (
            <ProjectRow key={project.project_id} project={project} />
          ))}
        </ul>
      )}
      {list.isError && items.length > 0 ? (
        <ErrorState
          title="More projects could not be loaded"
          description={describeError(list.error)}
          onRetry={() => void list.fetchNextPage()}
          retrying={list.isFetchingNextPage}
        />
      ) : null}
      {list.hasNextPage ? (
        <div>
          <Button
            variant="secondary"
            loading={list.isFetchingNextPage}
            onClick={() => void list.fetchNextPage()}
          >
            Load more projects
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function ProjectRow({ project }: { project: Project }) {
  const router = useRouter();
  const [archiving, setArchiving] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const { restore, pending } = useRestore();
  const href = `/projects/${project.project_id}`;
  const owner = project.access === "owner";
  return (
    <li className="border-rule grid gap-x-6 gap-y-2 border-b py-5 md:grid-cols-[minmax(0,1fr)_9rem_10rem_2.5rem] md:items-center">
      <div className="flex min-w-0 flex-col gap-1">
        <Link
          href={href}
          className="type-h4 hover:text-accent truncate underline-offset-4 hover:underline"
        >
          {project.name}
        </Link>
        {project.description ? (
          <p className="type-small text-ink-2 line-clamp-2">{project.description}</p>
        ) : (
          <p className="type-small text-muted">No description</p>
        )}
      </div>
      {/* One line under the name on phones; its own grid columns from md. */}
      <div className="flex items-center gap-5 md:contents">
        <div>
          <LifecycleIndicator lifecycle={project.lifecycle} />
        </div>
        <p className="type-small text-ink-2">
          <span className="sr-only">Updated </span>
          <time dateTime={project.updated_at} title={formatDateTime(project.updated_at)}>
            {formatRelative(project.updated_at)}
          </time>
        </p>
        <div className="ml-auto md:ml-0 md:justify-self-end">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                ref={menuButton}
                variant="ghost"
                size="sm"
                aria-label={`Actions for ${project.name}`}
                className="w-10 px-0"
              >
                <MoreHorizontal aria-hidden="true" className="size-4" strokeWidth={1.5} />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuItem onSelect={() => router.push(href)}>Open</DropdownMenuItem>
              {owner && project.lifecycle === "active" ? (
                <>
                  <DropdownMenuItem onSelect={() => router.push(`${href}/settings`)}>
                    Edit details
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => setArchiving(true)}>Archive…</DropdownMenuItem>
                </>
              ) : null}
              {owner && project.lifecycle === "archived" ? (
                <DropdownMenuItem disabled={pending} onSelect={() => restore(project)}>
                  Restore
                </DropdownMenuItem>
              ) : null}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
      <ArchiveDialog
        project={project}
        open={archiving}
        onOpenChange={setArchiving}
        returnFocus={menuButton}
      />
    </li>
  );
}
