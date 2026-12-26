"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import type { Finding, ResultView } from "@/lib/api/videos";
import { cn } from "@/lib/utils/cn";
import { useElementSize } from "./evidence";
import { categoryLabel, formatTimecode } from "./format";

type Sampling = NonNullable<ResultView["sampling"]>;
type Audio = NonNullable<ResultView["audio"]>;
type Transcript = NonNullable<ResultView["transcript"]>;
type OnScreenText = NonNullable<ResultView["on_screen_text"]>;

/** What the transcript does and does not establish (ADR 0020). */
export function transcriptLine(transcript: Transcript | null | undefined): string {
  if (!transcript) return "Speech was not transcribed for this result.";
  if (transcript.status === "disabled") return "Speech is not transcribed on this deployment.";
  if (transcript.status === "failed") return "Speech could not be transcribed for this result.";
  if (transcript.status === "no_audio") return "No audio track, so no speech to transcribe.";
  const n = transcript.segments?.length ?? 0;
  return n
    ? `Speech transcribed in English on this server (${n} segment${n === 1 ? "" : "s"}). Transcription can miss or mishear words.`
    : "No speech was recognised. Quiet, overlapping or non-English speech can be missed.";
}

/** What text recognition covered (ADR 0020). */
export function onScreenTextLine(text: OnScreenText | null | undefined): string {
  if (!text)
    return "On-screen text was read only by the vision model within each analysed frame; dedicated text recognition did not run for this result.";
  const n = text.items?.length ?? 0;
  const failed = text.frames_failed ? ` It failed on ${text.frames_failed} frame(s).` : "";
  return `Text recognition read ${text.frames_read} analysed frame(s) and found ${n} distinct line${n === 1 ? "" : "s"}. Small, stylised, blurred or moving text can be missed, and only analysed frames are read.${failed}`;
}

const pct = (t: number, duration: number) => `${Math.max(0, Math.min(100, (t / duration) * 100))}%`;

/** Plain-words coverage: what was analysed, the largest blind gap, and what is not analysed at all. */
export function coverageSummary(
  sampling: Sampling | null | undefined,
  audio: Audio | null | undefined,
  hasAudio: boolean | undefined,
  transcript?: Transcript | null,
  onScreenText?: OnScreenText | null,
): string[] {
  const lines: string[] = [];
  if (sampling) {
    const total = sampling.fixed + sampling.scene + (sampling.text ?? 0);
    lines.push(
      `${total} frames analysed: ${sampling.fixed} on the regular grid${
        sampling.scene ? `, ${sampling.scene} at detected scene changes` : ""
      }${sampling.text ? `, ${sampling.text} added because listed text was read between samples` : ""}. The longest stretch with no analysed frame is ${sampling.max_gap_seconds.toFixed(1)} s; anything shorter can fall between samples.`,
    );
    if (sampling.text_probe)
      lines.push(
        `Between samples, the words listed in your policy were also looked for ${sampling.text_probe.fps} times a second${
          sampling.text_probe.complete ? "" : ", but not to the end of the video"
        }. Logos and objects without readable text were not.`,
      );
  } else {
    lines.push("Coverage details were not recorded for this result.");
  }
  if (hasAudio === false) lines.push("No audio track.");
  else {
    lines.push(
      audio
        ? `Sound for ${audio.audible_seconds.toFixed(1)} s, silence for ${audio.silent_seconds.toFixed(1)} s.`
        : "Audio was not measured.",
    );
    lines.push(transcriptLine(transcript));
  }
  lines.push(onScreenTextLine(onScreenText));
  return lines;
}

const TARGET = 24; // px, the smallest touch target (WCAG 2.5.8)

/** One 24 px target per cluster of marks, so no two targets ever overlap. */
export function groupMarks(ordered: Finding[], duration: number, width: number) {
  const groups: { centre: number; findings: Finding[] }[] = [];
  for (const finding of ordered) {
    const x = (Math.min(finding.timestamp, duration) / duration) * width;
    const centre = Math.max(TARGET / 2, Math.min(width - TARGET / 2, x));
    const last = groups[groups.length - 1];
    if (last && centre - last.centre < TARGET) last.findings.push(finding);
    else groups.push({ centre, findings: [finding] });
  }
  return groups;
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
  const [track, size] = useElementSize<HTMLDivElement>();
  const width = size.width || 320;
  const marks = groupMarks(ordered, duration, width);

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
                  s.reason !== "fixed" ? "bg-viewer-text h-3" : "bg-viewer-dim h-2",
                )}
                style={{ left: pct(s.timestamp, duration) }}
              />
            ))}
          </div>
        ) : null}
        <div
          ref={track}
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
          {marks.map(({ centre, findings: group }) => {
            const first = group[0]!;
            const last = group[group.length - 1]!;
            const current = group.findIndex((f) => f.finding_id === selected?.finding_id);
            const from = formatTimecode(first.timestamp);
            const to = formatTimecode(last.timestamp);
            return (
              <button
                key={first.finding_id}
                type="button"
                onClick={() => onSelect(group[(current + 1) % group.length]!)}
                aria-label={
                  group.length === 1
                    ? `${label(first) || categoryLabel(first.category_key)} at ${from}`
                    : `${group.length} findings ${from === to ? `at ${from}` : `from ${from} to ${to}`}`
                }
                aria-pressed={current >= 0}
                className="focus-visible:outline-viewer-focus absolute top-0 h-6 w-6 -translate-x-1/2"
                style={{ left: pct(centre, width) }}
              >
                {group.map((f) => (
                  <span
                    key={f.finding_id}
                    aria-hidden="true"
                    className={cn(
                      "absolute top-0 h-6 w-1 -translate-x-1/2",
                      f.finding_id === selected?.finding_id
                        ? "bg-viewer-text z-10"
                        : "bg-viewer-finding",
                    )}
                    style={{ left: `${(f.timestamp / duration) * width - centre + TARGET / 2}px` }}
                  />
                ))}
              </button>
            );
          })}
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
        Ticks above the line are analysed frames (taller: added at a scene change or where listed
        text was read); the band below is sound, with gaps where it is silent.
      </p>
    </div>
  );
}
