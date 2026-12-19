import * as z from "@/lib/zod";
import type * as Api from "./schema";
import type { Equals, Expect } from "./contract";
import { request } from "./client";

// Contracts for /evaluations (backend/evaluation_routes.py).

const opt = <T extends z.ZodMiniType>(schema: T) => z.optional(z.nullable(schema));
const n = z.int().check(z.nonnegative());

const summaryFields = {
  tp: n,
  fp: n,
  fn: n,
  precision: opt(z.number()),
  recall: opt(z.number()),
  f1: opt(z.number()),
  precision_n: n,
  recall_n: n,
  precision_ci95: opt(z.array(z.number())),
  recall_ci95: opt(z.array(z.number())),
};
const metricSummary = z.object(summaryFields);

const miss = z.object({
  timestamp: z.number(),
  category: opt(z.string()),
  box: opt(z.array(z.number())),
});

export const evaluationSummarySchema = z.object({
  run_id: z.string(),
  dataset_version: z.string(),
  split: z.string(),
  provider: z.string(),
  is_test_provider: z.boolean(),
  model_id: opt(z.string()),
  sampling_profile: z.string(),
  clips: n,
  frames: n,
  precision: opt(z.number()),
  recall: opt(z.number()),
  f1: opt(z.number()),
  started_at: z.string(),
});

export const evaluationListSchema = z.object({ items: z.array(evaluationSummarySchema) });

export const evaluationRunSchema = z.object({
  run_id: z.string(),
  dataset_version: z.string(),
  dataset_sha256: z.string(),
  split: z.string(),
  matcher_version: z.string(),
  iou_threshold: z.number(),
  provider: z.string(),
  is_test_provider: z.boolean(),
  model_id: opt(z.string()),
  prompt_version: opt(z.string()),
  sampling_profile: z.string(),
  clips: n,
  frames: n,
  failed_frames: n,
  metrics: z.object({
    ...summaryFields,
    events: n,
    events_detected: n,
    events_unsampled: n,
    event_recall: opt(z.number()),
    event_recall_ci95: opt(z.array(z.number())),
    unlocalized: n,
    per_category: z.record(z.string(), metricSummary),
  }),
  per_clip: z.array(
    z.object({
      clip: z.string(),
      frames: n,
      objects: n,
      tp: n,
      fp: n,
      fn: n,
      unlocalized: n,
      events_detected: n,
      events_unsampled: z.array(z.int()),
      false_positives: z.array(miss),
      false_negatives: z.array(miss),
    }),
  ),
  latency: z.object({ mean_seconds: opt(z.number()), p95_seconds: opt(z.number()) }),
  usage: z.object({
    provider_calls: n,
    input_tokens: opt(z.int()),
    output_tokens: opt(z.int()),
  }),
  limitations: z.string(),
  started_at: z.string(),
  finished_at: z.string(),
});

export type EvaluationSummary = z.infer<typeof evaluationSummarySchema>;
export type EvaluationRun = z.infer<typeof evaluationRunSchema>;
export type EvaluationList = z.infer<typeof evaluationListSchema>;

export type _Checks = [
  Expect<Equals<EvaluationList, Api.EvaluationList>>,
  Expect<Equals<EvaluationRun, Api.EvaluationRun>>,
];

export const listEvaluations = (signal?: AbortSignal) =>
  request("/evaluations", { schema: evaluationListSchema, signal }).then((r) => r.data);

export const getEvaluation = (runId: string, signal?: AbortSignal) =>
  request(`/evaluations/${encodeURIComponent(runId)}`, {
    schema: evaluationRunSchema,
    signal,
  }).then((r) => r.data);
