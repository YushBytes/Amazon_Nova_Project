"use client";

import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusIndicator } from "@/components/ui/status-indicator";
import type { Tone } from "@/components/ui/tone";
import { ApiError, describeError } from "@/lib/api/client";
import {
  approveRemediation,
  buildCorrection,
  cancelRemediation,
  correctionOutput,
  editRemediation,
  listRemediations,
  previewRemediation,
  generateReplacement,
  proposeRemediation,
  remediationCapabilities,
  remediationStatus,
  uploadReplacement,
  type CorrectionMethod,
  type CorrectionPreview,
  type Remediation,
  type Track,
} from "@/lib/api/remediations";
import { cn } from "@/lib/utils/cn";
import type { Finding } from "@/lib/api/videos";
import { useAccount, userKey } from "@/features/session/session";
import { InlineError } from "@/features/projects/project-dialogs";

const METHODS: Array<{ value: CorrectionMethod; label: string; help: string }> = [
  { value: "blur", label: "Blur", help: "Blurs the region in place. No image needed." },
  {
    value: "mask",
    label: "Solid mask",
    help: "Covers the region with solid black. No image needed.",
  },
  {
    value: "overlay",
    label: "Cover with an image",
    help: "Scales an image you supply over the region.",
  },
];

const STATE_TONE: Partial<Record<Remediation["state"], Tone>> = {
  proposed: "neutral",
  approved: "info",
  asset_ready: "info",
  reconstructing: "info",
  applied: "info",
  verifying: "info",
  verified: "success",
  verification_failed: "danger",
  failed: "danger",
  superseded: "warning",
};

type Box = [number, number, number, number]; // ymin, xmin, ymax, xmax in 0-1000

const clamp = (v: number) => Math.max(0, Math.min(1000, Math.round(v)));

/** Drag on the analysed frame to draw the region; numeric fields do the same by keyboard. */
export function RegionEditor({
  src,
  box,
  onChange,
  disabled,
}: {
  src: string;
  box: Box;
  onChange: (box: Box) => void;
  disabled: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const start = useRef<[number, number] | null>(null);
  const toUnits = (e: React.PointerEvent) => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return [0, 0] as [number, number];
    return [
      clamp(((e.clientY - r.top) / r.height) * 1000),
      clamp(((e.clientX - r.left) / r.width) * 1000),
    ] as [number, number];
  };
  const [ymin, xmin, ymax, xmax] = box;
  const field = (label: string, index: number) => (
    <Input
      label={label}
      type="number"
      min={0}
      max={1000}
      value={String(box[index])}
      disabled={disabled}
      onChange={(e) => {
        const next = [...box] as Box;
        next[index] = clamp(Number(e.target.value));
        onChange(next);
      }}
    />
  );
  return (
    <div className="flex flex-col gap-3">
      <div
        ref={ref}
        className="bg-viewer relative w-full touch-none select-none"
        onPointerDown={(e) => {
          if (disabled) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          start.current = toUnits(e);
        }}
        onPointerMove={(e) => {
          if (!start.current) return;
          const [y0, x0] = start.current;
          const [y1, x1] = toUnits(e);
          onChange([Math.min(y0, y1), Math.min(x0, x1), Math.max(y0, y1), Math.max(x0, x1)]);
        }}
        onPointerUp={() => {
          start.current = null;
        }}
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- media-token URL on the API origin */}
        <img
          src={src}
          alt="Analysed frame: drag to draw the region to correct"
          className="block h-auto w-full"
          draggable={false}
        />
        <div
          aria-hidden="true"
          className="border-viewer-finding bg-accent-soft/30 absolute border-[1.5px]"
          style={{
            top: `${ymin / 10}%`,
            left: `${xmin / 10}%`,
            height: `${(ymax - ymin) / 10}%`,
            width: `${(xmax - xmin) / 10}%`,
          }}
        />
      </div>
      <fieldset className="grid grid-cols-2 gap-3 sm:grid-cols-4" disabled={disabled}>
        <legend className="type-caption text-muted mb-1">Region (0-1000 of the frame)</legend>
        {field("Top", 0)}
        {field("Left", 1)}
        {field("Bottom", 2)}
        {field("Right", 3)}
      </fieldset>
    </div>
  );
}

