/**
 * The dark viewer surface (DESIGN.md §2.2) showing an ILLUSTRATIVE frame.
 * Nothing here is a real video or a real detection, and it says so visibly.
 * The box position is the real schema: [ymin, xmin, ymax, xmax], 0–1000.
 */
const BOX = { ymin: 180, xmin: 560, ymax: 620, xmax: 780 } as const;
const MARKERS = [12, 38, 56, 81] as const; // percent along the timeline

export function ViewerIllustration() {
  return (
    <figure className="viewer bg-viewer text-viewer-text flex flex-col">
      <div className="border-viewer-rule type-caption text-viewer-muted flex items-center justify-between border-b px-4 py-2.5">
        <span>Illustrative · review</span>
        <span aria-hidden="true" className="type-data normal-case">
          00:00:03
        </span>
      </div>

      <div className="relative aspect-video overflow-hidden" aria-hidden="true">
        {/* The one gradient DESIGN.md permits: an illustrative scene inside a viewer frame. */}
        <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_70%_40%,#2a2f38_0%,#14161a_55%,#0b0c0e_100%)]" />
        <div className="absolute inset-x-0 top-[72%] h-px bg-[#ecedee14]" />
        <div className="absolute bottom-0 left-[20%] h-[68%] w-[14%] bg-[radial-gradient(circle_at_50%_14%,#3b3f47_0_11%,transparent_11.5%),radial-gradient(ellipse_at_50%_100%,#2a2d33_0_48%,transparent_49%)]" />
        <div className="absolute top-[24%] left-[58.5%] h-[34%] w-[17%] bg-[linear-gradient(160deg,#6b7280,#2b3038)]" />
        <div className="absolute inset-[7%_5%] border border-dashed border-[#ecedee2e]" />
        <div
          className="border-viewer-finding bg-accent-soft absolute border-[1.5px]"
          style={{
            top: `${BOX.ymin / 10}%`,
            left: `${BOX.xmin / 10}%`,
            height: `${(BOX.ymax - BOX.ymin) / 10}%`,
            width: `${(BOX.xmax - BOX.xmin) / 10}%`,
          }}
        >
          <span className="type-caption bg-viewer-finding text-viewer absolute -top-6 right-[-1.5px] px-1.5 py-1 whitespace-nowrap sm:right-auto sm:left-[-1.5px]">
            Finding · illustrative
          </span>
        </div>
        <p className="type-data text-viewer-text absolute bottom-[8%] left-[5%] flex flex-wrap gap-x-4">
          <span>FRAME 3</span>
          <span>1 FPS</span>
          <span className="hidden sm:inline">
            BOX [{BOX.ymin},{BOX.xmin},{BOX.ymax},{BOX.xmax}]
          </span>
        </p>
      </div>

      <div className="border-viewer-rule border-t px-4 pt-3 pb-3" aria-hidden="true">
        <div className="relative h-6 bg-[repeating-linear-gradient(90deg,#2e333b_0_1px,transparent_1px_2.5%)]">
          {MARKERS.map((left) => (
            <span
              key={left}
              className="bg-viewer-finding absolute inset-y-0 w-0.5"
              style={{ left: `${left}%` }}
            />
          ))}
          <span className="bg-viewer-text absolute -inset-y-1 w-px" style={{ left: "56%" }} />
        </div>
        <div className="type-data text-viewer-dim mt-2 flex justify-between">
          <span>00:00</span>
          <span>markers illustrative</span>
          <span>00:24</span>
        </div>
      </div>

      <figcaption className="sr-only">
        Illustrative example of the NovaFlow review view: a video frame with one outlined region
        labelled as a finding, and a timeline with markers. No real video or detection is shown.
      </figcaption>
    </figure>
  );
}
