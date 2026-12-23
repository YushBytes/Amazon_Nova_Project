import { ApiError } from "@/lib/api/client";
import type { Liveness, Readiness, WorkerHealth } from "@/lib/api/health";
import {
  liveRow,
  queueCounts,
  readyRow,
  summarize,
  workerRow,
  type HealthSnapshot,
  type Outcome,
} from "./interpret";

const ok = <T>(data: T, status = 200): Outcome<T> => ({ ok: true, status, data });
const fail = <T>(kind: ApiError["kind"], status?: number): Outcome<T> => ({
  ok: false,
  error: new ApiError(kind, `failed: ${kind}`, status),
});

const LIVE: Liveness = { status: "alive", mode: "worker" };
const READY: Readiness = {
  status: "ready",
  checks: [
    { name: "configuration", ok: true, detail: "validated at startup" },
    { name: "mongodb", ok: true, detail: "ok" },
  ],
};
const WORKER_OK: WorkerHealth = {
  status: "ok",
  execution_mode: "worker",
  counts: { queued: 2, completed: 5 },
  active: 1,
  abandoned: 0,
  note: "Inferred from the job queue; the worker process is not contacted.",
};

function snapshot(overrides: Partial<HealthSnapshot> = {}): HealthSnapshot {
  return {
    live: ok(LIVE),
    ready: ok(READY),
    worker: ok(WORKER_OK),
    checkedAt: new Date(0),
    ...overrides,
  };
}

describe("rows", () => {
  it("describes a healthy backend", () => {
    expect(liveRow(ok(LIVE))).toMatchObject({ tone: "success", label: "Responding" });
    // Raw dependency names and details never reach the UI.
    expect(readyRow(ok(READY)).detail).not.toMatch(/mongodb|validated/i);
    expect(readyRow(ok(READY))).toMatchObject({
      tone: "success",
      label: "Ready",
      detail: "Settings: ok · Database: ok",
    });
    expect(workerRow(ok(WORKER_OK))).toMatchObject({ tone: "success", label: "Healthy" });
  });

  it("names the failing readiness checks", () => {
    const notReady: Readiness = {
      status: "not_ready",
      checks: [
        { name: "configuration", ok: true, detail: "validated at startup" },
        { name: "mongodb", ok: false, detail: "timed out" },
      ],
    };
    expect(readyRow(ok(notReady, 503))).toMatchObject({
      tone: "danger",
      label: "Not ready",
      detail: "Database: not ready",
    });
  });

  it("reports abandoned jobs as degraded, with the count", () => {
    const degraded: WorkerHealth = { ...WORKER_OK, status: "degraded", abandoned: 3 };
    expect(workerRow(ok(degraded, 503))).toMatchObject({
      tone: "warning",
      label: "Degraded",
      detail: "3 jobs stalled · 1 active",
    });
    expect(workerRow(ok({ ...degraded, abandoned: 1 }, 503)).detail).toMatch(/^1 job stalled/);
  });

  it("reports an unreadable job store as unknown, not healthy", () => {
    const unknown: WorkerHealth = { status: "unknown", detail: "job store unreachable" };
    expect(workerRow(ok(unknown, 503))).toMatchObject({ tone: "warning", label: "Unknown" });
  });

  it.each([
    ["network", "danger", "Unreachable"],
    ["timeout", "danger", "Unreachable"],
    ["invalid-response", "warning", "Unexpected response"],
    ["aborted", "neutral", "Cancelled"],
  ] as const)("maps a %s failure", (kind, tone, label) => {
    expect(liveRow(fail(kind))).toMatchObject({ tone, label });
  });

  it("includes the status code for an http failure", () => {
    expect(liveRow(fail("http", 500))).toMatchObject({ tone: "danger", label: "Error 500" });
  });
});

describe("summarize", () => {
  it("claims success only when every check passes", () => {
    expect(summarize(snapshot())).toMatchObject({
      tone: "success",
      title: "All reported checks pass",
    });
  });

  it("says the backend is unreachable when liveness gets no response", () => {
    const s = snapshot({ live: fail("network"), ready: fail("network"), worker: fail("network") });
    expect(summarize(s)).toMatchObject({ tone: "danger", title: "Service unreachable" });
  });

  it("escalates a failed check over a degraded one", () => {
    const s = snapshot({
      ready: ok(
        { status: "not_ready", checks: [{ name: "mongodb", ok: false, detail: "x" }] },
        503,
      ),
      worker: ok({ ...WORKER_OK, status: "degraded", abandoned: 1 }, 503),
    });
    expect(summarize(s).tone).toBe("danger");
  });

  it("treats a degraded queue as reachable but degraded", () => {
    const s = snapshot({ worker: ok({ ...WORKER_OK, status: "degraded", abandoned: 2 }, 503) });
    expect(summarize(s)).toMatchObject({ tone: "warning", title: "Service reachable, degraded" });
  });
});

describe("queueCounts", () => {
  it("lists every known state in pipeline order, defaulting absent ones to 0", () => {
    expect(queueCounts(snapshot())).toEqual([
      ["Uploaded", 0],
      ["Queued", 2],
      ["Preparing", 0],
      ["Analysing", 0],
      ["Completed", 5],
      ["Failed", 0],
      ["Cancelled", 0],
    ]);
  });

  it("keeps a state this UI does not know rather than dropping it", () => {
    const s = snapshot({ worker: ok({ ...WORKER_OK, counts: { paused: 4 } }) });
    expect(queueCounts(s)?.at(-1)).toEqual(["Paused", 4]);
  });

  it("returns nothing when there are no counts to show", () => {
    expect(queueCounts(snapshot({ worker: fail("network") }))).toBeNull();
    expect(
      queueCounts(
        snapshot({ worker: ok({ status: "unknown", detail: "x" } as WorkerHealth, 503) }),
      ),
    ).toBeNull();
  });
});
