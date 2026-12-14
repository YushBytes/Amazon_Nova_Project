"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api/client";
import { getLiveness, getReadiness, getWorkerHealth } from "@/lib/api/health";
import type { HealthSnapshot, Outcome } from "./interpret";

async function settle<T>(promise: Promise<{ status: number; data: T }>): Promise<Outcome<T>> {
  try {
    const { status, data } = await promise;
    return { ok: true, status, data };
  } catch (error) {
    if (error instanceof ApiError) return { ok: false, error };
    return {
      ok: false,
      error: new ApiError("invalid-response", "The response could not be read."),
    };
  }
}

async function readSnapshot(signal: AbortSignal): Promise<HealthSnapshot> {
  const [live, ready, worker] = await Promise.all([
    settle(getLiveness(signal)),
    settle(getReadiness(signal)),
    settle(getWorkerHealth(signal)),
  ]);
  return { live, ready, worker, checkedAt: new Date() };
}

/**
 * Reads the three health endpoints in parallel. No polling: a check runs on
 * mount and when the user asks. Each check cancels the previous one, and
 * unmounting cancels whatever is in flight.
 */
export function useSystemHealth() {
  const [snapshot, setSnapshot] = useState<HealthSnapshot | null>(null);
  // Starts true: the mount effect begins a check without a synchronous setState.
  const [refreshing, setRefreshing] = useState(true);
  const controller = useRef<AbortController | null>(null);

  // Starts a check; results arrive in a promise callback, never synchronously.
  const start = useCallback(() => {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    void readSnapshot(current.signal).then((next) => {
      if (current.signal.aborted) return; // superseded or unmounted: drop the result
      setSnapshot(next);
      setRefreshing(false);
    });
  }, []);

  useEffect(() => {
    start();
    return () => controller.current?.abort();
  }, [start]);

  /** For the "Check again" button: an explicit user action, so retrying a GET is safe. */
  const refresh = useCallback(() => {
    setRefreshing(true);
    start();
  }, [start]);

  return { snapshot, refreshing, refresh };
}
