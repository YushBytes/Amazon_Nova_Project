/**
 * Where a finding's box sits on screen.
 *
 * The model reports `[ymin, xmin, ymax, xmax]` normalized to 0-1000 over the
 * FRAME it saw. The frame is shown with `object-fit: contain` inside a box of
 * any shape, so it is letterboxed (bars top/bottom) or pillarboxed (bars
 * left/right). The overlay must be placed over the CONTENT rectangle, not the
 * element - otherwise every box drifts into the bars. This computes that
 * rectangle and maps the box into it, as percentages of the element.
 */

export interface Rect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** The content rectangle of a `contain`-fitted media of size (mw, mh) in a box (bw, bh). */
export function containRect(mw: number, mh: number, bw: number, bh: number): Rect | null {
  if (!(mw > 0 && mh > 0 && bw > 0 && bh > 0)) return null;
  const scale = Math.min(bw / mw, bh / mh);
  const width = mw * scale;
  const height = mh * scale;
  return { left: (bw - width) / 2, top: (bh - height) / 2, width, height };
}

/**
 * The box as percentages of the element, or null when it cannot be placed
 * truthfully (no box, a malformed one, or unknown media dimensions). Never a
 * guessed position.
 */
export function boxToPercent(
  box: readonly number[] | null | undefined,
  media: { width: number; height: number } | null,
  element: { width: number; height: number },
): Rect | null {
  if (!box || box.length !== 4 || !media) return null;
  const [ymin, xmin, ymax, xmax] = box as readonly [number, number, number, number];
  if ([ymin, xmin, ymax, xmax].some((v) => !Number.isFinite(v) || v < 0 || v > 1000)) return null;
  if (!(ymax > ymin && xmax > xmin)) return null;
  const content = containRect(media.width, media.height, element.width, element.height);
  if (!content) return null;
  const px = {
    left: content.left + (xmin / 1000) * content.width,
    top: content.top + (ymin / 1000) * content.height,
    width: ((xmax - xmin) / 1000) * content.width,
    height: ((ymax - ymin) / 1000) * content.height,
  };
  return {
    left: (px.left / element.width) * 100,
    top: (px.top / element.height) * 100,
    width: (px.width / element.width) * 100,
    height: (px.height / element.height) * 100,
  };
}
