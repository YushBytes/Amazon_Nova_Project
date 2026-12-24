import * as z from "@/lib/zod";
import { SAME_ORIGIN, uploadOrigin } from "@/lib/config/env";
import type * as Api from "./schema";
import type { Equals, Expect } from "./contract";
import { ApiError, request } from "./client";

// Contracts for the upgrade Phase 3 video routes (backend/video_routes.py).
// Each schema is proven equal to the type generated from the backend's
// Pydantic model (see _Checks), and every response is validated at runtime.

const opt = <T extends z.ZodMiniType>(schema: T) => z.optional(z.nullable(schema));
const count = z.int().check(z.nonnegative());

export const uploadViewSchema = z.object({
  state: z.enum(["pending", "finalizing", "complete", "cancelled", "expired", "failed"]),
  expires_at: opt(z.string()),
  reason: opt(z.string()),
});

export const mediaViewSchema = z.object({
  duration_seconds: z.number(),
  width: z.int(),
  height: z.int(),
  frame_rate: opt(z.number()),
  codec: opt(z.string()),
  rotation: z.optional(z.int()),
  has_audio: z.optional(z.boolean()),
});

export const jobViewSchema = z.object({
  state: z.enum([
    "uploaded",
    "queued",
    "extracting",
    "analyzing",
    "completed",
    "failed",
    "cancelled",
  ]),
  stage: z.string(),
  is_terminal: z.boolean(),
  is_active: z.boolean(),
  attempt: count,
  max_attempts: count,
  recovered_count: count,
  frames_extracted: opt(count),
  frames_audited: opt(count),
  frames_failed: opt(count),
  frames_reused: opt(count),
  frames_truncated: opt(z.boolean()),
  error_summary: opt(z.string()),
  failed_stage: opt(z.string()),
  cancel_requested: z.optional(z.boolean()),
  started_at: opt(z.string()),
  completed_at: opt(z.string()),
  retry_available: z.boolean(),
});

export const costViewSchema = z.object({
  basis: z.enum(["operator_prices", "local", "unknown"]),
  estimated_usd: opt(z.number()),
});

export const usageViewSchema = z.object({
  provider_calls: count,
  calls_without_usage: count,
  input_tokens: opt(count),
  output_tokens: opt(count),
  reused_frames: count,
  cost: costViewSchema,
});

const ruleKind = z.enum(["prohibited_visual", "required_visual", "media", "audio_content"]);

export const resultPolicySchema = z.object({
  policy_id: z.string(),
  version: z.int(),
  name: z.string(),
  content_sha256: z.string(),
  rules: z.array(
    z.object({
      rule_id: z.string(),
      kind: ruleKind,
      title: z.string(),
      category: z.string(),
      severity: z.enum(["high", "medium", "low"]),
      check: opt(z.string()),
      value: opt(z.union([z.number(), z.string()])),
      phrases: opt(z.array(z.string())),
      phrase_mode: opt(z.enum(["prohibited", "required"])),
      allowed_phrases: opt(z.array(z.string())),
    }),
  ),
  rule_checks: z.array(
    z.object({
      rule_id: z.string(),
      kind: ruleKind,
      status: z.enum([
        "findings",
        "no_findings",
        "observed",
        "not_observed",
        "passed",
        "failed",
        "not_checked",
        "incomplete",
      ]),
      detail: z.string(),
      checked_by: opt(z.enum(["recognised_text", "model"])),
      first_heard: opt(z.number()),
      text_matches: z.optional(
        z.array(
          z.object({
            phrase: z.string(),
            text: z.string(),
            first_seen: opt(z.number()),
            last_seen: opt(z.number()),
            frame_number: opt(z.int()),
          }),
        ),
      ),
      evidence: z.optional(
        z.array(
          z.object({
            document_id: z.string(),
            filename: z.string(),
            version: count,
            page: z.int(),
            start: count,
            end: count,
            text: z.string(),
            score: opt(z.number()),
            excerpt: opt(z.string()),
          }),
        ),
      ),
    }),
  ),
  guidance_unavailable: z.optional(z.boolean()),
});

