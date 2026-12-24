import type { Tone } from "@/components/ui/tone";
import type { RuleKind } from "@/lib/api/policies";

/** Who decides a rule - stated wherever a rule is shown. */
export const KIND_LABELS: Record<RuleKind, { label: string; decidedBy: string }> = {
  prohibited_visual: { label: "Must not appear", decidedBy: "Model judgment, per sampled frame" },
  required_visual: { label: "Must appear", decidedBy: "Model judgment, across sampled frames" },
  media: { label: "File property", decidedBy: "Measured exactly from the file" },
  audio_content: {
    label: "Spoken words",
    decidedBy: "Exact phrases, matched in the English transcript",
  },
};

export const CHECK_LABELS: Record<string, string> = {
  max_duration_seconds: "Maximum duration (seconds)",
  min_height: "Minimum height (pixels)",
  orientation: "Orientation",
  audio: "Audio track",
};

export function describeMediaRule(check: string | null | undefined, value: unknown): string {
  if (check === "max_duration_seconds") return `At most ${String(value)} s long`;
  if (check === "min_height") return `At least ${String(value)} px tall`;
  if (check === "orientation") return `Must be ${String(value)}`;
  if (check === "audio") return value === "required" ? "Must have audio" : "Must be silent";
  return "Not set";
}

export type CheckStatus =
  | "findings"
  | "no_findings"
  | "observed"
  | "not_observed"
  | "passed"
  | "failed"
  | "not_checked"
  | "incomplete";

/** Words first; the tone only reinforces them. None of these says "compliant". */
export const STATUS_LABELS: Record<CheckStatus, { label: string; tone: Tone }> = {
  findings: { label: "Findings", tone: "danger" },
  no_findings: { label: "None found in samples", tone: "neutral" },
  observed: { label: "Seen", tone: "success" },
  not_observed: { label: "Not seen", tone: "danger" },
  passed: { label: "Passed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  not_checked: { label: "Not checked", tone: "warning" },
  incomplete: { label: "Not fully checked", tone: "warning" },
};
