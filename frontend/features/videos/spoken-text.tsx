"use client";

import type { ResultView } from "@/lib/api/videos";
import { formatTimecode } from "./format";

type Props = {
  transcript: ResultView["transcript"];
  onScreenText: ResultView["on_screen_text"];
  onSeek: (seconds: number) => void;
};

/**
 * What was said and what was written on screen (ADR 0020), each line a way
 * into the video. Engine scores are not shown: they are not probabilities,
 * and a number beside a line would read as certainty.
 */
export function SpokenAndOnScreenText({ transcript, onScreenText, onSeek }: Props) {
  const segments = transcript?.status === "transcribed" ? (transcript.segments ?? []) : [];
  const lines = onScreenText?.items ?? [];
  if (!segments.length && !lines.length) return null;
  return (
    <section aria-labelledby="speech-text-heading" className="flex flex-col gap-4">
      <h2 id="speech-text-heading" className="type-caption text-muted">
        Speech and on-screen text
      </h2>
      {segments.length ? (
        <div className="flex flex-col gap-2">
          <h3 className="type-small text-ink">Transcript (English, may contain errors)</h3>
          <ol aria-label="Transcript" className="border-rule flex flex-col border-t">
            {segments.map((s) => (
              <li key={`${s.start}:${s.end}`} className="border-rule border-b">
                <button
                  type="button"
                  onClick={() => onSeek(s.start)}
                  aria-label={`Play from ${formatTimecode(s.start)}: ${s.text}`}
                  className="hover:bg-sunken focus-visible:outline-focus grid w-full grid-cols-[4.5rem_minmax(0,1fr)] gap-3 py-2 text-left"
                >
                  <span className="type-data text-muted">{formatTimecode(s.start)}</span>
                  <span className="type-small text-ink-2">{s.text}</span>
                </button>
              </li>
            ))}
          </ol>
          {transcript?.truncated ? (
            <p className="type-small text-muted">The transcript was cut at its length limit.</p>
          ) : null}
        </div>
      ) : null}
      {lines.length ? (
        <details>
          <summary className="type-small text-ink cursor-pointer">
            Text recognised in analysed frames ({lines.length})
          </summary>
          <ol aria-label="On-screen text" className="border-rule mt-2 flex flex-col border-t">
            {lines.map((line) => (
              <li key={`${line.first_seen}:${line.text}`} className="border-rule border-b">
                <button
                  type="button"
                  onClick={() => onSeek(line.first_seen)}
                  aria-label={`Play from ${formatTimecode(line.first_seen)}: ${line.text}`}
                  className="hover:bg-sunken focus-visible:outline-focus grid w-full grid-cols-[4.5rem_minmax(0,1fr)_auto] gap-3 py-2 text-left"
                >
                  <span className="type-data text-muted">{formatTimecode(line.first_seen)}</span>
                  <span className="type-small text-ink-2 break-words">{line.text}</span>
                  <span className="type-data text-muted">
                    {line.frames === 1 ? "1 frame" : `${line.frames} frames`}
                  </span>
                </button>
              </li>
            ))}
          </ol>
          {onScreenText?.truncated ? (
            <p className="type-small text-muted">Only the first lines are listed.</p>
          ) : null}
        </details>
      ) : null}
    </section>
  );
}