export const resultViewSchema = z.object({
  attempt: count,
  published_at: opt(z.string()),
  provider: z.string(),
  is_test_provider: z.boolean(),
  model_id: opt(z.string()),
  prompt_version: opt(z.string()),
  policy_version: opt(z.string()),
  frames_analyzed: count,
  frames_reused: count,
  frames_truncated: z.boolean(),
  sample_fps: opt(count),
  detections: count,
  usage: opt(usageViewSchema),
  policy: opt(resultPolicySchema),
  sampling: opt(
    z.object({
      profile: z.enum(["fixed", "adaptive"]),
      fixed: count,
      scene: count,
      text: z.optional(count),
      text_probe: opt(z.object({ fps: count, complete: z.boolean() })),
      max_gap_seconds: z.number(),
      samples: z.optional(
        z.array(z.object({ timestamp: z.number(), reason: z.enum(["fixed", "scene", "text"]) })),
      ),
    }),
  ),
  audio: opt(
    z.object({
      silent_segments: z.array(z.array(z.number())),
      silent_seconds: z.number(),
      audible_seconds: z.number(),
      method: z.string(),
    }),
  ),
  // ADR 0020: local English transcription and on-screen text recognition.
  transcript: opt(
    z.object({
      status: z.enum(["transcribed", "no_audio", "disabled", "failed"]),
      model: opt(z.string()),
      language: opt(z.string()),
      segments: z.optional(
        z.array(
          z.object({
            start: z.number(),
            end: z.number(),
            text: z.string(),
            avg_logprob: opt(z.number()),
            no_speech_prob: opt(z.number()),
          }),
        ),
      ),
      truncated: z.optional(z.boolean()),
    }),
  ),
  on_screen_text: opt(
    z.object({
      engine: z.string(),
      frames_read: count,
      frames_failed: count,
      items: z.optional(
        z.array(
          z.object({
            text: z.string(),
            first_seen: z.number(),
            last_seen: z.number(),
            frames: count,
            confidence: opt(z.number()),
            box: opt(z.array(z.number())),
            frame_number: opt(z.int()),
          }),
        ),
      ),
      truncated: z.optional(z.boolean()),
    }),
  ),
});

export const videoSchema = z.object({
  video_id: z.string(),
  project_id: opt(z.string()),
  original_filename: opt(z.string()),
  content_type: opt(z.string()),
  size_bytes: opt(count),
  created_at: z.string(),
  updated_at: z.string(),
  upload: uploadViewSchema,
  media: opt(mediaViewSchema),
  job: jobViewSchema,
  result: opt(resultViewSchema),
  playback_url: opt(z.string()),
  playback_source: z.optional(z.enum(["original", "derivative", "failed"])),
  playback_note: opt(z.string()),
  thumbnail_url: opt(z.string()),
});

export const videoPageSchema = z.object({
  items: z.array(videoSchema),
  next_cursor: opt(z.string()),
});

export const uploadGrantSchema = z.object({
  url: z.string(),
  fields: z.record(z.string(), z.string()),
  expires_at: z.string(),
  max_bytes: count,
});

export const uploadStartedSchema = z.object({ video: videoSchema, upload: uploadGrantSchema });

export const uploadCompletedSchema = z.object({
  video: videoSchema,
  analysis_started: z.boolean(),
  analysis_error: opt(z.string()),
  analysis_error_code: opt(z.string()),
});

export const findingSchema = z.object({
  finding_id: z.string(),
  frame_number: count,
  detection_index: count,
  timestamp: z.number(),
  category: z.string(),
  category_key: z.string(),
  description: z.string(),
  severity: opt(z.enum(["high", "medium", "low"])),
  model_confidence: opt(z.number()),
  bounding_box: opt(z.array(z.number())),
  rule_id: opt(z.string()),
  second_look: opt(z.object({ read: z.string() })),
  frame_width: opt(z.int()),
  frame_height: opt(z.int()),
  frame_url: opt(z.string()),
});

export const findingPageSchema = z.object({
  video_id: z.string(),
  published: z.boolean(),
  attempt: opt(count),
  provider: opt(z.string()),
  is_test_provider: z.optional(z.boolean()),
  items: z.array(findingSchema),
  next_cursor: opt(z.int()),
  frames_in_page: z.optional(count),
});

