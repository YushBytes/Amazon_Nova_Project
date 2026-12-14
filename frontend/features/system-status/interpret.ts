import type { ApiError } from "@/lib/api/client";
import type { Liveness, Readiness, WorkerHealth } from "@/lib/api/health";
import type { Tone } from "@/components/ui/tone";

export type Outcome<T> = { ok: true; status: number; data: T } | { ok: false; error: ApiError };

export interface HealthSnapshot {
  live: Outcome<Liveness>;
  ready: Outcome<Readiness>;
  worker: Outcome<WorkerHealth>;
  checkedAt: Date;
}

export interface CheckRow {
  name: string;
  source: string;
  tone: Tone;
  label: string;
  detail: string;
}

export interface Summary {
  tone: Tone;
  title: string;
  description: string;
}

/** Job states in pipeline order (backend/job_state.py). */
export const JOB_STATE_ORDER = [
  "uploaded",
  "queued",
  "extracting",
  "analyzing",
  "completed",
  "failed",
] as const;

function failedRow(name: string, source: string, error: ApiError): CheckRow {
  switch (error.kind) {
    case "network":
    case "timeout":
      return { name, source, tone: "danger", label: "Unreachable", detail: error.message };
    case "invalid-response":
      return { name, source, tone: "warning", label: "Unexpected response", detail: error.message };
    case "http":
      return {
        name,
        source,
        tone: "danger",
        label: `Error ${error.status ?? ""}`.trim(),
        detail: error.message,
      };
    case "aborted":
      return { name, source, tone: "neutral", label: "Cancelled", detail: error.message };
  }
}

export function liveRow(outcome: Outcome<Liveness>): CheckRow {
  const name = "API process";
  const source = "/health/live";
  if (!outcome.ok) return failedRow(name, source, outcome.error);
  return {
    name,
    source,
    tone: "success",
    label: "Responding",
    detail: `Execution mode: ${outcome.data.mode}`,
  };
}

export function readyRow(outcome: Outcome<Readiness>): CheckRow {
  const name = "Readiness";
  const source = "/health/ready";
  if (!outcome.ok) return failedRow(name, source, outcome.error);
  const checks = outcome.data.checks;
  if (outcome.data.status === "ready") {
    return {
      name,
      source,
      tone: "success",
      label: "Ready",
      detail:
        checks.map((check) => `${check.name}: ${check.detail}`).join(" · ") || "No checks reported",
    };
  }
  const failing = checks.filter((check) => !check.ok);
  return {
    name,
    source,
    tone: "danger",
    label: "Not ready",
    detail:
      failing.map((check) => `${check.name}: ${check.detail}`).join(" · ") ||
      "The backend reported it is not ready",
  };
}

export function workerRow(outcome: Outcome<WorkerHealth>): CheckRow {
  const name = "Job queue";
  const source = "/health/worker";
  if (!outcome.ok) return failedRow(name, source, outcome.error);
  const data = outcome.data;
  if (data.status === "unknown") {
    return {
      name,
      source,
      tone: "warning",
      label: "Unknown",
      detail: `The backend reported: ${data.detail}`,
    };
  }
  const jobs = (n: number) => `${n} job${n === 1 ? "" : "s"}`;
  if (data.status === "degraded") {
    return {
      name,
      source,
      tone: "warning",
      label: "Degraded",
      detail: `${jobs(data.abandoned)} abandoned (lease lapsed) · ${data.active} active`,
    };
  }
  return {
    name,
    source,
    tone: "success",
    label: "Healthy",
    detail: `${data.active} active · 0 abandoned`,
  };
}

export function rowsFor(snapshot: HealthSnapshot): CheckRow[] {
  return [liveRow(snapshot.live), readyRow(snapshot.ready), workerRow(snapshot.worker)];
}

export function summarize(snapshot: HealthSnapshot): Summary {
  const unreachable =
    !snapshot.live.ok &&
    (snapshot.live.error.kind === "network" || snapshot.live.error.kind === "timeout");
  if (unreachable) {
    return {
      tone: "danger",
      title: "Backend unreachable",
      description:
        "The NovaFlow API did not respond. Check that it is running and that its CORS settings allow this site.",
    };
  }
  const rows = rowsFor(snapshot);
  if (rows.some((row) => row.tone === "danger")) {
    return {
      tone: "danger",
      title: "Backend needs attention",
      description: "At least one check failed. Details are below.",
    };
  }
  if (rows.some((row) => row.tone === "warning" || row.tone === "neutral")) {
    return {
      tone: "warning",
      title: "Backend reachable, degraded",
      description: "The API responds, but not every check passes.",
    };
  }
  return {
    tone: "success",
    title: "All reported checks pass",
    description: "The API, its configuration and MongoDB respond, and no job has been abandoned.",
  };
}

/** Queue counts in pipeline order, followed by any state this UI does not know yet. */
export function queueCounts(snapshot: HealthSnapshot): Array<[string, number]> | null {
  if (!snapshot.worker.ok || snapshot.worker.data.status === "unknown") return null;
  const counts = snapshot.worker.data.counts;
  const known = JOB_STATE_ORDER.map((state): [string, number] => [state, counts[state] ?? 0]);
  const extra = Object.entries(counts).filter(
    ([state]) => !(JOB_STATE_ORDER as readonly string[]).includes(state),
  );
  return [...known, ...extra];
}
