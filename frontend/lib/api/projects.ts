import * as z from "@/lib/zod";
import type * as Api from "./schema";
import type { Equals, Expect } from "./contract";
import { request } from "./client";

// Contracts for /projects/* (backend/projects.py).

export const projectSchema = z.object({
  project_id: z.string(),
  name: z.string(),
  description: z.string(),
  lifecycle: z.enum(["active", "archived"]),
  created_at: z.string(),
  updated_at: z.string(),
  archived_at: z.nullable(z.string()),
  revision: z.int().check(z.positive()),
  access: z.enum(["owner", "assigned"]),
  migrated: z.boolean(),
  policy: z.optional(
    z.nullable(z.object({ policy_id: z.string(), version: z.int(), name: z.string() })),
  ),
  brand_names: z.optional(z.array(z.string())),
});

export const projectPageSchema = z.object({
  items: z.array(projectSchema),
  next_cursor: z.nullable(z.string()),
});

const count = z.int().check(z.nonnegative());
export const projectSummarySchema = z.object({ active: count, archived: count, assigned: count });

export type Project = z.infer<typeof projectSchema>;
export type ProjectPage = z.infer<typeof projectPageSchema>;
export type ProjectSummary = z.infer<typeof projectSummarySchema>;

export type _Checks = [
  Expect<Equals<Project, Api.ProjectResponse>>,
  Expect<Equals<ProjectPage, Api.ProjectPage>>,
  Expect<Equals<ProjectSummary, Api.ProjectSummary>>,
];

export type Lifecycle = Project["lifecycle"];
export type ProjectSort = "updated" | "name";
export type ProjectScope = "owned" | "assigned";

export interface ProjectListParams {
  lifecycle: Lifecycle;
  scope: ProjectScope;
  sort: ProjectSort;
  q: string;
  limit?: number;
}

/** Same limits the API enforces; checked here so a bad value never leaves. */
export const PROJECT_LIMITS = {
  name: 120,
  description: 2000,
  search: 100,
  pageSize: 20,
  brandNames: 10,
  brandName: 60,
} as const;

export function listProjects(
  params: ProjectListParams,
  cursor: string | null,
  signal?: AbortSignal,
) {
  const query = new URLSearchParams({
    lifecycle: params.lifecycle,
    scope: params.scope,
    sort: params.sort,
    limit: String(params.limit ?? PROJECT_LIMITS.pageSize),
  });
  if (params.q) query.set("q", params.q);
  if (cursor) query.set("cursor", cursor);
  return request(`/projects?${query}`, { schema: projectPageSchema, signal }).then((r) => r.data);
}

export const getProjectSummary = (signal?: AbortSignal) =>
  request("/projects/summary", { schema: projectSummarySchema, signal }).then((r) => r.data);

export const getProject = (projectId: string, signal?: AbortSignal) =>
  request(`/projects/${encodeURIComponent(projectId)}`, { schema: projectSchema, signal }).then(
    (r) => r.data,
  );

export const createProject = (body: Api.ProjectCreate) =>
  request("/projects", { schema: projectSchema, method: "POST", body }).then((r) => r.data);

export const updateProject = (projectId: string, body: Api.ProjectUpdate) =>
  request(`/projects/${encodeURIComponent(projectId)}`, {
    schema: projectSchema,
    method: "PATCH",
    body,
  }).then((r) => r.data);

export const archiveProject = (projectId: string, revision: number) =>
  request(`/projects/${encodeURIComponent(projectId)}/archive`, {
    schema: projectSchema,
    method: "POST",
    body: { revision },
  }).then((r) => r.data);

/** Pin a published policy version (or none: the baseline) to the project. */
export const assignProjectPolicy = (
  projectId: string,
  body: { revision: number; policy_id: string | null; version: number | null },
) =>
  request(`/projects/${encodeURIComponent(projectId)}/policy`, {
    schema: projectSchema,
    method: "POST",
    body,
  }).then((r) => r.data);

export const restoreProject = (projectId: string, revision: number) =>
  request(`/projects/${encodeURIComponent(projectId)}/restore`, {
    schema: projectSchema,
    method: "POST",
    body: { revision },
  }).then((r) => r.data);