const issueSchema = z.object({
  issue_id: z.string(),
  source: z.enum(["visual", "missing", "file", "audio", "text"]),
  title: z.string(),
  rule_id: opt(z.string()),
  rule_title: opt(z.string()),
  category_key: opt(z.string()),
  start: opt(z.number()),
  end: opt(z.number()),
  time_label: z.string(),
  severity: opt(z.enum(["high", "medium", "low"])),
  observed: z.string(),
  why_it_matters: z.string(),
  certainty: z.enum([
    "text_confirmed",
    "close_up_confirmed",
    "text_not_found",
    "needs_confirmation",
    "allowed_name_read",
    "measured",
    "transcript",
  ]),
  certainty_basis: z.string(),
  recommended_action: z.string(),
  severity_source: z.optional(z.enum(["rule", "model"])),
  where: opt(z.string()),
  seen_in: opt(z.string()),
  observed_by: z.optional(z.enum(["model", "text_recognition", "check"])),
  suggested_correction: opt(
    z.object({
      bounding_box: z.array(z.number()),
      start_seconds: z.number(),
      end_seconds: z.number(),
      motion: z.enum(["static", "tracked"]),
    }),
  ),
  needs_review: z.boolean(),
  evidence: opt(
    z.object({
      frame_number: z.int(),
      detection_index: opt(z.int()),
      timestamp: z.number(),
      bounding_box: opt(z.array(z.number())),
    }),
  ),
  findings: z.optional(
    z.array(z.object({ frame_number: z.int(), detection_index: z.int(), timestamp: z.number() })),
  ),
  correction: opt(
    z.object({
      remediation_id: z.string(),
      state: z.string(),
      stage: z.string(),
      is_compliance_claim: z.boolean(),
    }),
  ),
  frame_url: opt(z.string()),
});

export const issueListSchema = z.object({
  video_id: z.string(),
  published: z.boolean(),
  attempt: opt(z.int()),
  is_test_provider: z.optional(z.boolean()),
  issues: z.optional(z.array(issueSchema)),
  set_aside: z.optional(z.array(issueSchema)),
  counts: z.optional(z.object({ high: count, medium: count, low: count })),
  finding_count: z.optional(count),
});

export type Issue = z.infer<typeof issueSchema>;
export type IssueList = z.infer<typeof issueListSchema>;

export type Video = z.infer<typeof videoSchema>;
export type VideoPage = z.infer<typeof videoPageSchema>;
export type JobView = z.infer<typeof jobViewSchema>;
export type ResultView = z.infer<typeof resultViewSchema>;
export type UploadGrant = z.infer<typeof uploadGrantSchema>;
export type UploadStarted = z.infer<typeof uploadStartedSchema>;
export type UploadCompleted = z.infer<typeof uploadCompletedSchema>;
export type Finding = z.infer<typeof findingSchema>;
export type ResultPolicy = z.infer<typeof resultPolicySchema>;
export type FindingPage = z.infer<typeof findingPageSchema>;
export type JobState = JobView["state"];

export type _Checks = [
  Expect<Equals<Video, Api.VideoView>>,
  Expect<Equals<VideoPage, Api.VideoPage>>,
  Expect<Equals<UploadStarted, Api.UploadStarted>>,
  Expect<Equals<UploadCompleted, Api.UploadCompleted>>,
  Expect<Equals<FindingPage, Api.FindingPage>>,
  Expect<Equals<IssueList, Api.IssueList>>,
];

/** Mirrors the server's defaults; the server enforces its own, authoritative values. */
export const VIDEO_LIMITS = {
  extensions: ["mp4", "mov", "webm", "mkv", "avi"],
  pageSize: 24,
} as const;

const enc = encodeURIComponent;

export function listProjectVideos(projectId: string, cursor: string | null, signal?: AbortSignal) {
  const query = new URLSearchParams({ limit: String(VIDEO_LIMITS.pageSize) });
  if (cursor) query.set("cursor", cursor);
  return request(`/projects/${enc(projectId)}/videos?${query}`, {
    schema: videoPageSchema,
    signal,
  }).then((r) => r.data);
}

export function listUnassignedVideos(signal?: AbortSignal) {
  return request("/videos/unassigned?limit=10", { schema: videoPageSchema, signal }).then(
    (r) => r.data,
  );
}

