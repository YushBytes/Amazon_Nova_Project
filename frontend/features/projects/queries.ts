"use client";

import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  archiveProject,
  createProject,
  getProject,
  getProjectSummary,
  listProjects,
  restoreProject,
  updateProject,
  type Project,
  type ProjectListParams,
} from "@/lib/api/projects";
import { useAccount, userKey } from "@/features/session/session";

// Every key starts ["user", <account id>, "projects", ...]: see session.tsx.
function useKeys() {
  const { id } = useAccount();
  return {
    all: userKey(id, "projects"),
    list: (params: ProjectListParams) => userKey(id, "projects", "list", params),
    summary: userKey(id, "projects", "summary"),
    detail: (projectId: string) => userKey(id, "projects", "detail", projectId),
  };
}

export function useProjectList(params: ProjectListParams) {
  const keys = useKeys();
  return useInfiniteQuery({
    queryKey: keys.list(params),
    queryFn: ({ pageParam, signal }) => listProjects(params, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    // Keep the previous result on screen while a new search loads, marked as
    // refreshing, instead of flashing a skeleton on every keystroke.
    placeholderData: keepPreviousData,
  });
}

export function useProjectSummary() {
  const keys = useKeys();
  return useQuery({ queryKey: keys.summary, queryFn: ({ signal }) => getProjectSummary(signal) });
}

export function useProject(projectId: string) {
  const keys = useKeys();
  return useQuery({
    queryKey: keys.detail(projectId),
    queryFn: ({ signal }) => getProject(projectId, signal),
  });
}

/** After any change: store the server's copy, refresh every list and count. */
function useApplyProject() {
  const client = useQueryClient();
  const keys = useKeys();
  return (project: Project) => {
    client.setQueryData(keys.detail(project.project_id), project);
    void client.invalidateQueries({ queryKey: keys.all, refetchType: "active" });
  };
}

export function useCreateProject() {
  const apply = useApplyProject();
  return useMutation({ mutationFn: createProject, onSuccess: apply });
}

export function useUpdateProject(projectId: string) {
  const apply = useApplyProject();
  return useMutation({
    mutationFn: (body: {
      revision: number;
      name?: string;
      description?: string;
      brand_names?: string[];
    }) => updateProject(projectId, body),
    onSuccess: apply,
  });
}

/** Archive or restore. Not optimistic: the state shown is the state stored. */
export function useLifecycleChange() {
  const apply = useApplyProject();
  return useMutation({
    mutationFn: ({ project, to }: { project: Project; to: "archived" | "active" }) =>
      to === "archived"
        ? archiveProject(project.project_id, project.revision)
        : restoreProject(project.project_id, project.revision),
    onSuccess: apply,
  });
}

/** Reload one project after a conflict, so the person sees what changed. */
export function useRefreshProject() {
  const client = useQueryClient();
  const keys = useKeys();
  return (projectId: string) => client.invalidateQueries({ queryKey: keys.detail(projectId) });
}
