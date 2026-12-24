import * as z from "@/lib/zod";
import { request } from "./client";

// Contracts for /remediations/* (backend/remediation_routes.py).
//
// These routes predate the generated-types rule (they return plain dicts, so
// schema.d.ts has no model for them). The schemas below validate, at
// runtime, exactly the fields this UI reads; unknown fields are dropped.
// shortcut: no compile-time Equals check here; add response models to the
// backend routes to get one (recorded in docs/DEVELOPMENT_STATE.md).

const opt = <T extends z.ZodMiniType>(schema: T) => z.optional(z.nullable(schema));

export const REMEDIATION_STATES = [
  "proposed",
  "approved",
  "processing",
  "asset_ready",
  "reconstructing",
  "applied",
  "verifying",
  "verified",
  "rejected",
  "cancelled",
  "superseded",
  "failed",
  "verification_failed",
] as const;

export const trackSchema = z.object({
  engine: z.string(),
  anchor_t: z.number(),
  start_t: z.number(),
  end_t: z.number(),
  stopped_before: opt(z.enum(["lost", "scene_cut"])),
  stopped_after: opt(z.enum(["lost", "scene_cut"])),
  min_confidence: opt(z.number()),
  mean_confidence: opt(z.number()),
  points: z.array(z.object({ t: z.number(), box: z.array(z.number()), confidence: z.number() })),
});

export const editSchema = z.object({
  method: z.enum(["overlay", "blur", "mask"]),
  bounding_box: z.array(z.number()),
  start_seconds: opt(z.number()),
  end_seconds: opt(z.number()),
  motion: opt(z.enum(["static", "tracked"])),
  track: opt(trackSchema),
  track_covers_window: opt(z.boolean()),
});

/** Where and when the analysis suggests correcting; the person decides. */
export const suggestionSchema = z.object({
  bounding_box: z.array(z.number()),
  start_seconds: z.number(),
  end_seconds: z.number(),
  motion: z.enum(["static", "tracked"]),
});

export type Suggestion = z.infer<typeof suggestionSchema>;

export type Track = z.infer<typeof trackSchema>;

export const remediationSchema = z.object({
  remediation_id: z.string(),
  video_id: z.string(),
  frame_number: z.number(),
  detection_index: z.number(),
  state: z.enum(REMEDIATION_STATES),
  stage: z.string(),
  is_terminal: z.boolean(),
  is_active: z.boolean(),
  is_compliance_claim: z.boolean(),
  finding: opt(
    z.object({
      bounding_box: opt(z.array(z.number())),
      timestamp_seconds: opt(z.number()),
      description: opt(z.string()),
    }),
  ),
  proposal: opt(
    z.object({
      summary: opt(z.string()),
      limitations: opt(z.string()),
      confidence_gate: opt(z.string()),
      gate_explanation: opt(z.string()),
    }),
  ),
  suggested: opt(suggestionSchema),
  edit: opt(editSchema),
  edit_revision: z.number(),
  needs_asset: z.boolean(),
  execution_requested: z.optional(z.boolean()),
  has_asset: z.boolean(),
  asset_source: opt(z.string()),
  asset_generation: opt(
    z.object({ provider: z.string(), model_id: opt(z.string()), instruction: z.string() }),
  ),
  output_video_id: opt(z.string()),
  reconstruction: opt(
    z.object({ method: opt(z.string()), window_seconds: opt(z.array(z.number())) }),
  ),
  verification: opt(z.record(z.string(), z.unknown())),
  error_summary: opt(z.string()),
});

export const remediationListSchema = z.object({
  video_id: z.string(),
  remediations: z.array(remediationSchema),
});

export const previewSchema = z.object({
  method: z.string(),
  image: z.string(),
  note: z.string(),
});

export const outputSchema = z.object({
  playback_url: z.string(),
  duration_seconds: opt(z.number()),
  has_audio: opt(z.boolean()),
});

export type Remediation = z.infer<typeof remediationSchema>;
export type CorrectionMethod = "overlay" | "blur" | "mask";
export type CorrectionPreview = z.infer<typeof previewSchema>;

export interface EditBody {
  revision: number;
  method: CorrectionMethod;
  bounding_box: number[];
  start_seconds: number;
  end_seconds: number;
  motion: "static" | "tracked";
}

const enc = encodeURIComponent;

export const listRemediations = (videoId: string, signal?: AbortSignal) =>
  request(`/remediations?video_id=${enc(videoId)}`, { schema: remediationListSchema, signal }).then(
    (r) => r.data,
  );

export const proposeRemediation = (videoId: string, frameNumber: number, detectionIndex: number) =>
  request("/remediations", {
    schema: remediationSchema,
    method: "POST",
    body: { video_id: videoId, frame_number: frameNumber, detection_index: detectionIndex },
  }).then((r) => r.data);

export const editRemediation = (id: string, body: EditBody) =>
  request(`/remediations/${enc(id)}/edit`, {
    schema: remediationSchema,
    method: "PATCH",
    body,
  }).then((r) => r.data);

export const previewRemediation = (id: string, method: CorrectionMethod, box: number[]) =>
  request(`/remediations/${enc(id)}/preview`, {
    schema: previewSchema,
    method: "POST",
    body: { method, bounding_box: box },
    timeoutMs: 30_000,
  }).then((r) => r.data);

export const approveRemediation = (id: string, editRevision: number) =>
  request(`/remediations/${enc(id)}/approve`, {
    schema: remediationSchema,
    method: "POST",
    body: { edit_revision: editRevision },
  }).then((r) => r.data);

export const cancelRemediation = (id: string) =>
  request(`/remediations/${enc(id)}/cancel`, {
    schema: remediationSchema,
    method: "POST",
    body: {},
  }).then((r) => r.data);

export function uploadReplacement(id: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return request(`/remediations/${enc(id)}/asset`, {
    schema: remediationSchema,
    method: "POST",
    body: form,
    timeoutMs: 60_000,
  }).then((r) => r.data);
}

export const capabilitySchema = z.object({
  generation_available: z.boolean(),
  generation_provider: z.string(),
  generation_unavailable_reason: opt(z.string()),
});

export const remediationCapabilities = (signal?: AbortSignal) =>
  request("/remediations/capabilities", { schema: capabilitySchema, signal }).then((r) => r.data);

/** Local text-to-image (ADR 0026); minutes on a CPU, so a long timeout. */
export const generateReplacement = (id: string, instruction: string) =>
  request(`/remediations/${enc(id)}/generate`, {
    schema: remediationSchema,
    method: "POST",
    body: { instruction },
    timeoutMs: 300_000,
  }).then((r) => r.data);

export const buildCorrection = (id: string) =>
  request(`/remediations/${enc(id)}/execute`, {
    schema: remediationSchema,
    method: "POST",
    acceptStatuses: [200, 202],
  }).then((r) => r.data);

export const remediationStatus = (id: string, signal?: AbortSignal) =>
  request(`/remediations/${enc(id)}/status`, { schema: remediationSchema, signal }).then(
    (r) => r.data,
  );

export const correctionOutput = (id: string, signal?: AbortSignal) =>
  request(`/remediations/${enc(id)}/output`, { schema: outputSchema, signal }).then((r) => r.data);