const BUILDING = ["reconstructing", "applied", "verifying"];

/** A build was requested and has not reached a verdict yet. */
const inFlight = (r: Remediation) =>
  BUILDING.includes(r.state) ||
  (Boolean(r.execution_requested) && (r.state === "approved" || r.state === "asset_ready"));

function useRecords(videoId: string) {
  const { id } = useAccount();
  return useQuery({
    queryKey: userKey(id, "remediations", videoId),
    queryFn: ({ signal }) => listRemediations(videoId, signal),
    // Refreshes while a requested build waits for, or runs on, a worker.
    refetchInterval: (q) => (q.state.data?.remediations.some(inFlight) ? 2000 : false),
  });
}

function useStatus(record: Remediation | undefined) {
  const { id } = useAccount();
  return useQuery({
    queryKey: userKey(id, "remediations", "status", record?.remediation_id ?? ""),
    queryFn: ({ signal }) => remediationStatus(record?.remediation_id ?? "", signal),
    // /status also advances verification once the output's analysis ends.
    enabled: Boolean(record && record.state === "verifying"),
    refetchInterval: (q) => (q.state.data?.state === "verifying" ? 2000 : false),
  });
}

function Output({ record }: { record: Remediation }) {
  const { id } = useAccount();
  const output = useQuery({
    queryKey: userKey(id, "remediations", "output", record.remediation_id),
    queryFn: ({ signal }) => correctionOutput(record.remediation_id, signal),
    enabled: Boolean(record.output_video_id),
  });
  if (!record.output_video_id) return null;
  if (output.isPending) return <Skeleton className="aspect-video w-full" />;
  if (output.isError) return <InlineError message={describeError(output.error)} />;
  return (
    <figure className="flex flex-col gap-2">
      <video
        src={output.data.playback_url}
        controls
        playsInline
        preload="metadata"
        className="bg-viewer aspect-video w-full object-contain"
        aria-label="Corrected video (a new file; the original is unchanged)"
      />
      <figcaption className="type-small text-muted">
        A new video built from your approved correction. The original upload is never modified.
      </figcaption>
    </figure>
  );
}

