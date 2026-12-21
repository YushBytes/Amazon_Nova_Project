import * as z from "@/lib/zod";
import type * as Api from "./schema";
import type { Equals, Expect } from "./contract";
import { request } from "./client";

// Contracts for the agent workflow routes (backend/agent_routes.py).

const opt = <T extends z.ZodMiniType>(schema: T) => z.optional(z.nullable(schema));
const count = z.int().check(z.nonnegative());

export const stepSchema = z.object({
  index: count,
  tool: z.string(),
  label: z.string(),
  effect: z.enum(["read", "spend", "create"]),
  rationale: z.string(),
  status: z.enum([
    "pending",
    "awaiting_approval",
    "running",
    "completed",
    "skipped",
    "failed",
    "cancelled",
  ]),
  requires_approval: z.boolean(),
  pending_action_hash: opt(z.string()),
  action_description: opt(z.string()),
  approved_at: opt(z.string()),
  output: opt(z.record(z.string(), z.unknown())),
  error: opt(z.string()),
  attempts: count,
  started_at: opt(z.string()),
  ended_at: opt(z.string()),
  planned_by: z.optional(z.enum(["workflow", "model", "rules"])),
  planner_model: opt(z.string()),
  rejected_proposals: z.optional(z.array(z.object({ tool: z.string(), reason: z.string() }))),
  fallback_reason: opt(z.string()),
});

export const runSchema = z.object({
  run_id: z.string(),
  video_id: z.string(),
  workflow: z.string(),
  state: z.enum(["queued", "running", "awaiting_approval", "completed", "failed", "cancelled"]),
  planner_mode: z.optional(z.enum(["local", "rules", "bedrock"])),
  steps: z.array(stepSchema),
  usage: z.record(z.string(), z.number()),
  budget: z.record(z.string(), z.number()),
  cancel_requested: z.boolean(),
  error: opt(z.string()),
  retry_available: z.boolean(),
  created_at: z.string(),
  updated_at: z.string(),
  ended_at: opt(z.string()),
});

export const runListSchema = z.object({ items: z.array(runSchema) });

export type WorkflowStep = z.infer<typeof stepSchema>;
export type WorkflowRun = z.infer<typeof runSchema>;
export type WorkflowRunList = z.infer<typeof runListSchema>;

export type _Checks = [
  Expect<Equals<WorkflowRun, Api.RunView>>,
  Expect<Equals<WorkflowRunList, Api.RunList>>,
];

const enc = encodeURIComponent;

export const listWorkflows = (videoId: string, signal?: AbortSignal) =>
  request(`/videos/${enc(videoId)}/workflows`, { schema: runListSchema, signal }).then(
    (r) => r.data,
  );

export const startWorkflow = (videoId: string) =>
  request(`/videos/${enc(videoId)}/workflows`, { schema: runSchema, method: "POST" }).then(
    (r) => r.data,
  );

export const approveStep = (runId: string, index: number, actionHash: string) =>
  request(`/workflows/${enc(runId)}/steps/${index}/approve`, {
    schema: runSchema,
    method: "POST",
    body: { action_hash: actionHash },
  }).then((r) => r.data);

export const rejectStep = (runId: string, index: number) =>
  request(`/workflows/${enc(runId)}/steps/${index}/reject`, {
    schema: runSchema,
    method: "POST",
  }).then((r) => r.data);

export const cancelWorkflow = (runId: string) =>
  request(`/workflows/${enc(runId)}/cancel`, { schema: runSchema, method: "POST" }).then(
    (r) => r.data,
  );

export const retryWorkflow = (runId: string) =>
  request(`/workflows/${enc(runId)}/retry`, { schema: runSchema, method: "POST" }).then(
    (r) => r.data,
  );
