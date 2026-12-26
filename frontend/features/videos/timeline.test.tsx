import { fireEvent, render, screen } from "@testing-library/react";
import { EvidenceTimeline, coverageSummary, groupMarks } from "./timeline";
import type { Finding } from "@/lib/api/videos";

const finding = (id: string, t: number): Finding => ({
  finding_id: id,
  frame_number: Math.round(t),
  detection_index: 0,
  timestamp: t,
  category: "x",
  category_key: "competitor_branding",
  description: "",
});

const sampling = {
  profile: "adaptive" as const,
  fixed: 4,
  scene: 2,
  max_gap_seconds: 1,
  samples: [
    { timestamp: 0, reason: "fixed" as const },
    { timestamp: 1.32, reason: "scene" as const },
  ],
};

describe("evidence timeline", () => {
  it("steps between findings with the arrow keys and the buttons", () => {
    const onSelect = vi.fn();
    const items = [finding("b", 3), finding("a", 1)];
    render(
      <EvidenceTimeline
        duration={4}
        findings={items}
        selected={items[1] ?? null}
        onSelect={onSelect}
        sampling={sampling}
        audio={null}
        hasAudio={false}
        time={0}
        label={() => "Rival logo"}
      />,
    );
    const group = screen.getByRole("group", { name: /^Findings/ });
    fireEvent.keyDown(group, { key: "ArrowRight" });
    expect(onSelect).toHaveBeenLastCalledWith(expect.objectContaining({ finding_id: "b" }));
    fireEvent.click(screen.getByRole("button", { name: "Previous finding" }));
    expect(onSelect).toHaveBeenLastCalledWith(expect.objectContaining({ finding_id: "b" }));
    expect(screen.getByRole("button", { name: "Rival logo at 0:01" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });
});

describe("timeline marks", () => {
  it("never places two targets closer than 24 px, and keeps every finding", () => {
    const items = [0, 0.5, 1, 5, 9, 9.9, 10].map((t, i) => finding(`f${i}`, t));
    for (const width of [150, 320, 900]) {
      const groups = groupMarks(items, 10, width);
      const centres = groups.map((g) => g.centre);
      centres.slice(1).forEach((c, i) => expect(c - centres[i]!).toBeGreaterThanOrEqual(24));
      expect(centres[0]).toBeGreaterThanOrEqual(12);
      expect(centres.at(-1)).toBeLessThanOrEqual(width - 12);
      expect(groups.flatMap((g) => g.findings)).toEqual(items);
    }
  });

  it("names a shared target and steps through it", () => {
    const onSelect = vi.fn();
    const items = [finding("a", 4), finding("b", 5)];
    render(
      <EvidenceTimeline
        duration={60}
        findings={items}
        selected={items[0] ?? null}
        onSelect={onSelect}
        sampling={sampling}
        audio={null}
        hasAudio={false}
        time={0}
        label={() => "Rival logo"}
      />,
    );
    const target = screen.getByRole("button", { name: "2 findings from 0:04 to 0:05" });
    expect(target).toHaveAttribute("aria-pressed", "true");
    // Relative, so a narrowing window never leaves a mark outside the page.
    expect(target.style.left).toMatch(/%$/);
    fireEvent.click(target);
    expect(onSelect).toHaveBeenLastCalledWith(expect.objectContaining({ finding_id: "b" }));
  });
});

describe("coverage summary", () => {
  it("says that text between samples was checked, and that logos were not", () => {
    const lines = coverageSummary(
      { ...sampling, text: 1, text_probe: { fps: 4, complete: false } },
      null,
      false,
    );
    expect(lines[0]).toMatch(/7 frames analysed.*1 added because listed text was read/);
    expect(lines[1]).toMatch(/4 times a second, but not to the end of the video/);
    expect(lines[1]).toMatch(/Logos and objects without readable text were not/);
  });

  it("states what was analysed, the blind gap, and what is never analysed", () => {
    const lines = coverageSummary(
      sampling,
      { silent_segments: [[2, 4]], silent_seconds: 2, audible_seconds: 2, method: "m" },
      true,
    );
    expect(lines[0]).toMatch(
      /6 frames analysed: 4 on the regular grid, 2 at detected scene changes/,
    );
    expect(lines[0]).toMatch(/longest stretch with no analysed frame is 1.0 s/);
    expect(lines[1]).toMatch(/Sound for 2.0 s, silence for 2.0 s/);
    expect(lines[2]).toMatch(/Speech was not transcribed for this result/);
    expect(lines[3]).toMatch(/dedicated text recognition did not run/);
  });

  it("describes a transcript and recognised text without claiming completeness", () => {
    const lines = coverageSummary(
      sampling,
      null,
      true,
      {
        status: "transcribed",
        segments: [{ start: 0, end: 2, text: "Try Northwind Cola." }],
      },
      { engine: "rapidocr", frames_read: 6, frames_failed: 1, items: [] },
    );
    expect(lines).toContain(
      "Speech transcribed in English on this server (1 segment). Transcription can miss or mishear words.",
    );
    expect(lines.at(-1)).toMatch(/read 6 analysed frame\(s\) and found 0 distinct lines/);
    expect(lines.at(-1)).toMatch(/failed on 1 frame/);
    expect(
      coverageSummary(sampling, null, true, { status: "transcribed", segments: [] }),
    ).toContain(
      "No speech was recognised. Quiet, overlapping or non-English speech can be missed.",
    );
    expect(coverageSummary(sampling, null, true, { status: "disabled" })).toContain(
      "Speech is not transcribed on this deployment.",
    );
  });

  it("is honest when nothing was recorded", () => {
    const lines = coverageSummary(null, null, undefined);
    expect(lines[0]).toMatch(/not recorded/);
    expect(lines[1]).toMatch(/Audio was not measured/);
  });

  it("says when there is no audio track", () => {
    expect(coverageSummary(sampling, null, false)).toContain("No audio track.");
  });
});