/** The evidence behind a verdict, exactly as verification recorded it. */
export function VerdictEvidence({ record }: { record: Remediation }) {
  const v = record.verification as Record<string, unknown> | null | undefined;
  if (!v || typeof v.reason !== "string") return null;
  const covered = Array.isArray(v.covered_timestamps) ? (v.covered_timestamps as number[]) : null;
  const matches = Array.isArray(v.target_matches) ? v.target_matches.length : null;
  const rows: Array<[string, string]> = [
    ["Verdict reason", v.reason],
    [
      "Frames covering the correction",
      covered
        ? covered.length
          ? covered.map((t) => `${t.toFixed(1)} s`).join(", ")
          : "None"
        : "Not recorded",
    ],
    ["Detections still matching the target", matches === null ? "Not recorded" : String(matches)],
    ["Other findings in the output", String(v.other_finding_count ?? "Not recorded")],
    [
      "Policy (original → corrected)",
      v.source_policy_version != null && v.source_policy_version === v.output_policy_version
        ? "Same policy version for both"
        : `${String(v.source_policy_version ?? "unknown")} → ${String(v.output_policy_version ?? "unknown")}`,
    ],
    [
      "Analysis runs (original → corrected)",
      `${String(v.source_published_attempt ?? "?")} → ${String(v.output_published_attempt ?? "?")}`,
    ],
  ];
  return (
    <section aria-labelledby="verdict-heading" className="flex flex-col gap-2">
      <h4 id="verdict-heading" className="type-caption text-muted">
        Verification evidence
      </h4>
      <dl className="border-ink border-t">
        {rows.map(([term, value]) => (
          <div key={term} className="border-rule grid grid-cols-[11rem_1fr] gap-3 border-b py-2">
            <dt className="type-small text-muted">{term}</dt>
            <dd className="type-small break-words">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

const MOTIONS = [
  {
    value: "static" as const,
    label: "Fixed position",
    help: "The region stays where you placed it for the whole window.",
  },
  {
    value: "tracked" as const,
    label: "Follow the object",
    help: "Saving tracks the region through the window on the real video (optical flow). Tracking stops at a scene change or when it loses the object; it is never extended past that.",
  },
];

const STOP_REASON = { lost: "lost the object", scene_cut: "a scene change" } as const;

function TrackSummary({
  track,
  covers,
  onUseSpan,
}: {
  track: Track;
  covers: boolean;
  onUseSpan?: () => void;
}) {
  const stops = [
    track.stopped_before
      ? `before ${track.start_t.toFixed(2)} s: ${STOP_REASON[track.stopped_before]}`
      : null,
    track.stopped_after
      ? `after ${track.end_t.toFixed(2)} s: ${STOP_REASON[track.stopped_after]}`
      : null,
  ].filter(Boolean);
  return (
    <div
      role="group"
      aria-label="Tracking result"
      className={cn(
        "flex flex-col gap-2 border-l-2 p-3",
        covers ? "border-success" : "border-warning",
      )}
    >
      <p className="type-small">
        Tracked from {track.start_t.toFixed(2)} s to {track.end_t.toFixed(2)} s (
        {track.points.length} positions).
        {stops.length ? ` Stopped ${stops.join("; ")}.` : " Held through the whole window."}
      </p>
      {covers ? (
        <p className="type-small text-muted">
          The correction moves along this path; its size is the largest tracked box. Check the
          result after it is built — tracking can drift on low-texture or blurred objects.
        </p>
      ) : (
        <>
          <p className="type-small text-warning">
            The region’s position is unknown for part of the window, so this version cannot be
            built. Use the tracked span, or switch to a fixed position.
          </p>
          {onUseSpan ? (
            <Button size="sm" variant="secondary" className="self-start" onClick={onUseSpan}>
              Use the tracked span ({track.start_t.toFixed(2)}–{track.end_t.toFixed(2)} s)
            </Button>
          ) : null}
        </>
      )}
    </div>
  );
}

function GenerateReplacement({
  onGenerate,
  generating,
  disabled,
}: {
  onGenerate: (instruction: string) => void;
  generating: boolean;
  disabled: boolean;
}) {
  const caps = useQuery({
    queryKey: ["remediation-capabilities"],
    queryFn: ({ signal }) => remediationCapabilities(signal),
    staleTime: 60_000,
  });
  const [instruction, setInstruction] = useState("");
  if (!caps.data) return null;
  if (!caps.data.generation_available) {
    return (
      <p className="type-small text-muted">
        Generating a replacement is not available here
        {caps.data.generation_unavailable_reason
          ? `: ${caps.data.generation_unavailable_reason}`
          : "."}
      </p>
    );
  }
  const valid = instruction.trim().length >= 3;
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (valid) onGenerate(instruction.trim());
      }}
    >
      <Textarea
        label="Or describe a replacement to generate"
        help="Generated on this machine by an open model (about a minute on a CPU). It replaces the region with a new picture; it does not repair the frame."
        maxLength={300}
        rows={2}
        value={instruction}
        onChange={(e) => setInstruction(e.target.value)}
      />
      <Button
        type="submit"
        size="sm"
        variant="secondary"
        className="self-start"
        disabled={!valid || disabled}
        loading={generating}
      >
        Generate image
      </Button>
      {generating ? (
        <p role="status" className="type-small text-muted">
          Generating… this can take a minute.
        </p>
      ) : null}
    </form>
  );
}

export function CorrectionPanel({
  videoId,
  finding,
  duration,
  canAct,
}: {
  videoId: string;
  finding: Finding;
  duration: number | null;
  canAct: boolean;
}) {
  const client = useQueryClient();
  const { id } = useAccount();
  const records = useRecords(videoId);
  const record = records.data?.remediations.find(
    (r) =>
      r.frame_number === finding.frame_number &&
      r.detection_index === finding.detection_index &&
      !["cancelled", "rejected"].includes(r.state),
  );
  const status = useStatus(record);
  // The status call advances verification, so it is fresher only WHILE verifying;
  // once the list shows a later state, a cached status result must not win.
  const current = record?.state === "verifying" ? (status.data ?? record) : record;
  const initialBox = (current?.edit?.bounding_box ??
    finding.bounding_box ?? [300, 300, 700, 700]) as Box;
  const [box, setBox] = useState<Box>(initialBox);
  const [method, setMethod] = useState<CorrectionMethod>(
    (current?.edit?.method as CorrectionMethod) ?? "blur",
  );
  const [start, setStart] = useState(
    current?.edit?.start_seconds ?? Math.max(0, finding.timestamp - 1),
  );
  const [end, setEnd] = useState(
    current?.edit?.end_seconds ??
      Math.min(duration ?? finding.timestamp + 1, finding.timestamp + 1),
  );
  const [motion, setMotion] = useState<"static" | "tracked">(current?.edit?.motion ?? "static");
  // The form state starts while the records are still loading; when the
  // loaded (or newly saved) revision arrives, take its values. React's
  // "adjust state during render" pattern - no effect, no extra paint.
  const loadedKey = current ? `${current.remediation_id}:${current.edit_revision}` : null;
  const [syncedKey, setSyncedKey] = useState(loadedKey);
  if (loadedKey !== syncedKey) {
    setSyncedKey(loadedKey);
    if (current?.edit) {
      setBox(current.edit.bounding_box.map(Math.round) as Box);
      setMethod(current.edit.method);
      if (current.edit.start_seconds != null) setStart(current.edit.start_seconds);
      if (current.edit.end_seconds != null) setEnd(current.edit.end_seconds);
      setMotion(current.edit.motion ?? "static");
    }
  }
  const [preview, setPreview] = useState<CorrectionPreview | null>(null);
  const act = useMutation({
    mutationFn: (fn: () => Promise<unknown>) => fn(),
    onSettled: () => void client.invalidateQueries({ queryKey: userKey(id, "remediations") }),
  });
  const previewing = useMutation({
    mutationFn: () => previewRemediation(current?.remediation_id ?? "", method, box),
    onSuccess: setPreview,
  });

  if (records.isPending) return <Skeleton className="h-16 w-full" />;
  if (records.isError) return <InlineError message={describeError(records.error)} />;

  const errorText = act.isError
    ? act.error instanceof ApiError && act.error.status === 409
      ? (act.error.detail ?? "This correction changed elsewhere. The latest state is shown.")
      : describeError(act.error)
    : null;

  if (!current) {
    return canAct ? (
      <div className="flex flex-col items-start gap-2">
        <Button
          variant="secondary"
          loading={act.isPending}
          onClick={() =>
            act.mutate(() =>
              proposeRemediation(videoId, finding.frame_number, finding.detection_index),
            )
          }
        >
          Propose a correction
        </Button>
        <InlineError message={errorText} />
      </div>
    ) : null;
  }

  const editable = canAct && current.state === "proposed";
  const savedMatches =
    current.edit !== null &&
    current.edit !== undefined &&
    current.edit.method === method &&
    JSON.stringify(current.edit.bounding_box.map(Math.round)) === JSON.stringify(box) &&
    current.edit.start_seconds === Number(start.toFixed(3)) &&
    current.edit.end_seconds === Number(end.toFixed(3)) &&
    (current.edit.motion ?? "static") === motion;
  const trackIncomplete =
    savedMatches && motion === "tracked" && current.edit?.track_covers_window === false;
  const save = (from = start, to = end) =>
    act.mutate(() =>
      editRemediation(current.remediation_id, {
        revision: current.edit_revision,
        method,
        bounding_box: box,
        start_seconds: Number(from.toFixed(3)),
        end_seconds: Number(to.toFixed(3)),
        motion,
      }),
    );

  return (
    <section aria-labelledby="correction-heading" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 id="correction-heading" className="type-h4">
          Correction
        </h3>
        <StatusIndicator tone={STATE_TONE[current.state] ?? "neutral"} label={current.stage} />
      </div>
      {current.error_summary ? (
        <p className="type-small text-danger">{current.error_summary}</p>
      ) : null}

      {editable || current.edit ? (
        <>
          <div role="radiogroup" aria-label="Correction method" className="flex flex-wrap gap-2">
            {METHODS.map((m) => (
              <label
                key={m.value}
                className="type-small border-control flex cursor-pointer items-center gap-2 rounded-sm border px-3 py-2 has-[:checked]:border-ink"
              >
                <input
                  type="radio"
                  name={`method-${current.remediation_id}`}
                  value={m.value}
                  checked={method === m.value}
                  disabled={!editable}
                  onChange={() => setMethod(m.value)}
                />
                {m.label}
              </label>
            ))}
          </div>
          <p className="type-small text-muted">{METHODS.find((m) => m.value === method)?.help}</p>
          {finding.frame_url ? (
            <RegionEditor
              src={finding.frame_url}
              box={box}
              onChange={setBox}
              disabled={!editable}
            />
          ) : null}
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="From (seconds)"
              type="number"
              min={0}
              step={0.1}
              value={String(start)}
              disabled={!editable}
              onChange={(e) => setStart(Number(e.target.value))}
            />
            <Input
              label="To (seconds)"
              type="number"
              min={0}
              step={0.1}
              value={String(end)}
              disabled={!editable}
              onChange={(e) => setEnd(Number(e.target.value))}
            />
          </div>
          <div role="radiogroup" aria-label="Region over time" className="flex flex-wrap gap-2">
            {MOTIONS.map((m) => (
              <label
                key={m.value}
                className="type-small border-control flex cursor-pointer items-center gap-2 rounded-sm border px-3 py-2 has-[:checked]:border-ink"
              >
                <input
                  type="radio"
                  name={`motion-${current.remediation_id}`}
                  value={m.value}
                  checked={motion === m.value}
                  disabled={!editable}
                  onChange={() => setMotion(m.value)}
                />
                {m.label}
              </label>
            ))}
          </div>
          <p className="type-small text-muted">{MOTIONS.find((m) => m.value === motion)?.help}</p>
          {current.edit?.motion === "tracked" && current.edit.track ? (
            <TrackSummary
              track={current.edit.track}
              covers={current.edit.track_covers_window !== false}
              onUseSpan={
                editable && current.edit.track_covers_window === false
                  ? () => {
                      const span = current.edit?.track;
                      if (!span) return;
                      setStart(span.start_t);
                      setEnd(span.end_t);
                      save(span.start_t, span.end_t);
                    }
                  : undefined
              }
            />
          ) : null}
        </>
      ) : null}

      {editable ? (
        <div className="flex flex-wrap gap-3">
          <Button
            variant="secondary"
            size="sm"
            loading={previewing.isPending}
            disabled={method === "overlay" && !current.has_asset}
            onClick={() => previewing.mutate()}
          >
            Preview on this frame
          </Button>
          <Button
            size="sm"
            variant="secondary"
            loading={act.isPending}
            disabled={savedMatches}
            onClick={() => save()}
          >
            {motion === "tracked" ? "Save and track" : "Save correction"}
          </Button>
          <Button
            size="sm"
            disabled={!savedMatches || trackIncomplete}
            loading={act.isPending}
            onClick={() =>
              act.mutate(() => approveRemediation(current.remediation_id, current.edit_revision))
            }
          >
            Approve this version
          </Button>
        </div>
      ) : null}
      {editable && !savedMatches ? (
        <p className="type-small text-muted">
          Save the correction, then approve exactly that version.
        </p>
      ) : null}
      {previewing.isError ? <InlineError message={describeError(previewing.error)} /> : null}
      {preview ? (
        <div className="grid grid-cols-2 gap-3">
          <figure>
            {/* eslint-disable-next-line @next/next/no-img-element -- media-token URL */}
            <img
              src={finding.frame_url ?? ""}
              alt="Before: the analysed frame"
              className="w-full"
            />
            <figcaption className="type-small text-muted">Before</figcaption>
          </figure>
          <figure>
            {/* eslint-disable-next-line @next/next/no-img-element -- inline preview image */}
            <img
              src={preview.image}
              alt="After: the correction applied to this frame"
              className="w-full"
            />
            <figcaption className="type-small text-muted">After (this frame only)</figcaption>
          </figure>
          <p className="type-small text-muted col-span-2">{preview.note}</p>
        </div>
      ) : null}

      {canAct && current.state === "approved" && current.needs_asset ? (
        <div className="flex flex-col gap-4">
          <label className="type-small flex flex-col gap-2">
            <span className="type-label">Replacement image (PNG or JPEG)</span>
            <input
              type="file"
              accept="image/png,image/jpeg"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) act.mutate(() => uploadReplacement(current.remediation_id, file));
              }}
            />
          </label>
          <GenerateReplacement
            disabled={act.isPending}
            onGenerate={(instruction) =>
              act.mutate(() => generateReplacement(current.remediation_id, instruction))
            }
            generating={act.isPending}
          />
        </div>
      ) : null}
      {current.state === "asset_ready" && current.asset_generation ? (
        <div className="flex flex-col gap-2">
          <p className="type-small text-ink-2">
            Generated on this machine by {current.asset_generation.model_id ?? "the local model"}{" "}
            from: “{current.asset_generation.instruction}”. It is a new image scaled over the
            region, not an inpainting of the frame. Preview it before building.
          </p>
          {canAct ? (
            <Button
              variant="secondary"
              size="sm"
              className="self-start"
              loading={previewing.isPending}
              onClick={() => previewing.mutate()}
            >
              Preview on this frame
            </Button>
          ) : null}
        </div>
      ) : null}
      {current.execution_requested &&
      (current.state === "approved" || current.state === "asset_ready") ? (
        <p role="status" className="type-small text-ink-2">
          Build requested; it will start shortly.
        </p>
      ) : null}
      {current.state === "verification_failed" ? (
        <p className="type-small text-danger">
          The corrected video was analysed in its own right and this issue is still reported. It is
          not compliant; try another correction, for example a solid mask or a larger region.
        </p>
      ) : null}
      {canAct && (current.state === "verification_failed" || current.state === "failed") ? (
        // A finished, unsuccessful correction stays on record; a new one starts fresh.
        <Button
          variant="secondary"
          size="sm"
          className="self-start"
          loading={act.isPending}
          onClick={() =>
            act.mutate(() =>
              proposeRemediation(videoId, finding.frame_number, finding.detection_index),
            )
          }
        >
          Try another correction
        </Button>
      ) : null}
      {canAct &&
      !current.execution_requested &&
      (current.state === "asset_ready" ||
        (current.state === "approved" && !current.needs_asset)) ? (
        <Button
          className="self-start"
          loading={act.isPending}
          onClick={() => act.mutate(() => buildCorrection(current.remediation_id))}
        >
          Build corrected video
        </Button>
      ) : null}
      {canAct && ["proposed", "approved", "asset_ready"].includes(current.state) ? (
        <Button
          variant="ghost"
          size="sm"
          className="self-start"
          disabled={act.isPending}
          onClick={() => act.mutate(() => cancelRemediation(current.remediation_id))}
        >
          Withdraw
        </Button>
      ) : null}

      <Output record={current} />
      <VerdictEvidence record={current} />
      {current.state === "verified" ? (
        <p className="type-small text-success">
          The corrected video was analysed in its own right and no violation was found at this
          point.
        </p>
      ) : ["applied", "verifying"].includes(current.state) ? (
        <p className="type-small text-ink-2">
          Built, not verified: the corrected video is being analysed. Rendering is not proof.
        </p>
      ) : null}
      <p className="type-small text-muted">
        Corrections conceal the region with hard edges for the chosen time. They do not inpaint or
        match grain. A fixed region stays put; “Follow the object” moves it along a tracked path and
        stops where tracking fails. A generated replacement is a new picture, not a repair of the
        frame.
      </p>
      <InlineError message={errorText} />
    </section>
  );
}
