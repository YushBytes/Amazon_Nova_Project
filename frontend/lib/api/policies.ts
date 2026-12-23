import * as z from "@/lib/zod";
import type * as Api from "./schema";
import type { Equals, Expect } from "./contract";
import { request } from "./client";

// Contracts for /policies/* and PUT /projects/{id}/policy (backend/policy_routes.py).

const opt = <T extends z.ZodMiniType>(schema: T) => z.optional(z.nullable(schema));
const count = z.int().check(z.nonnegative());

export const RULE_KINDS = [
  "prohibited_visual",
  "required_visual",
  "media",
  "audio_content",
] as const;
export const SEVERITIES = ["high", "medium", "low"] as const;
export const MEDIA_CHECKS = ["max_duration_seconds", "min_height", "orientation", "audio"] as const;

const kind = z.enum(RULE_KINDS);
const severity = z.enum(SEVERITIES);

export const ruleSchema = z.object({
  rule_id: z.string(),
  kind,
  title: z.string(),
  description: z.string(),
  category: z.string(),
  severity,
  check: opt(z.enum(MEDIA_CHECKS)),
  value: opt(z.union([z.number(), z.string()])),
  phrases: opt(z.array(z.string())),
  phrase_mode: opt(z.enum(["prohibited", "required"])),
  allowed_phrases: opt(z.array(z.string())),
});

const countsSchema = z.object({
  model_judged: count,
  deterministic: count,
  not_checked: count,
});

export const policySchema = z.object({
  policy_id: z.string(),
  name: z.string(),
  description: z.string(),
  lifecycle: z.enum(["active", "archived"]),
  revision: z.int().check(z.positive()),
  latest_version: count,
  draft_rules: z.array(ruleSchema),
  draft_counts: countsSchema,
  unpublished_changes: z.boolean(),
  versions: z.array(
    z.object({
      version: z.int(),
      published_at: z.string(),
      rule_count: count,
      content_sha256: z.string(),
    }),
  ),
  projects_using: count,
  created_at: z.string(),
  updated_at: z.string(),
  archived_at: opt(z.string()),
});

export const policyListSchema = z.object({
  items: z.array(
    z.object({
      policy_id: z.string(),
      name: z.string(),
      description: z.string(),
      lifecycle: z.enum(["active", "archived"]),
      latest_version: count,
      rule_count: count,
      updated_at: z.string(),
    }),
  ),
});

export const previewSchema = z.object({
  valid: z.boolean(),
  issues: z.array(
    z.object({ rule_index: opt(z.int()), field: opt(z.string()), message: z.string() }),
  ),
  counts: countsSchema,
  compiled_chars: count,
  max_compiled_chars: count,
  max_rules: count,
});

export const versionSchema = z.object({
  policy_id: z.string(),
  version: z.int(),
  name: z.string(),
  description: z.string(),
  rules: z.array(ruleSchema),
  counts: countsSchema,
  content_sha256: z.string(),
  template_version: z.string(),
  published_at: z.string(),
});

export type Rule = z.infer<typeof ruleSchema>;
export type RuleKind = Rule["kind"];
export type Policy = z.infer<typeof policySchema>;
export type PolicyList = z.infer<typeof policyListSchema>;
export type Preview = z.infer<typeof previewSchema>;
export type PolicyVersion = z.infer<typeof versionSchema>;

export type _Checks = [
  Expect<Equals<Policy, Api.PolicyView>>,
  Expect<Equals<PolicyList, Api.PolicyList>>,
  Expect<Equals<Preview, Api.PreviewView>>,
  Expect<Equals<PolicyVersion, Api.VersionView>>,
];

/** Mirrors brand_policy.py; the server enforces the authoritative limits. */
export const POLICY_LIMITS = {
  name: 120,
  description: 1000,
  title: 120,
  ruleDescription: 400,
  rules: 30,
} as const;

/** A rule being edited: `rule_id` is absent until the server assigns one. */
export type DraftRule = Omit<Rule, "rule_id"> & { rule_id?: string };

const enc = encodeURIComponent;

export const listPolicies = (lifecycle: "active" | "archived", signal?: AbortSignal) =>
  request(`/policies?lifecycle=${lifecycle}`, { schema: policyListSchema, signal }).then(
    (r) => r.data,
  );

export const getPolicy = (policyId: string, signal?: AbortSignal) =>
  request(`/policies/${enc(policyId)}`, { schema: policySchema, signal }).then((r) => r.data);

export const createPolicy = (body: Api.PolicyCreate) =>
  request("/policies", { schema: policySchema, method: "POST", body }).then((r) => r.data);

export const updatePolicy = (
  policyId: string,
  body: { revision: number; name?: string; description?: string; rules?: DraftRule[] },
) =>
  request(`/policies/${enc(policyId)}`, { schema: policySchema, method: "PATCH", body }).then(
    (r) => r.data,
  );

export const previewRules = (rules: DraftRule[], signal?: AbortSignal) =>
  request("/policies/preview", {
    schema: previewSchema,
    method: "POST",
    body: { rules },
    signal,
  }).then((r) => r.data);

export const publishPolicy = (policyId: string, revision: number) =>
  request(`/policies/${enc(policyId)}/publish`, {
    schema: policySchema,
    method: "POST",
    body: { revision },
  }).then((r) => r.data);

export const getPolicyVersion = (policyId: string, version: number, signal?: AbortSignal) =>
  request(`/policies/${enc(policyId)}/versions/${version}`, { schema: versionSchema, signal }).then(
    (r) => r.data,
  );

export const setPolicyLifecycle = (policyId: string, revision: number, to: "archive" | "restore") =>
  request(`/policies/${enc(policyId)}/${to}`, {
    schema: policySchema,
    method: "POST",
    body: { revision },
  }).then((r) => r.data);