export const getVideo = (videoId: string, signal?: AbortSignal) =>
  request(`/videos/${enc(videoId)}`, { schema: videoSchema, signal }).then((r) => r.data);

export const startUpload = (projectId: string, body: Api.UploadStart, signal?: AbortSignal) =>
  request(`/projects/${enc(projectId)}/videos`, {
    schema: uploadStartedSchema,
    method: "POST",
    body,
    signal,
  }).then((r) => r.data);

export const completeUpload = (videoId: string, startAnalysis: boolean) =>
  request(`/videos/${enc(videoId)}/upload/complete`, {
    schema: uploadCompletedSchema,
    method: "POST",
    body: { start_analysis: startAnalysis },
    // Finalization copies the object server-side; allow longer than a read.
    timeoutMs: 60_000,
  }).then((r) => r.data);

export const cancelUpload = (videoId: string) =>
  request(`/videos/${enc(videoId)}/upload`, { schema: videoSchema, method: "DELETE" }).then(
    (r) => r.data,
  );

export const assignToProject = (videoId: string, projectId: string) =>
  request(`/videos/${enc(videoId)}/project`, {
    schema: videoSchema,
    method: "POST",
    body: { project_id: projectId },
  }).then((r) => r.data);

export type AnalysisAction = "start" | "retry" | "cancel";

export function analysisAction(videoId: string, action: AnalysisAction) {
  const suffix = action === "start" ? "" : `/${action}`;
  return request(`/videos/${enc(videoId)}/analysis${suffix}`, {
    schema: videoSchema,
    method: "POST",
  }).then((r) => r.data);
}

export interface FindingFilters {
  categories: readonly string[];
  severities: readonly string[];
}

export function listIssues(videoId: string, signal?: AbortSignal) {
  return request(`/videos/${enc(videoId)}/issues`, { schema: issueListSchema, signal }).then(
    (r) => r.data,
  );
}

export function listFindings(
  videoId: string,
  filters: FindingFilters,
  cursor: number | null,
  signal?: AbortSignal,
) {
  const query = new URLSearchParams();
  for (const c of filters.categories) query.append("category", c);
  for (const s of filters.severities) query.append("severity", s);
  if (cursor !== null) query.set("cursor", String(cursor));
  const qs = query.toString();
  return request(`/videos/${enc(videoId)}/findings${qs ? `?${qs}` : ""}`, {
    schema: findingPageSchema,
    signal,
  }).then((r) => r.data);
}

/**
 * POST the file straight to storage under the presigned grant.
 *
 * XMLHttpRequest, not fetch: it is the browser API that reports UPLOAD
 * progress, so the percentage shown is bytes actually sent - never a timer.
 * The session cookie and CSRF token are not sent (storage is another origin
 * and needs neither). The URL is checked against the one configured upload
 * origin the CSP allows, so a grant can never send a file anywhere else.
 */
export function uploadToStorage(
  grant: UploadGrant,
  file: File,
  {
    onProgress,
    signal,
  }: { onProgress: (sent: number, total: number) => void; signal: AbortSignal },
): Promise<void> {
  return new Promise((resolve, reject) => {
    let target: URL;
    try {
      target = new URL(grant.url);
    } catch {
      reject(new ApiError("invalid-response", "The upload address is not valid."));
      return;
    }
    const allowed = uploadOrigin === SAME_ORIGIN ? window.location.origin : uploadOrigin;
    if (!allowed || target.origin !== allowed) {
      reject(
        new ApiError("network", "Uploads are not configured for this site.", undefined, {
          code: "upload_origin_mismatch",
        }),
      );
      return;
    }
    const form = new FormData();
    for (const [key, value] of Object.entries(grant.fields)) form.append(key, value);
    // S3 requires the file to be the last field.
    form.append("file", file);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", target.toString());
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded, event.total);
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else
        reject(
          new ApiError("http", "Storage refused the upload.", xhr.status, {
            code: "storage_refused",
          }),
        );
    };
    xhr.onerror = () => reject(new ApiError("network", "The upload connection failed."));
    xhr.onabort = () => reject(new ApiError("aborted", "The upload was cancelled."));
    if (signal.aborted) {
      reject(new ApiError("aborted", "The upload was cancelled."));
      return;
    }
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(form);
  });
}
