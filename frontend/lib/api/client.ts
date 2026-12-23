import { apiBaseUrl, apiUrl } from "@/lib/config/env";
import { getCsrfToken } from "./csrf";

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
  /** Stable machine-readable reason from the backend ({detail, code}), if any. */
  readonly code: string | undefined;
  /** The backend's user-facing sentence. Never exception text: the API only
   * sends prose it wrote for people. Absent for validation (422) responses. */
  readonly detail: string | undefined;
  /** For 409 project conflicts: the revision the server holds now. */
  readonly currentRevision: number | undefined;

  constructor(
    kind: ApiErrorKind,
    message: string,
    status?: number,
    extra: { code?: string; detail?: string; currentRevision?: number } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.code = extra.code;
    this.detail = extra.detail;
    this.currentRevision = extra.currentRevision;
  }
}

export const DEFAULT_TIMEOUT_MS = 8000;

type Schema<T> = { safeParse(data: unknown): { success: true; data: T } | { success: false } };

export interface RequestOptions<T> {
  /** Runtime contract for the body (a Zod schema). A mismatch is an error, never a guess. */
  schema: Schema<T>;
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  /** Sent as JSON, or as multipart when it is FormData (the browser sets the boundary). */
  body?: unknown;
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

/** Kept for the health endpoints: a GET with the same options. */
export type GetJsonOptions<T> = Omit<RequestOptions<T>, "method" | "body">;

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

async function errorFromResponse(response: Response): Promise<ApiError> {
  let code: string | undefined;
  let detail: string | undefined;
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object") {
      const record = body as Record<string, unknown>;
      if (typeof record.code === "string") code = record.code;
      // 422 bodies carry a list of field errors; only a plain sentence is shown.
      if (typeof record.detail === "string") detail = record.detail;
      if (response.status === 422 && !code) code = "validation_error";
    }
  } catch {
    // A non-JSON error body (a proxy page) says nothing we can show.
  }
  const revision = Number(response.headers.get("X-Current-Revision"));
  return new ApiError(
    "http",
    `The backend answered with status ${response.status}.`,
    response.status,
    {
      code,
      detail,
      currentRevision: Number.isInteger(revision) && revision > 0 ? revision : undefined,
    },
  );
}

async function send(
  path: string,
  {
    method = "GET",
    body,
    signal,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    baseUrl = apiBaseUrl,
  }: {
    method?: string;
    body?: unknown;
    signal?: AbortSignal;
    timeoutMs?: number;
    baseUrl?: string;
  },
): Promise<Response> {
  const timeout = AbortSignal.timeout(timeoutMs);
  const combined = signal ? anySignal([signal, timeout]) : timeout;
  const headers: Record<string, string> = { Accept: "application/json" };
  const multipart = typeof FormData !== "undefined" && body instanceof FormData;
  if (body !== undefined && !multipart) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    // Session-bound CSRF token, held in memory only (never storage or URLs).
    const csrf = getCsrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  try {
    return await fetch(apiUrl(path, baseUrl), {
      method,
      headers,
      body: body === undefined ? undefined : multipart ? body : JSON.stringify(body),
      signal: combined,
      cache: "no-store",
      // The session is an HttpOnly cookie on the API origin; JavaScript never
      // sees it, the browser attaches it.
      credentials: "include",
    });
  } catch {
    if (signal?.aborted) throw new ApiError("aborted", "The request was cancelled.");
    if (timeout.aborted) throw new ApiError("timeout", "The backend did not respond in time.");
    throw new ApiError("network", "The backend could not be reached.");
  }
}

/**
 * Call the NovaFlow backend and validate the JSON answer.
 *
 * Never retries by itself: only reads are safe to repeat, and the caller (or
 * the query cache, for GETs only) decides. Errors never include the request
 * URL: media URLs carry a token in their query string (CLAUDE.md §5).
 */
export async function request<T>(
  path: string,
  options: RequestOptions<T>,
): Promise<JsonResponse<T>> {
  const { schema, acceptStatuses } = options;
  const response = await send(path, options);
  const accepted = acceptStatuses ? acceptStatuses.includes(response.status) : response.ok;
  if (!accepted) throw await errorFromResponse(response);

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

/** A request whose success has no body (204). */
export async function requestNoContent(
  path: string,
  options: { method: "POST" | "DELETE"; signal?: AbortSignal; baseUrl?: string },
): Promise<void> {
  const response = await send(path, options);
  if (!response.ok) throw await errorFromResponse(response);
}

export function getJson<T>(path: string, options: GetJsonOptions<T>): Promise<JsonResponse<T>> {
  return request(path, { ...options, method: "GET" });
}

/** The words to show a person for a failed request. Never raw exception text. */
export function describeError(
  error: unknown,
  fallback = "Something went wrong. Try again.",
): string {
  if (!(error instanceof ApiError)) return fallback;
  if (error.kind === "network")
    return "NovaFlow's server could not be reached. Check that it is running and try again.";
  if (error.kind === "timeout") return "The server took too long to answer. Try again.";
  if (error.kind === "invalid-response")
    return "The server sent an answer this page does not understand.";
  if (error.status === 429)
    return error.detail ?? "Too many attempts. Wait a minute and try again.";
  if (error.status === 422)
    return "Some of the details were not accepted. Check the highlighted fields.";
  return error.detail ?? fallback;
}
