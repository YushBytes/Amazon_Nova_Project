import { boxToPercent, containRect } from "./geometry";
import {
  confidenceLabel,
  formatBytes,
  formatTimecode,
  jobStatus,
  measuredProgress,
  severityLabel,
} from "./format";
import type { JobView } from "@/lib/api/videos";

const job = (over: Partial<JobView>): JobView => ({
  state: "analyzing",
  stage: "Analyzing frames",
  is_terminal: false,
  is_active: true,
  attempt: 1,
  max_attempts: 3,
  recovered_count: 0,
  retry_available: false,
  ...over,
});

describe("evidence geometry", () => {
  it("fills the element when the aspect ratios match", () => {
    expect(containRect(1600, 900, 800, 450)).toEqual({ left: 0, top: 0, width: 800, height: 450 });
  });

  it("letterboxes a wide frame in a tall box (bars top and bottom)", () => {
    const rect = containRect(1600, 900, 400, 400);
    expect(rect).toEqual({ left: 0, top: 87.5, width: 400, height: 225 });
  });

  it("pillarboxes a portrait frame in a wide box (bars left and right)", () => {
    expect(containRect(360, 640, 1600, 900)).toEqual({
      left: 546.875,
      top: 0,
      width: 506.25,
      height: 900,
    });
  });

  it("places a box over the content, not over the bars", () => {
    // Full-frame box on a letterboxed frame: covers the content rect exactly.
    const rect = boxToPercent(
      [0, 0, 1000, 1000],
      { width: 1600, height: 900 },
      {
        width: 400,
        height: 400,
      },
    );
    expect(rect).toEqual({ left: 0, top: 21.875, width: 100, height: 56.25 });
  });

  it("maps [ymin, xmin, ymax, xmax] in that order", () => {
    const rect = boxToPercent(
      [100, 500, 300, 900],
      { width: 1000, height: 1000 },
      {
        width: 1000,
        height: 1000,
      },
    );
    expect(rect).toEqual({ left: 50, top: 10, width: 40, height: 20 });
  });

  it.each([
    [null],
    [[1, 2, 3]],
    [[500, 100, 200, 900]], // inverted
    [[0, 0, 1001, 10]], // out of range
    [[0, Number.NaN, 10, 10]],
  ])("refuses to place an unusable box %j", (box) => {
    expect(boxToPercent(box, { width: 10, height: 10 }, { width: 10, height: 10 })).toBeNull();
  });

  it("refuses to guess when the frame size is unknown", () => {
    expect(boxToPercent([0, 0, 10, 10], null, { width: 10, height: 10 })).toBeNull();
  });
});

describe("formatting", () => {
  it("formats bytes and says when a size is not reported", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1_536_000)).toBe("1.5 MB");
    expect(formatBytes(null)).toBe("Not reported");
  });

  it("formats sampling times", () => {
    expect(formatTimecode(7)).toBe("0:07");
    expect(formatTimecode(3723)).toBe("1:02:03");
  });

  it("never invents a severity or a probability", () => {
    expect(severityLabel(null)).toBe("Not reported");
    expect(severityLabel("high")).toBe("High");
    expect(confidenceLabel(undefined)).toBe("Not reported");
    expect(confidenceLabel(0.9)).toBe("0.90 (model-reported, uncalibrated)");
    expect(confidenceLabel(0.9)).not.toContain("%");
  });
});

describe("job status", () => {
  it("distinguishes a failed re-run from a failed first analysis", () => {
    expect(jobStatus(job({ state: "failed", is_terminal: true }), true).label).toBe(
      "Re-run failed",
    );
    expect(jobStatus(job({ state: "failed", is_terminal: true }), false).label).toBe(
      "Analysis failed",
    );
  });

  it("shows no progress until the frame total is known", () => {
    expect(measuredProgress(job({ state: "extracting" }))).toBeNull();
    expect(measuredProgress(job({ frames_extracted: null }))).toBeNull();
    expect(
      measuredProgress(job({ frames_extracted: 10, frames_audited: 3, frames_failed: 1 })),
    ).toEqual({ done: 4, total: 10 });
  });
});
