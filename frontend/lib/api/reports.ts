import * as z from "@/lib/zod";
import type * as Api from "./schema";
import type { Equals, Expect } from "./contract";
import { ApiError, request } from "./client";
import { apiBaseUrl } from "@/lib/config/env";

// Contracts for /projects/{id}/reports, /reports/*, /projects/{id}/analytics
// (backend/report_routes.py).

const opt = <T extends z.ZodMiniType>(schema: T) => z.optional(z.nullable(schema));
const n = z.int().check(z.nonnegative());
const severity = z.object({ high: n, medium: n, low: n, unreported: n });

const reportVideo = z.object({
  video_id: z.string(),
  filename: z.string(),
  status: z.string(),
  published_attempt: opt(z.int()),
  published_at: opt(z.string()),
  provider: opt(z.string()),
  is_test_provider: z.boolean(),
  model_id: opt(z.string()),
  prompt_version: opt(z.string()),
  policy_version: opt(z.string()),
  policy_name: opt(z.string()),
  duration_seconds: opt(z.number()),
  frames_analyzed: opt(z.int()),
  sampling: opt(
    z.object({
      profile: opt(z.string()),
      fixed: opt(z.int()),
      scene: opt(z.int()),
      max_gap_seconds: opt(z.number()),
    }),
  ),
  findings: n,
  findings_by_category: z.record(z.string(), z.int()),
  findings_by_severity: severity,
  rule_checks: z.array(z.object({ rule_id: z.string(), status: z.string() })),
  remediations: z.record(z.string(), z.int()),
  verified_corrections: n,
  usage: opt(
    z.object({
      provider_calls: opt(z.int()),
      input_tokens: opt(z.int()),
      output_tokens: opt(z.int()),
    }),
  ),
  cost: z.object({ basis: z.string(), estimated_usd: opt(z.number()) }),
});

export const reportSchema = z.object({
  report_id: z.string(),
  project_id: z.string(),
  generated_at: z.string(),
  content_sha256: z.string(),
  schema_version: z.string(),
  project: z.object({
    project_id: z.string(),
    name: z.string(),
    policy: opt(z.object({ policy_id: z.string(), version: z.int(), name: z.string() })),
  }),
  videos: z.array(reportVideo),
  totals: z.object({
    videos: z.optional(n),
    analysed: z.optional(n),
    findings: z.optional(n),
    provider_calls: z.optional(n),
    input_tokens: z.optional(n),
    output_tokens: z.optional(n),
    verified_corrections: z.optional(n),
    test_provider_results: z.optional(n),
    tokens_known: z.boolean(),
    estimated_cost_usd: opt(z.number()),
  }),
  findings_by_category: z.record(z.string(), z.int()),
  findings_by_severity: severity,
  truncated: z.boolean(),
  limitations: z.string(),
});

export const reportListSchema = z.object({
  items: z.array(
    z.object({
      report_id: z.string(),
      generated_at: z.string(),
      content_sha256: z.string(),
      videos: n,
      analysed: n,
      findings: n,
    }),
  ),
});

export const analyticsSchema = z.object({
  start: z.string(),
  end: z.string(),
  timezone: z.string(),
  videos_analysed: n,
  per_day: z.array(z.object({ date: z.string(), analysed: n, findings: n })),
  findings_by_category: z.record(z.string(), z.int()),
  findings_by_severity: severity,
  usage: z.object({
    provider_calls: n,
    input_tokens: opt(z.int()),
    output_tokens: opt(z.int()),
    videos_without_token_counts: n,
  }),
});

export type Report = z.infer<typeof reportSchema>;
export type ReportList = z.infer<typeof reportListSchema>;
export type Analytics = z.infer<typeof analyticsSchema>;

export type _Checks = [
  Expect<Equals<Report, Api.ReportView>>,
  Expect<Equals<ReportList, Api.ReportList>>,
  Expect<Equals<Analytics, Api.AnalyticsView>>,
];

const enc = encodeURIComponent;

export const createReport = (projectId: string) =>
  request(`/projects/${enc(projectId)}/reports`, { schema: reportSchema, method: "POST" }).then(
    (r) => r.data,
  );

export const listReports = (projectId: string, signal?: AbortSignal) =>
  request(`/projects/${enc(projectId)}/reports`, { schema: reportListSchema, signal }).then(
    (r) => r.data,
  );

export const getReport = (reportId: string, signal?: AbortSignal) =>
  request(`/reports/${enc(reportId)}`, { schema: reportSchema, signal }).then((r) => r.data);

export const getAnalytics = (projectId: string, start: string, end: string, signal?: AbortSignal) =>
  request(`/projects/${enc(projectId)}/analytics?${new URLSearchParams({ start, end })}`, {
    schema: analyticsSchema,
    signal,
  }).then((r) => r.data);

/** The CSV as a Blob (the session cookie travels with it; nothing is in the URL). */
export async function downloadReportCsv(reportId: string): Promise<Blob> {
  const response = await fetch(new URL(`/reports/${enc(reportId)}/export.csv`, apiBaseUrl), {
    credentials: "include",
    cache: "no-store",
  });
  if (!response.ok) throw new ApiError("http", "The CSV could not be downloaded.", response.status);
  return response.blob();
}
