import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SpokenAndOnScreenText } from "./spoken-text";

describe("speech and on-screen text", () => {
  it("lists transcript and recognised text, and each line seeks the video", async () => {
    const onSeek = vi.fn();
    render(
      <SpokenAndOnScreenText
        transcript={{
          status: "transcribed",
          model: "whisper-base.en@3d3d5de",
          language: "en",
          segments: [
            { start: 0.4, end: 2.1, text: "Try Northwind Cola today.", avg_logprob: -0.3 },
            { start: 2.1, end: 5.8, text: "Guaranteed.", avg_logprob: -0.2 },
          ],
        }}
        onScreenText={{
          engine: "rapidocr-3.10.1/PP-OCRv6-small",
          frames_read: 6,
          frames_failed: 0,
          items: [
            { text: "NORTHWIND COLA", first_seen: 1, last_seen: 5, frames: 5, confidence: 0.98 },
          ],
        }}
        onSeek={onSeek}
      />,
    );
    const transcript = screen.getByRole("list", { name: "Transcript" });
    await userEvent.click(
      within(transcript).getByRole("button", { name: "Play from 0:02: Guaranteed." }),
    );
    expect(onSeek).toHaveBeenCalledWith(2.1);
    const text = screen.getByRole("list", { name: "On-screen text" });
    await userEvent.click(within(text).getByRole("button", { name: /NORTHWIND COLA/ }));
    expect(onSeek).toHaveBeenLastCalledWith(1);
    expect(within(text).getByText("5 frames")).toBeInTheDocument();
    // Engine scores are not probabilities: never rendered.
    expect(screen.queryByText(/0\.98|98%|%/)).not.toBeInTheDocument();
    expect(screen.getByText(/may contain errors/)).toBeInTheDocument();
  });

  it("renders nothing when there is nothing to show (coverage explains why)", () => {
    const { container } = render(
      <SpokenAndOnScreenText
        transcript={{ status: "disabled", segments: [] }}
        onScreenText={null}
        onSeek={() => {}}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
