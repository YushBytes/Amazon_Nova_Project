"use client";

import { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { RotateCcw, Square } from "lucide-react";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { ApiError, describeError } from "@/lib/api/client";
import type { Finding, Issue, IssueList, ResultPolicy, Video } from "@/lib/api/videos";
import { KIND_LABELS, STATUS_LABELS } from "@/features/policies/labels";
import { CitationQuote } from "@/features/knowledge/knowledge";
import { ReviewWorkflow } from "@/features/workflows/review-workflow";
import { EvidenceTimeline, coverageSummary } from "./timeline";
import { SpokenAndOnScreenText } from "./spoken-text";
import { CorrectionPanel } from "@/features/remediation/correction-panel";
import { cn } from "@/lib/utils/cn";
import { formatDateTime } from "@/features/projects/format";
import { useProject } from "@/features/projects/queries";
import { AnalysedFrame, FindingBox, useElementSize } from "./evidence";
import {
  CATEGORY_LABELS,
  SEVERITY_TONE,
  categoryLabel,
  confidenceLabel,
  formatBytes,
  formatTimecode,
  jobStatus,
  measuredProgress,
  severityLabel,
} from "./format";
import { isWorking, useAnalysisAction, useFindings, useIssues, useVideo } from "./queries";
import { AnalysisSummary, IssuesRail } from "./issues";
import { providerLabel } from "@/lib/provider";

const STAGES = [
  { key: "queued", label: "Queued" },
  { key: "extracting", label: "Validating and extracting frames" },
  { key: "analyzing", label: "Analysing frames" },
  { key: "completed", label: "Published" },
] as const;

// ---------------------------------------------------------------------------
// processing and outcome
// ---------------------------------------------------------------------------

function ProcessingPanel({ video }: { video: Video }) {
  const job = video.job;
  const action = useAnalysisAction(video.video_id);
  const progress = measuredProgress(job);
  const current = STAGES.findIndex((s) => s.key === job.state);
  return (
    <section
      aria-labelledby="processing-heading"
      className="border-ink flex flex-col gap-4 border-t pt-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="processing-heading" className="type-h3">
          {job.state === "queued" ? "Queued for analysis" : "Analysis in progress"}
        </h2>
        <Button
          variant="secondary"
          size="sm"
          loading={action.isPending}
          disabled={job.cancel_requested}
          onClick={() => action.mutate("cancel")}
        >
          <Square aria-hidden="true" className="size-3.5" strokeWidth={1.5} />
          {job.cancel_requested ? "Stopping…" : "Cancel analysis"}
        </Button>
      </div>
      <ol className="flex flex-col gap-2 md:flex-row md:gap-6">
        {STAGES.map((stage, index) => {
          const state = index < current ? "done" : index === current ? "current" : "next";
          return (
            <li
              key={stage.key}
              aria-current={state === "current" ? "step" : undefined}
              className={cn(
                "type-small flex items-center gap-2",
                state === "next" ? "text-muted" : "text-ink",
                state === "current" && "font-medium",
              )}
            >
              <span
                aria-hidden="true"
                className={cn(
                  "size-2 shrink-0",
                  state === "done"
                    ? "bg-ink"
                    : state === "current"
                      ? "bg-info"
                      : "border-control border",
                )}
              />
              {stage.label}
              <span className="sr-only">
                {state === "done" ? " (done)" : state === "current" ? " (in progress)" : ""}
              </span>
            </li>
          );
        })}
      </ol>
      {progress ? (
        <div className="flex flex-col gap-2">
          <div
            role="progressbar"
            aria-label="Frames analysed"
            aria-valuemin={0}
            aria-valuemax={progress.total}
            aria-valuenow={progress.done}
            className="bg-sunken h-1.5 w-full max-w-xl"
          >
            <div
              className="bg-ink h-full transition-[width] duration-(--duration-base) motion-reduce:transition-none"
              style={{ width: `${(progress.done / progress.total) * 100}%` }}
            />
          </div>
          <p className="type-data text-ink-2">
            {progress.done} of {progress.total} sampled frames analysed
            {job.frames_reused ? ` · ${job.frames_reused} reused from earlier work` : ""}
          </p>
        </div>
      ) : (
        <p className="type-small text-ink-2">
          {job.state === "queued"
            ? "The analysis is saved and will start shortly."
            : "The number of frames is known once extraction finishes."}
        </p>
      )}
      {job.recovered_count ? (
        <p className="type-small text-ink-2">
          This analysis was interrupted and restarted automatically ({job.recovered_count}×).
        </p>
      ) : null}
      {job.cancel_requested ? (
        <p className="type-small text-ink-2">
          Stopping at the next frame. A model request already in flight still completes; its result
          is discarded and never published.
        </p>
      ) : null}
      {action.isError ? (
        <p role="alert" className="type-small text-danger">
          {describeError(action.error)}
        </p>
      ) : null}
    </section>
  );
}

function OutcomeNotice({ video, readOnly }: { video: Video; readOnly: boolean }) {
  const job = video.job;
  const action = useAnalysisAction(video.video_id);
  if (job.state === "uploaded") {
    return (
      <section className="border-ink flex flex-col items-start gap-3 border-t pt-5">
        <h2 className="type-h3">Not analysed yet</h2>
        <p className="type-body text-ink-2 max-w-prose">
          The upload is stored. Analysis samples one frame per second and sends each to the model.
        </p>
        {!readOnly ? (
          <Button loading={action.isPending} onClick={() => action.mutate("start")}>
            Start analysis
          </Button>
        ) : null}
        {action.isError ? (
          <p role="alert" className="type-small text-danger">
            {describeError(action.error)}
          </p>
        ) : null}
      </section>
    );
  }
  if (job.state !== "failed" && job.state !== "cancelled") return null;
  const kept = video.result ? " The last completed result is still shown below." : "";
  return (
    <section className="flex flex-col items-start gap-3">
      <ErrorState
        title={
          job.state === "failed" ? "The analysis did not finish" : "The analysis was cancelled"
        }
        description={`${job.error_summary ?? "No reason was recorded."}${kept}`}
      />
      {job.state === "failed" &&
      (job.failed_stage === "validation" || job.failed_stage === "source") ? (
        <p className="type-small text-ink-2">
          The file itself is the problem, so retrying would fail the same way. Upload a valid video
          to analyse it.
        </p>
      ) : null}
      {job.retry_available && !readOnly ? (
        <Button
          variant="secondary"
          loading={action.isPending}
          onClick={() => action.mutate("retry")}
        >
          <RotateCcw aria-hidden="true" className="size-4" strokeWidth={1.5} />
          Retry analysis
        </Button>
      ) : job.state === "failed" && job.attempt >= job.max_attempts ? (
        <p className="type-small text-ink-2">
          This video cannot be retried again. Upload it once more to analyse it.
        </p>
      ) : null}
      {action.isError ? (
        <p role="alert" className="type-small text-danger">
          {describeError(action.error)}
        </p>
      ) : null}
    </section>
  );
}

// ---------------------------------------------------------------------------
// viewer
// ---------------------------------------------------------------------------

function Viewer({
  video,
  findings,
  selected,
  onSelect,
  player,
}: {
  video: Video;
  findings: Finding[];
  selected: Finding | null;
  onSelect: (finding: Finding) => void;
  player: React.RefObject<HTMLVideoElement | null>;
}) {
  const [frameRef, size] = useElementSize<HTMLDivElement>();
  const [time, setTime] = useState(0);
  const [intrinsic, setIntrinsic] = useState<{ width: number; height: number } | null>(null);
  const [unplayable, setUnplayable] = useState(false);
  // The viewer takes the video's own shape, capped so a portrait ad fits a screen.
  const shape = intrinsic ?? video.media;
  const duration = video.media?.duration_seconds ?? null;
  const fps = video.result?.sample_fps ?? 1;
  // The overlay belongs to one sampled instant; it shows only while the
  // player is within that frame's sampling interval.
  const showBox =
    selected !== null && time >= selected.timestamp - 0.05 && time < selected.timestamp + 1 / fps;

  return (
    <div className="bg-viewer flex flex-col">
      <div
        ref={frameRef}
        className="relative max-h-[70vh] w-full overflow-hidden"
        style={{ aspectRatio: shape ? `${shape.width} / ${shape.height}` : "16 / 9" }}
      >
        {video.playback_url ? (
          <video
            ref={player}
            src={video.playback_url}
            controls
            playsInline
            preload="metadata"
            className="focus-visible:outline-accent size-full object-contain focus-visible:outline-4 focus-visible:-outline-offset-4"
            aria-label={`Video: ${video.original_filename ?? video.video_id}`}
            onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
            onSeeked={(e) => setTime(e.currentTarget.currentTime)}
            onLoadedMetadata={(e) =>
              setIntrinsic({
                width: e.currentTarget.videoWidth,
                height: e.currentTarget.videoHeight,
              })
            }
            onError={() => setUnplayable(true)}
          />
        ) : (
          <p className="type-small text-viewer-muted absolute inset-0 flex items-center justify-center p-6 text-center">
            Playback is available once the upload is complete.
          </p>
        )}
        {unplayable ? (
          <p
            role="status"
            className="type-small text-viewer-text bg-viewer absolute inset-0 flex items-center justify-center p-6 text-center"
          >
            {video.playback_source === "failed"
              ? `This browser cannot play the file (${video.playback_note ?? "unsupported format"}), and a compatible copy could not be made. The analysis used the original.`
              : video.playback_source === "derivative"
                ? "This browser cannot play the compatible copy either. Try another browser."
                : "This browser cannot play the file. It may be corrupt or in a format the browser does not support. A compatible copy is made when the video is analysed."}
          </p>
        ) : null}
        {showBox && selected ? (
          <FindingBox
            finding={selected}
            media={
              intrinsic ??
              (video.media ? { width: video.media.width, height: video.media.height } : null)
            }
            element={size}
          />
        ) : null}
      </div>
      {video.playback_source === "derivative" ? (
        <p className="type-small text-viewer-muted px-3 pb-3">
          Playing a browser-compatible copy (H.264 and AAC), because{" "}
          {video.playback_note ?? "the original format is not playable in every browser"}. The
          original upload is unchanged, and every time shown here comes from it.
        </p>
      ) : null}
      {duration && video.result ? (
        <EvidenceTimeline
          duration={duration}
          findings={findings}
          selected={selected}
          onSelect={onSelect}
          sampling={video.result.sampling}
          audio={video.result.audio}
          hasAudio={video.media?.has_audio}
          time={time}
          label={(f) => findingTitle(f, video.result?.policy ?? null)}
        />
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// findings
// ---------------------------------------------------------------------------

function toggle(list: readonly string[], value: string) {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

function FilterChips({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: ReadonlyArray<{ value: string; label: string }>;
  value: readonly string[];
  onChange: (next: string[]) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="type-caption text-muted mb-1">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => {
          const on = value.includes(option.value);
          return (
            <button
              key={option.value}
              type="button"
              aria-pressed={on}
              onClick={() => onChange(toggle(value, option.value))}
              className={cn(
                "type-small min-h-8 rounded-sm border px-2.5",
                on ? "border-ink bg-ink text-raised" : "border-control text-ink hover:bg-sunken",
              )}
            >
              {option.label}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

function FindingsRail({
  video,
  selected,
  onSelect,
  query,
  items,
  categories,
  severities,
  setCategories,
  setSeverities,
}: {
  video: Video;
  selected: Finding | null;
  onSelect: (finding: Finding) => void;
  query: ReturnType<typeof useFindings>;
  items: Finding[];
  categories: string[];
  severities: string[];
  setCategories: (next: string[]) => void;
  setSeverities: (next: string[]) => void;
}) {
  const filtered = categories.length > 0 || severities.length > 0;
  if (!video.result) return null;
  const policy = video.result.policy ?? null;
  const categoryOptions = policy
    ? [
        ...new Set(
          policy.rules.filter((r) => r.kind === "prohibited_visual").map((r) => r.category),
        ),
        "other",
      ].map((value) => ({ value, label: categoryLabel(value) }))
    : Object.entries(CATEGORY_LABELS).map(([value, label]) => ({ value, label }));
  return (
    <section aria-labelledby="findings-heading" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id="findings-heading" className="type-h3">
          Findings
        </h2>
        <p className="type-small text-ink-2">
          Every finding, frame by frame, from {video.result.frames_analyzed} sampled frames.
        </p>
      </div>
      <FilterChips
        label="Category"
        options={categoryOptions}
        value={categories}
        onChange={setCategories}
      />
      <FilterChips
        label="Severity"
        options={[
          { value: "high", label: "High" },
          { value: "medium", label: "Medium" },
          { value: "low", label: "Low" },
          { value: "unreported", label: "Not reported" },
        ]}
        value={severities}
        onChange={setSeverities}
      />
      {query.isPending ? (
        <LoadingRegion label="Loading findings">
          <div className="flex flex-col gap-2">
            {[0, 1, 2].map((r) => (
              <Skeleton key={r} className="h-14 w-full" />
            ))}
          </div>
        </LoadingRegion>
      ) : query.isError ? (
        <ErrorState
          title="Findings could not be loaded"
          description={describeError(query.error)}
          onRetry={() => void query.refetch()}
          retrying={query.isFetching}
        />
      ) : items.length === 0 ? (
        filtered ? (
          <EmptyState title="No findings match" description="Clear a filter to see more." />
        ) : (
          <EmptyState
            title="No findings detected"
            description={`The model reported nothing in the ${video.result.frames_analyzed} sampled frames. This is not a compliance guarantee: the model does not see frames between samples.`}
          />
        )
      ) : (
        <ol className="border-ink border-t" aria-label="Findings, in time order">
          {items.map((finding) => {
            const active = selected?.finding_id === finding.finding_id;
            return (
              <li key={finding.finding_id} className="border-rule border-b">
                <button
                  type="button"
                  aria-pressed={active}
                  onClick={() => onSelect(finding)}
                  className={cn(
                    "flex w-full flex-col items-start gap-1 px-2 py-3 text-left",
                    active ? "bg-sunken" : "hover:bg-sunken",
                  )}
                >
                  <span className="flex w-full flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="type-data text-accent">
                      {formatTimecode(finding.timestamp)}
                    </span>
                    <span className="type-label">{findingTitle(finding, policy)}</span>
                    <StatusIndicator
                      tone={finding.severity ? SEVERITY_TONE[finding.severity] : "neutral"}
                      label={severityLabel(finding.severity)}
                    />
                  </span>
                  <span className="type-small text-ink-2 line-clamp-2">{finding.description}</span>
                </button>
              </li>
            );
          })}
        </ol>
      )}
      {query.hasNextPage ? (
        <Button
          variant="secondary"
          size="sm"
          className="self-start"
          loading={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Load more findings
        </Button>
      ) : null}
    </section>
  );
}

/** The cited rule's title, or the category for a baseline or unattributed finding. */
function findingTitle(finding: Finding, policy: ResultPolicy | null): string {
  const rule =
    policy && finding.rule_id ? policy.rules.find((r) => r.rule_id === finding.rule_id) : undefined;
  if (rule) return rule.title;
  return policy ? "Not linked to a rule" : categoryLabel(finding.category_key);
}

function FindingDetail({
  finding,
  policy,
  videoId,
  duration,
  canAct,
  issue,
  projectId,
}: {
  finding: Finding;
  policy: ResultPolicy | null;
  videoId: string;
  duration: number | null;
  canAct: boolean;
  issue: Issue | null;
  projectId: string;
}) {
  const rule =
    policy && finding.rule_id ? policy.rules.find((r) => r.rule_id === finding.rule_id) : undefined;
  return (
    <section aria-labelledby="detail-heading" className="flex flex-col gap-4">
      <h2 id="detail-heading" className="type-h3">
        {issue?.title ?? findingTitle(finding, policy)}
        {" · "}
        <span className="text-muted">{issue?.time_label ?? formatTimecode(finding.timestamp)}</span>
      </h2>
      <CorrectionPanel
        videoId={videoId}
        finding={finding}
        duration={duration}
        canAct={canAct}
        suggestion={issue?.suggested_correction}
        correctionId={issue?.correction?.remediation_id}
        projectId={projectId}
      />
      <details className="border-rule border-t pt-3">
        <summary className="type-label cursor-pointer">
          The analysed frame at {formatTimecode(finding.timestamp)} and what the model reported
        </summary>
        <div className="mt-4 flex flex-col gap-4">
          <AnalysedFrame finding={finding} />
          <dl className="border-ink border-t">
            {[
              ...(policy
                ? [["Policy rule", rule?.title ?? "The model did not cite a rule of this policy"]]
                : []),
              ["Description", finding.description || "Not reported"],
              ...(finding.second_look
                ? [
                    [
                      "Close-up text",
                      <span key="s">
                        {finding.second_look.read
                          ? `“${finding.second_look.read}”`
                          : "Nothing legible"}{" "}
                        <span className="text-muted">
                          — what the model read on a close-up of the region.
                        </span>
                      </span>,
                    ],
                  ]
                : []),
              ["Model’s label", finding.category],
              ["Severity in this frame", severityLabel(finding.severity)],
              ["Confidence", confidenceLabel(finding.model_confidence)],
              [
                "Region",
                finding.bounding_box ? "Shown on the frame above" : "No single location reported",
              ],
            ].map(([term, value]) => (
              <div
                key={String(term)}
                className="border-rule grid grid-cols-[7.5rem_1fr] gap-3 border-b py-2.5"
              >
                <dt className="type-small text-muted">{term}</dt>
                <dd className="type-small min-w-0 break-words">{value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </details>
    </section>
  );
}

// ---------------------------------------------------------------------------
// policy outcomes
// ---------------------------------------------------------------------------

function PolicyChecks({
  policy,
  projectId,
  issues,
}: {
  policy: ResultPolicy;
  projectId: string;
  issues: IssueList | undefined;
}) {
  // Every finding of the rule was set aside: a red "Findings" would contradict the issue list.
  const onlySetAside = (id: string) =>
    Boolean(issues?.set_aside?.some((i) => i.rule_id === id)) &&
    !issues?.issues?.some((i) => i.rule_id === id);
  const rules = new Map(policy.rules.map((r) => [r.rule_id, r]));
  return (
    <section aria-labelledby="policy-checks-heading" className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 id="policy-checks-heading" className="type-h3">
          Policy checks
        </h2>
        <p className="type-small text-ink-2">
          Checked against{" "}
          <Link
            href={`/policies/${policy.policy_id}`}
            className="underline-offset-4 hover:underline"
          >
            {policy.name} v{policy.version}
          </Link>
          . File rules are measured exactly; visual rules are model judgments on sampled frames,
          except listed text, which is read on screen. “None found” is not a guarantee.
        </p>
      </div>
      <ul className="border-ink border-t" aria-label="Outcome per rule">
        {policy.rule_checks.map((check) => {
          const rule = rules.get(check.rule_id);
          const status =
            check.status === "findings" && onlySetAside(check.rule_id)
              ? ({ label: "Set aside for a check", tone: "neutral" } as const)
              : STATUS_LABELS[check.status];
          return (
            <li key={check.rule_id} className="border-rule flex flex-col gap-1 border-b py-3">
              <span className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                <span className="type-label">{rule?.title ?? check.rule_id}</span>
                <StatusIndicator tone={status.tone} label={status.label} />
              </span>
              <span className="type-small text-ink-2">{check.detail}</span>
              <span className="type-small text-muted">
                {check.checked_by === "recognised_text"
                  ? "Listed text, read on screen in sampled frames"
                  : KIND_LABELS[check.kind].decidedBy}
              </span>
              {check.evidence?.length ? (
                <div className="mt-2 flex flex-col gap-2">
                  <span className="type-caption text-muted">From your guidelines</span>
                  {check.evidence.map((p) => (
                    <CitationQuote
                      key={`${p.document_id}:${p.start}`}
                      passage={p}
                      projectId={projectId}
                    />
                  ))}
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
      {policy.guidance_unavailable ? (
        <p className="type-small text-muted">
          Guideline citations could not be retrieved for this result.
        </p>
      ) : null}
    </section>
  );
}

// ---------------------------------------------------------------------------
// metadata
// ---------------------------------------------------------------------------

function Metadata({ video }: { video: Video }) {
  const media = video.media;
  const result = video.result;
  const usage = result?.usage;
  const technical: Array<[string, React.ReactNode]> = [
    ["Frame rate", media?.frame_rate ? `${media.frame_rate.toFixed(2)} fps` : "Not reported"],
    ["Codec", media?.codec ?? "Not reported"],
  ];
  const rows: Array<[string, React.ReactNode]> = [
    ["Duration", media ? formatTimecode(media.duration_seconds) : "Not known until probed"],
    ["Dimensions", media ? `${media.width} × ${media.height}` : "Not known until probed"],
    [
      "Audio",
      media
        ? media.has_audio
          ? video.result?.transcript?.status === "transcribed"
            ? "Present (sound measured; English speech transcribed)"
            : video.result?.audio
              ? "Present (sound and silence measured; speech not transcribed)"
              : "Present (not analysed)"
          : "None"
        : "Not known",
    ],
    ["File size", formatBytes(video.size_bytes)],
    ["Uploaded", formatDateTime(video.created_at)],
  ];
  if (video.job.recovered_count) {
    // Kept after completion: a recovered run is part of the result's history.
    rows.push([
      "Interruptions",
      `Restarted automatically ${video.job.recovered_count}× after an interruption`,
    ]);
  }
  if (result) {
    rows.push(
      [
        "Analysed by",
        result.is_test_provider
          ? "Test provider (not Amazon Nova)"
          : providerLabel(result.provider, result.model_id),
      ],
      [
        "Policy",
        result.policy ? (
          <Link
            key="p"
            href={`/policies/${result.policy.policy_id}`}
            className="underline-offset-4 hover:underline"
          >
            {result.policy.name} v{result.policy.version}
          </Link>
        ) : (
          "General check (no brand policy)"
        ),
      ],
      [
        "Sampling",
        `${result.sample_fps ?? 1} frame per second${
          result.sampling?.profile === "adaptive" ? " plus scene changes" : ""
        }${result.frames_truncated ? " (capped)" : ""}`,
      ],
    );
    technical.push(
      [
        "Model calls",
        usage
          ? `${usage.provider_calls}${usage.reused_frames ? ` · ${usage.reused_frames} frames reused` : ""}`
          : "Not reported",
      ],
      [
        "Tokens",
        usage && usage.input_tokens !== null && usage.input_tokens !== undefined
          ? `${usage.input_tokens} in · ${usage.output_tokens ?? 0} out`
          : "Not reported by the provider",
      ],
      [
        "Cost",
        usage?.cost.basis === "local"
          ? "No per-call charge (local model on your hardware)"
          : usage?.cost.basis === "operator_prices" &&
              usage.cost.estimated_usd !== null &&
              usage.cost.estimated_usd !== undefined
            ? `≈ $${usage.cost.estimated_usd.toFixed(4)} (estimate from operator-set prices)`
            : "Unknown",
      ],
    );
  }
  return (
    <section aria-labelledby="meta-heading" className="flex flex-col gap-3">
      <h2 id="meta-heading" className="type-caption text-muted">
        Details
      </h2>
      <dl className="border-ink border-t">
        {rows.map(([term, value]) => (
          <div key={term} className="border-rule grid grid-cols-[7.5rem_1fr] gap-3 border-b py-2.5">
            <dt className="type-small text-muted">{term}</dt>
            <dd className="type-small min-w-0 break-words">{value}</dd>
          </div>
        ))}
      </dl>
      <details>
        <summary className="type-small text-ink-2 cursor-pointer">Technical details</summary>
        <dl className="mt-2">
          {technical.map(([term, value]) => (
            <div
              key={term}
              className="border-rule grid grid-cols-[7.5rem_1fr] gap-3 border-b py-2.5"
            >
              <dt className="type-small text-muted">{term}</dt>
              <dd className="type-small min-w-0 break-words">{value}</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  );
}

// ---------------------------------------------------------------------------
// the page
// ---------------------------------------------------------------------------

export function VideoWorkspace({ projectId, videoId }: { projectId: string; videoId: string }) {
  const query = useVideo(videoId);
  const project = useProject(projectId);
  const player = useRef<HTMLVideoElement>(null);
  const [selected, setSelected] = useState<Finding | null>(null);
  // One findings query feeds both the rail and the timeline markers.
  const [categories, setCategories] = useState<string[]>([]);
  const [severities, setSeverities] = useState<string[]>([]);
  const filters = useMemo(() => ({ categories, severities }), [categories, severities]);
  const findings = useFindings(videoId, filters, Boolean(query.data?.result));
  const issuesQuery = useIssues(videoId, Boolean(query.data?.result));
  const [selectedIssue, setSelectedIssue] = useState<string | null>(null);
  const items = useMemo(() => findings.data?.pages.flatMap((p) => p.items) ?? [], [findings.data]);
  const crumbs = [
    { label: "Projects", href: "/projects" },
    { label: project.data?.name ?? "Project", href: `/projects/${projectId}` },
  ];

  if (query.isError) {
    const missing = query.error instanceof ApiError && query.error.status === 404;
    return (
      <>
        <WorkspaceHeader
          crumbs={[...crumbs, { label: "Not available" }]}
          title={missing ? "Video not found" : "Video unavailable"}
        />
        {missing ? (
          <EmptyState
            title="There is no video at this address that you can open."
            description="It may have been mistyped, or it belongs to another account."
            action={
              <Button asChild variant="secondary">
                <Link href={`/projects/${projectId}`}>Back to the project</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState
            title="The video could not be loaded"
            description={describeError(query.error)}
            onRetry={() => void query.refetch()}
            retrying={query.isFetching}
          />
        )}
      </>
    );
  }
  if (!query.data) {
    return (
      <LoadingRegion label="Loading video">
        <div className="flex flex-col gap-4">
          <Skeleton className="h-10 w-80 max-w-full" />
          <Skeleton className="aspect-video w-full max-w-4xl" />
        </div>
      </LoadingRegion>
    );
  }

  const video = query.data;
  const status = jobStatus(video.job, Boolean(video.result));
  const readOnly = project.data?.lifecycle !== "active" || project.data?.access !== "owner";
  const name = video.original_filename || video.video_id;

  const seek = (seconds: number) => {
    const element = player.current;
    if (element) {
      element.pause();
      element.currentTime = seconds;
    }
  };
  const select = (finding: Finding) => {
    setSelected(finding);
    seek(finding.timestamp);
  };
  // Opening an issue shows its evidence finding (and its correction panel).
  const selectIssue = (issue: Issue) => {
    const open = selectedIssue !== issue.issue_id;
    setSelectedIssue(open ? issue.issue_id : null);
    if (!open) return;
    const ev = issue.evidence;
    const match = ev
      ? items.find(
          (f) => f.frame_number === ev.frame_number && f.detection_index === ev.detection_index,
        )
      : undefined;
    // The evidence may sit on a findings page that is not loaded or is filtered out.
    setSelected(
      match ??
        (ev && ev.detection_index != null
          ? {
              finding_id: `${ev.frame_number}:${ev.detection_index}`,
              frame_number: ev.frame_number,
              detection_index: ev.detection_index,
              timestamp: ev.timestamp,
              category: issue.title,
              category_key: issue.category_key ?? "other",
              description: issue.observed,
              severity: issue.severity,
              bounding_box: ev.bounding_box,
              rule_id: issue.rule_id,
              frame_url: issue.frame_url,
            }
          : null),
    );
    const at = issue.start ?? ev?.timestamp;
    if (at !== null && at !== undefined) seek(at);
  };

  const issueOf = (finding: Finding | null) =>
    [...(issuesQuery.data?.issues ?? []), ...(issuesQuery.data?.set_aside ?? [])].find((i) =>
      i.findings?.some(
        (f) =>
          f.frame_number === finding?.frame_number &&
          f.detection_index === finding?.detection_index,
      ),
    ) ?? null;

  return (
    <>
      <title>{`${name} · NovaFlow`}</title>
      <WorkspaceHeader
        crumbs={[...crumbs, { label: name }]}
        title={name}
        actions={<StatusIndicator tone={status.tone} label={status.label} size="large" />}
      />
      {/* Polite: stage changes are announced without interrupting. */}
      <p role="status" className="sr-only">
        {`${status.label}.${video.job.state === "analyzing" && video.job.frames_extracted ? ` ${(video.job.frames_audited ?? 0) + (video.job.frames_failed ?? 0)} of ${video.job.frames_extracted} frames.` : ""}`}
      </p>

      {video.result?.is_test_provider ? (
        <p className="type-small border-warning text-ink-2 mb-6 flex flex-wrap items-center gap-2 border-l-2 pl-3">
          <Badge tone="warning">Test provider — not Amazon Nova</Badge>
          These findings are scripted by the development test adapter. They are not model output.
        </p>
      ) : null}
      {video.upload.state !== "complete" ? (
        <ErrorState
          title="This upload did not finish"
          description={
            video.upload.state === "pending"
              ? "The file has not been accepted yet. If you left the upload page, start the upload again: interrupted uploads cannot resume."
              : `Upload ${video.upload.state}. Start a new upload from the project.`
          }
        />
      ) : null}

      {video.result ? (
        <AnalysisSummary video={video} query={issuesQuery} projectId={projectId} />
      ) : null}

      {/* DOM order is the phone order - viewer, findings, evidence, details;
          on wide screens the findings become a rail beside the viewer. */}
      <div className="grid gap-10 lg:grid-cols-[minmax(0,1.7fr)_minmax(20rem,1fr)] lg:grid-rows-[auto_1fr]">
        <div className="flex min-w-0 flex-col gap-8 lg:col-start-1">
          <Viewer
            video={video}
            findings={items}
            selected={selected}
            onSelect={select}
            player={player}
          />
          {isWorking(video) ? <ProcessingPanel video={video} /> : null}
          <OutcomeNotice video={video} readOnly={readOnly} />
        </div>
        <div className="flex min-w-0 flex-col gap-8 lg:col-start-2 lg:row-span-2 lg:row-start-1">
          {video.result ? (
            <>
              <IssuesRail
                query={issuesQuery}
                selectedId={selectedIssue}
                onSelect={selectIssue}
                onSeek={seek}
              />
              {video.result.policy ? (
                <PolicyChecks
                  policy={video.result.policy}
                  projectId={projectId}
                  issues={issuesQuery.data}
                />
              ) : null}
              <details className="border-rule border-t pt-3">
                <summary className="type-label cursor-pointer">
                  All findings by frame
                  {issuesQuery.data?.finding_count !== undefined
                    ? ` (${issuesQuery.data.finding_count})`
                    : ""}
                </summary>
                <div className="mt-4">
                  <FindingsRail
                    video={video}
                    selected={selected}
                    onSelect={select}
                    query={findings}
                    items={items}
                    categories={categories}
                    severities={severities}
                    setCategories={setCategories}
                    setSeverities={setSeverities}
                  />
                </div>
              </details>
            </>
          ) : (
            <section className="flex flex-col gap-2">
              <h2 className="type-h3">Findings</h2>
              <p className="type-body text-ink-2">
                {isWorking(video)
                  ? "Findings appear when every sampled frame has been analysed and the result is published."
                  : "No published result yet."}
              </p>
            </section>
          )}
          {video.upload.state === "complete" ? (
            <ReviewWorkflow videoId={video.video_id} canAct={!readOnly} />
          ) : null}
        </div>
        <div className="flex min-w-0 flex-col gap-8 lg:col-start-1">
          {selected ? (
            <FindingDetail
              key={selected.finding_id}
              finding={selected}
              policy={video.result?.policy ?? null}
              videoId={video.video_id}
              duration={video.media?.duration_seconds ?? null}
              canAct={!readOnly}
              issue={issueOf(selected)}
              projectId={projectId}
            />
          ) : null}
          {video.result ? (
            <section aria-labelledby="coverage-heading" className="flex flex-col gap-2">
              <h2 id="coverage-heading" className="type-caption text-muted">
                Coverage
              </h2>
              <ul className="type-small text-ink-2 flex list-disc flex-col gap-1 pl-5">
                {coverageSummary(
                  video.result.sampling,
                  video.result.audio,
                  video.media?.has_audio,
                  video.result.transcript,
                  video.result.on_screen_text,
                ).map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </section>
          ) : null}
          {video.result ? (
            <SpokenAndOnScreenText
              transcript={video.result.transcript}
              onScreenText={video.result.on_screen_text}
              onSeek={seek}
            />
          ) : null}
          <Metadata video={video} />
        </div>
      </div>
    </>
  );
}
