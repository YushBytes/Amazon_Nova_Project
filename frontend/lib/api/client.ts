import { apiBaseUrl } from "@/lib/config/env";

/**
 * Why a request failed, in terms the UI can act on:
 * - `network`: no response at all (backend down, DNS, CORS refusal)
 * - `timeout`: no response within the time limit
 * - `aborted`: the caller cancelled (e.g. the component unmounted)
 * - `http`: a response with a status the caller did not accept
 * - `invalid-response`: a response whose body is not the expected shape
 */
export type ApiErrorKind = "network" | "timeout" | "aborted" | "http" | "invalid-response";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | undefined;

  constructor(kind: ApiErrorKind, message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
  }
}

export const DEFAULT_TIMEOUT_MS = 8000;

export interface GetJsonOptions<T> {
  /** Runtime contract for the body (a Zod schema). A mismatch is an error, never a guess. */
  schema: { safeParse(data: unknown): { success: true; data: T } | { success: false } };
  /** Cancels the request; the caller owns it (abort on unmount). */
  signal?: AbortSignal;
  timeoutMs?: number;
  /**
   * Statuses whose body is a valid answer. Defaults to 2xx only. Health
   * endpoints answer 503 with a meaningful body, so they pass [200, 503].
   */
  acceptStatuses?: readonly number[];
  baseUrl?: string;
}

/**
 * `AbortSignal.any` exists only from Chrome 116 / Safari 17.4, but Next.js 16
 * supports Chrome 111 / Safari 16.4, so fall back to combining by hand.
 */
function anySignal(signals: AbortSignal[]): AbortSignal {
  if (typeof AbortSignal.any === "function") return AbortSignal.any(signals);
  const controller = new AbortController();
  for (const signal of signals) {
    if (signal.aborted) {
      controller.abort(signal.reason);
      break;
    }
    signal.addEventListener("abort", () => controller.abort(signal.reason), { once: true });
  }
  return controller.signal;
}

export interface JsonResponse<T> {
  status: number;
  data: T;
}

/**
 * GET a JSON resource from the NovaFlow backend.
 *
 * GET-only on purpose: a GET is safe to retry, so callers may offer a Retry
 * action. Non-idempotent requests (uploads, analysis starts) are never retried
 * automatically - see docs/FRONTEND_MIGRATION.md §3.
 *
 * Errors never include the request URL: future media URLs carry a token in
 * their query string (CLAUDE.md §5), so URLs stay out of messages and logs.
 */
export async function getJson<T>(
  path: string,
  options: GetJsonOptions<T>,
): Promise<JsonResponse<T>> {
  const {
    schema,
    signal,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    acceptStatuses,
    baseUrl = apiBaseUrl,
  } = options;
  const timeout = AbortSignal.timeout(timeoutMs);
  const combined = signal ? anySignal([signal, timeout]) : timeout;

  let response: Response;
  try {
    response = await fetch(new URL(path, baseUrl), {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: combined,
      cache: "no-store",
    });
  } catch {
    if (signal?.aborted) throw new ApiError("aborted", "The request was cancelled.");
    if (timeout.aborted) throw new ApiError("timeout", "The backend did not respond in time.");
    throw new ApiError("network", "The backend could not be reached.");
  }

  const accepted = acceptStatuses ? acceptStatuses.includes(response.status) : response.ok;
  if (!accepted) {
    throw new ApiError(
      "http",
      `The backend answered with status ${response.status}.`,
      response.status,
    );
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new ApiError(
      "invalid-response",
      "The backend sent a response that is not JSON.",
      response.status,
    );
  }

  const parsed = schema.safeParse(body);
  if (!parsed.success) {
    throw new ApiError(
      "invalid-response",
      "The backend sent a response in an unexpected format.",
      response.status,
    );
  }
  return { status: response.status, data: parsed.data };
}
