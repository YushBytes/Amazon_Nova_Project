"use client";

import { useEffect, useRef, useState } from "react";
import type { Finding } from "@/lib/api/videos";
import { boxToPercent } from "./geometry";
import { categoryLabel, formatTimecode } from "./format";

/** Tracks an element's rendered size (for placing overlays over its content). */
export function useElementSize<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver((entries) => {
      const box = entries[0]?.contentRect;
      if (box) setSize({ width: box.width, height: box.height });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, size] as const;
}

/**
 * A finding's region drawn over media shown with `object-fit: contain`.
 * Placed over the media's content rectangle (geometry.ts), so it stays on the
 * evidence when the frame is letterboxed or pillarboxed.
 */
export function FindingBox({
  finding,
  media,
  element,
}: {
  finding: Finding;
  media: { width: number; height: number } | null;
  element: { width: number; height: number };
}) {
  const rect = boxToPercent(finding.bounding_box, media, element);
  if (!rect) return null;
  return (
    <div
      data-testid="finding-box"
      aria-hidden="true"
      className="border-viewer-finding bg-accent-soft pointer-events-none absolute border-[1.5px]"
      style={{
        left: `${rect.left}%`,
        top: `${rect.top}%`,
        width: `${rect.width}%`,
        height: `${rect.height}%`,
      }}
    >
      {/* Anchored to the side with room, so the label never runs off-frame. */}
      <span
        className={`type-caption bg-viewer text-viewer-finding absolute px-1 whitespace-nowrap ${
          rect.left + rect.width / 2 > 50 ? "right-0" : "left-0"
        } ${rect.top < 8 ? "top-full" : "-top-5"}`}
      >
        {categoryLabel(finding.category_key)} · {formatTimecode(finding.timestamp)}
      </span>
    </div>
  );
}

/** The exact frame the model analysed, with the selected finding's region. */
export function AnalysedFrame({ finding }: { finding: Finding }) {
  const [ref, size] = useElementSize<HTMLDivElement>();
  const [natural, setNatural] = useState<{ width: number; height: number } | null>(null);
  const media =
    natural ??
    (finding.frame_width && finding.frame_height
      ? { width: finding.frame_width, height: finding.frame_height }
      : null);
  if (!finding.frame_url) return null;
  return (
    <figure className="flex flex-col gap-2">
      <div
        ref={ref}
        className="bg-viewer relative max-h-[60vh] w-full overflow-hidden"
        style={{ aspectRatio: media ? `${media.width} / ${media.height}` : "16 / 9" }}
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- token-scoped API image */}
        <img
          src={finding.frame_url}
          alt={`Analysed frame at ${formatTimecode(finding.timestamp)}`}
          className="size-full object-contain"
          onLoad={(event) =>
            setNatural({
              width: event.currentTarget.naturalWidth,
              height: event.currentTarget.naturalHeight,
            })
          }
        />
        <FindingBox finding={finding} media={media} element={size} />
      </div>
      <figcaption className="type-small text-ink-2">
        The frame sampled at {formatTimecode(finding.timestamp)} and sent to the model.
        {finding.bounding_box ? "" : " The model reported no single location for this finding."}
      </figcaption>
    </figure>
  );
}
