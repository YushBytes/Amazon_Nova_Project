import * as z from "@/lib/zod";
import { getJson } from "./client";

// Contracts for the backend's three health endpoints, transcribed from
// backend/app.py (health_live, health_ready, health_worker) and
// docs/architecture/API_CONTRACTS.md. Hand-written per ADR 0003: three small
// shapes do not justify a generator, and the runtime check catches drift.

const count = z.int().check(z.nonnegative());

export const livenessSchema = z.object({
  status: z.literal("alive"),
  mode: z.string(),
});

export const readinessSchema = z.object({
  status: z.enum(["ready", "not_ready"]),
  checks: z.array(z.object({ name: z.string(), ok: z.boolean(), detail: z.string() })),
});

export const workerHealthSchema = z.union([
  z.object({
    status: z.enum(["ok", "degraded"]),
    execution_mode: z.string(),
    counts: z.record(z.string(), count),
    active: count,
    abandoned: count,
    note: z.string(),
  }),
  // 503 when the job store itself cannot be read.
  z.object({ status: z.literal("unknown"), detail: z.string() }),
]);

export type Liveness = z.infer<typeof livenessSchema>;
export type Readiness = z.infer<typeof readinessSchema>;
export type WorkerHealth = z.infer<typeof workerHealthSchema>;

// Readiness and worker health answer 503 *with a body* when degraded; that is
// an answer to display, not a failure to throw.
const HEALTH_STATUSES = [200, 503] as const;

export const getLiveness = (signal?: AbortSignal) =>
  getJson("/health/live", { schema: livenessSchema, signal });

export const getReadiness = (signal?: AbortSignal) =>
  getJson("/health/ready", { schema: readinessSchema, signal, acceptStatuses: HEALTH_STATUSES });

export const getWorkerHealth = (signal?: AbortSignal) =>
  getJson("/health/worker", {
    schema: workerHealthSchema,
    signal,
    acceptStatuses: HEALTH_STATUSES,
  });
