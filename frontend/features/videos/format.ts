import type { Tone } from "@/components/ui/tone";
import type { Finding, JobView, Video } from "@/lib/api/videos";

/** 1536 -> "1.5 KB". Decimal units, as file managers show them. */
export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "Not reported";
  if (bytes < 1000) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1000;
  let unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000;
    unit += 1;
  }
  return `${value >= 100 ? Math.round(value) : value.toFixed(1)} ${units[unit]}`;
}

/** Seconds -> "0:07" / "1:02:03". A sampling time, not a frame-accurate timecode. */
export function formatTimecode(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const ss = String(s).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

export const CATEGORY_LABELS: Record<string, string> = {
  competitor_branding: "Third-party branding",
  unsafe_content: "Unsafe content",
  offensive_text: "Offensive text",
  prohibited_activity: "Prohibited activity",
  other: "Other",
};

/** A baseline category's name, or a policy category's own words ("competitor_logo"
 * -> "Competitor logo"). Never maps one category onto another. */
export const categoryLabel = (key: string) => {
  const known = CATEGORY_LABELS[key];
  if (known) return known;
  const words = key.replace(/_/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "Other";
};

export const SEVERITY_TONE: Record<"high" | "medium" | "low", Tone> = {
  high: "danger",
  medium: "warning",
  low: "info",
};

/** "High" / "Not reported" - a missing severity is never mapped to one. */
export const severityLabel = (severity: Finding["severity"]) =>
  severity ? severity.charAt(0).toUpperCase() + severity.slice(1) : "Not reported";

/**
 * The model's own figure, labelled as such. It is not calibrated and is never
 * shown as a percentage, which would read as a measured probability.
 */
export function confidenceLabel(value: number | null | undefined): string {
  if (value === null || value === undefined) return "Not reported";
  return `${value.toFixed(2)} (model-reported, uncalibrated)`;
}

export interface Status {
  tone: Tone;
  label: string;
}

/** One place decides how a video's state is described. */
export function videoStatus(video: Video): Status {
  const upload = video.upload.state;
  if (upload === "pending") return { tone: "neutral", label: "Uploading" };
  if (upload === "finalizing") return { tone: "neutral", label: "Finishing upload" };
  if (upload === "cancelled") return { tone: "neutral", label: "Upload cancelled" };
  if (upload === "expired") return { tone: "warning", label: "Upload expired" };
  if (upload === "failed") return { tone: "danger", label: "Upload rejected" };
  return jobStatus(video.job, video.result !== null && video.result !== undefined);
}

export function jobStatus(job: JobView, hasResult: boolean): Status {
  switch (job.state) {
    case "uploaded":
      return { tone: "neutral", label: "Not analysed" };
    case "queued":
      return { tone: "info", label: job.attempt > 1 ? "Queued (retry)" : "Queued" };
    case "extracting":
      return { tone: "info", label: "Extracting frames" };
    case "analyzing":
      return { tone: "info", label: "Analysing frames" };
    case "completed":
      return { tone: "success", label: "Analysed" };
    case "cancelled":
      return { tone: "neutral", label: hasResult ? "Re-run cancelled" : "Cancelled" };
    case "failed":
      return { tone: "danger", label: hasResult ? "Re-run failed" : "Analysis failed" };
  }
}

/**
 * Measured progress only. Before extraction finishes the frame total is
 * unknown, so there is no fraction to show; afterwards it is frames finished
 * out of frames extracted, both read from the job record.
 */
export function measuredProgress(job: JobView): { done: number; total: number } | null {
  if (job.state !== "analyzing" || !job.frames_extracted) return null;
  const done = (job.frames_audited ?? 0) + (job.frames_failed ?? 0);
  return { done: Math.min(done, job.frames_extracted), total: job.frames_extracted };
}
