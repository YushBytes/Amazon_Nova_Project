"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import type { Finding, ResultView } from "@/lib/api/videos";
import { cn } from "@/lib/utils/cn";
import { categoryLabel, formatTimecode } from "./format";

type Sampling = NonNullable<ResultView["sampling"]>;
type Audio = NonNullable<ResultView["audio"]>;

const pct = (t: number, duration: number) => `${Math.max(0, Math.min(100, (t / duration) * 100))}%`;

/** Plain-words coverage: what was analysed, the largest blind gap, and what is not analysed at all. */
export function coverageSummary(
  sampling: Sampling | null | undefined,
  audio: Audio | null | undefined,
  hasAudio: boolean | undefined,
): string[] {
  const lines: string[] = [];
  if (sampling) {
    const total = sampling.fixed + sampling.scene;
    lines.push(
      `${total} frames analysed: ${sampling.fixed} on the regular grid${
        sampling.scene ? `, ${sampling.scene} at detected scene changes` : ""
      }. The longest stretch with no analysed frame is ${sampling.max_gap_seconds.toFixed(1)} s; anything shorter can fall between samples.`,
    );
  } else {
    lines.push("Coverage details were not recorded for this result.");
  }
  if (hasAudio === false) lines.push("No audio track.");
  else if (audio)
    lines.push(
      `Sound for ${audio.audible_seconds.toFixed(1)} s, silence for ${audio.silent_seconds.toFixed(1)} s. Sound is detected, not understood: speech is not transcribed.`,
    );
  else lines.push("Audio was not measured. Speech is not transcribed.");
  lines.push(
    "On-screen text is read only by the vision model within each analysed frame; there is no dedicated OCR.",
  );
  return lines;
}

export function EvidenceTimeline({
  duration,
  findings,
  selected,
  onSelect,
  sampling,
  audio,
  hasAudio,
  time,
  label,
}: {
  duration: number;
  findings: Finding[];
  selected: Finding | null;
  onSelect: (finding: Finding) => void;
  sampling: Sampling | null | undefined;
  audio: Audio | null | undefined;
  hasAudio: boolean | undefined;
  time: number;
  label: (finding: Finding) => string;
}) {
  const ordered = [...findings].sort((a, b) => a.timestamp - b.timestamp);
  const at = selected ? ordered.findIndex((f) => f.finding_id === selected.finding_id) : -1;
  const step = (delta: number) => {
    if (!ordered.length) return;
    const next =
      at < 0
        ? delta > 0
          ? 0
          : ordered.length - 1
        : (at + delta + ordered.length) % ordered.length;
    const target = ordered[next];
    if (target) onSelect(target);
  };
  const silent = audio?.silent_segments ?? [];

  return (
    <div className="bg-viewer-raised flex flex-col gap-2 px-3 py-2">
      <div className="flex items-center justify-between gap-3">
        <p className="type-caption text-viewer-muted">Evidence timeline</p>
        {ordered.length ? (
          <span className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => step(-1)}
              aria-label="Previous finding"
              className="text-viewer-text hover:bg-viewer focus-visible:outline-viewer-focus grid size-8 place-items-center"
            >
              <ChevronLeft aria-hidden="true" className="size-4" strokeWidth={1.5} />
            </button>
            <button
              type="button"
              onClick={() => step(1)}
              aria-label="Next finding"
              className="text-viewer-text hover:bg-viewer focus-visible:outline-viewer-focus grid size-8 place-items-center"
            >
              <ChevronRight aria-hidden="true" className="size-4" strokeWidth={1.5} />
            </button>
          </span>
        ) : null}
      </div>

      <div className="relative flex flex-col gap-1.5">
        <div
          aria-hidden="true"
          className="bg-viewer-text pointer-events-none absolute top-0 bottom-0 z-10 w-px"
          style={{ left: pct(time, duration) }}
        />
        {sampling?.samples?.length ? (
          <div className="relative h-3" aria-hidden="true" title="Analysed frames">
            {sampling.samples.map((s) => (
              <span
                key={`${s.timestamp}:${s.reason}`}
                className={cn(
                  "absolute bottom-0 w-px -translate-x-1/2",
                  s.reason === "scene" ? "bg-viewer-text h-3" : "bg-viewer-dim h-2",
                )}
                style={{ left: pct(s.timestamp, duration) }}
              />
            ))}
          </div>
        ) : null}
        <div
          className="relative h-6"
          role="group"
          aria-label="Findings: use the arrow keys or the buttons to move between them"
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") {
              e.preventDefault();
              step(1);
            } else if (e.key === "ArrowLeft") {
              e.preventDefault();
              step(-1);
            }
          }}
        >
          <div aria-hidden="true" className="bg-viewer-rule absolute top-1/2 h-px w-full" />
          {ordered.map((finding) => (
            <button
              key={finding.finding_id}
              type="button"
              onClick={() => onSelect(finding)}
              aria-label={`${label(finding) || categoryLabel(finding.category_key)} at ${formatTimecode(finding.timestamp)}`}
              aria-pressed={selected?.finding_id === finding.finding_id}
              className={cn(
                "absolute top-0 h-6 w-2 -translate-x-1/2",
                selected?.finding_id === finding.finding_id
                  ? "bg-viewer-text"
                  : "bg-viewer-finding",
              )}
              style={{ left: pct(finding.timestamp, duration) }}
            />
          ))}
        </div>
        {hasAudio && audio ? (
          <div
            className="bg-viewer-dim relative h-1.5"
            aria-hidden="true"
            title="Sound (filled) and silence (gaps)"
          >
            {silent.map(([s, e]) => (
              <span
                key={`${s}-${e}`}
                className="bg-viewer-raised absolute top-0 h-full"
                style={{ left: pct(s ?? 0, duration), width: pct((e ?? 0) - (s ?? 0), duration) }}
              />
            ))}
          </div>
        ) : null}
      </div>
      <p className="type-data text-viewer-dim flex justify-between">
        <span>0:00</span>
        <span>{formatTimecode(duration)}</span>
      </p>
      <p className="type-small text-viewer-muted">
        Ticks above the line are analysed frames (taller: scene changes); the band below is sound,
        with gaps where it is silent.
      </p>
    </div>
  );
}
