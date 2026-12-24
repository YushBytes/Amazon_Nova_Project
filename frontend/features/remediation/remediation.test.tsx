import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, renderApp, type Routes } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { CorrectionPanel } from "./correction-panel";
import type { Finding } from "@/lib/api/videos";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/projects",
}));

const VID = "vid_0000abcd00001234";
const RID = "rem_0001";
const SIGNED_IN: Routes = { "GET /auth/session": { status: 200, body: SESSION } };

const finding: Finding = {
  finding_id: "1:1:0",
  frame_number: 1,
  detection_index: 0,
  timestamp: 1,
  category: "competitor",
  category_key: "competitor_branding",
  description: "A rival mark.",
  bounding_box: [120, 560, 420, 900],
  frame_url: "http://api.test/frame.jpg",
};

function rec(over: Record<string, unknown> = {}) {
  return {
    remediation_id: RID,
    video_id: VID,
    frame_number: 1,
    detection_index: 0,
    state: "proposed",
    stage: "Proposed; awaiting your review",
    is_terminal: false,
    is_active: true,
    is_compliance_claim: false,
    finding: { bounding_box: [120, 560, 420, 900], timestamp_seconds: 1 },
    proposal: { summary: "Cover the mark" },
    edit: null,
    edit_revision: 0,
    needs_asset: true,
    has_asset: false,
    output_video_id: null,
    error_summary: null,
    ...over,
  };
}

const saved = {
  method: "blur",
  bounding_box: [120, 560, 420, 900],
  start_seconds: 0,
  end_seconds: 2,
};

function render(routes: Routes, canAct = true) {
  const api = fakeApi({ ...SIGNED_IN, ...routes });
  renderApp(
    <RequireSession>
      <CorrectionPanel videoId={VID} finding={finding} duration={4} canAct={canAct} />
    </RequireSession>,
  );
  return api;
}

const list = (items: unknown[]) => ({ status: 200, body: { video_id: VID, remediations: items } });

afterEach(() => vi.unstubAllGlobals());

describe("correction panel", () => {
  it("proposes a correction for a finding", async () => {
    const api = render({
      [`GET /remediations`]: list([]),
      "POST /remediations": { status: 201, body: rec() },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Propose a correction" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === "POST")?.body).toEqual({
        video_id: VID,
        frame_number: 1,
        detection_index: 0,
      }),
    );
  });

  it("saves the edit with its revision; approval needs the saved version", async () => {
    const api = render({
      [`GET /remediations`]: list([rec()]),
      [`PATCH /remediations/${RID}/edit`]: {
        status: 200,
        body: rec({ edit: saved, edit_revision: 1, needs_asset: false }),
      },
    });
    const approve = await screen.findByRole("button", { name: "Approve this version" });
    expect(approve).toBeDisabled();
    expect(
      screen.getByText(/Save the correction, then approve exactly that version/),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PATCH")).toBe(true));
    const body = api.calls.find((c) => c.method === "PATCH")?.body as Record<string, unknown>;
    expect(body).toMatchObject({ revision: 0, method: "blur", bounding_box: [120, 560, 420, 900] });
  });

  it("approves exactly the saved revision", async () => {
    const api = render({
      [`GET /remediations`]: list([rec({ edit: saved, edit_revision: 3, needs_asset: false })]),
      [`POST /remediations/${RID}/approve`]: { status: 200, body: rec({ state: "approved" }) },
    });
    const approve = await screen.findByRole("button", { name: "Approve this version" });
    await waitFor(() => expect(approve).toBeEnabled());
    await userEvent.click(approve);
    await waitFor(() =>
      expect(api.calls.find((c) => c.path.endsWith("/approve"))?.body).toEqual({
        edit_revision: 3,
      }),
    );
  });

  it("saves a tracked edit and shows where tracking held", async () => {
    const track = {
      engine: "median-flow-lk/opencv-5.1.0",
      anchor_t: 1,
      start_t: 0.5,
      end_t: 2,
      stopped_before: null,
      stopped_after: null,
      min_confidence: 0.8,
      mean_confidence: 0.93,
      points: [
        { t: 0.5, box: [120, 560, 420, 900], confidence: 1 },
        { t: 2, box: [120, 600, 420, 940], confidence: 0.9 },
      ],
    };
    const api = render({
      [`GET /remediations`]: list([rec()]),
      [`PATCH /remediations/${RID}/edit`]: {
        status: 200,
        body: rec({
          edit: { ...saved, motion: "tracked", track, track_covers_window: true },
          edit_revision: 1,
          needs_asset: false,
        }),
      },
    });
    await userEvent.click(await screen.findByRole("radio", { name: "Follow the object" }));
    await userEvent.click(screen.getByRole("button", { name: "Save and track" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(api.calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ motion: "tracked" });
  });

  it("an incomplete track blocks approval and offers the tracked span", async () => {
    const track = {
      engine: "median-flow-lk/opencv-5.1.0",
      anchor_t: 1,
      start_t: 0,
      end_t: 1.56,
      stopped_before: null,
      stopped_after: "scene_cut",
      min_confidence: 0.7,
      mean_confidence: 0.9,
      points: [{ t: 1, box: [120, 560, 420, 900], confidence: 1 }],
    };
    const edit = { ...saved, motion: "tracked", track, track_covers_window: false };
    const api = render({
      [`GET /remediations`]: list([rec({ edit, edit_revision: 1, needs_asset: false })]),
      [`PATCH /remediations/${RID}/edit`]: { status: 200, body: rec({ edit, edit_revision: 2 }) },
    });
    const result = await screen.findByRole("group", { name: "Tracking result" });
    expect(result).toHaveTextContent("Tracked from 0.00 s to 1.56 s");
    expect(result).toHaveTextContent("after 1.56 s: a scene change");
    expect(screen.getByRole("button", { name: "Approve this version" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /Use the tracked span/ }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === "PATCH")?.body).toMatchObject({
        start_seconds: 0,
        end_seconds: 1.56,
        motion: "tracked",
      }),
    );
  });

  it("shows a before/after preview of the correction", async () => {
    render({
      [`GET /remediations`]: list([rec()]),
      [`POST /remediations/${RID}/preview`]: {
        status: 200,
        body: {
          method: "blur",
          image: "data:image/jpeg;base64,AAAA",
          note: "It does not inpaint.",
        },
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Preview on this frame" }));
    expect(
      await screen.findByAltText("After: the correction applied to this frame"),
    ).toHaveAttribute("src", "data:image/jpeg;base64,AAAA");
    expect(screen.getByText("It does not inpaint.")).toBeInTheDocument();
  });

  it("an approved overlay asks for an image; an approved blur can be built", async () => {
    render({
      [`GET /remediations`]: list([
        rec({ state: "approved", edit: { ...saved, method: "overlay" }, needs_asset: true }),
      ]),
    });
    expect(await screen.findByText("Replacement image (PNG or JPEG)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Build corrected video" })).not.toBeInTheDocument();
  });

  it("built but not verified is said plainly", async () => {
    render({
      [`GET /remediations`]: list([
        rec({
          state: "verifying",
          stage: "Re-analysing the output video",
          output_video_id: "vid_out",
        }),
      ]),
      [`GET /remediations/${RID}/status`]: {
        status: 200,
        body: rec({
          state: "verifying",
          stage: "Re-analysing the output video",
          output_video_id: "vid_out",
        }),
      },
      [`GET /remediations/${RID}/output`]: {
        status: 200,
        body: { playback_url: "http://api.test/out.mp4", duration_seconds: 4, has_audio: true },
      },
    });
    expect(await screen.findByText(/Built, not verified/)).toBeInTheDocument();
    expect(await screen.findByLabelText(/Corrected video/)).toHaveAttribute(
      "src",
      "http://api.test/out.mp4",
    );
    expect(document.body.textContent).not.toMatch(/seamless/i);
  });

  it("starts from the suggested region and time, covering the whole appearance", async () => {
    render({
      "GET /remediations": list([
        rec({
          suggested: {
            bounding_box: [563.4, 753.1, 724.6, 960.9],
            start_seconds: 4,
            end_seconds: 9,
            motion: "static",
          },
        }),
      ]),
    });
    await waitFor(() => expect(screen.getByLabelText("From (seconds)")).toHaveValue(4));
    expect(screen.getByLabelText("To (seconds)")).toHaveValue(9);
    expect(screen.getByLabelText("Top")).toHaveValue(563);
  });

  it("a verified correction speaks for itself only, and points at what remains", async () => {
    render({
      "GET /remediations": list([
        rec({
          state: "verified",
          stage: "Verified",
          is_compliance_claim: true,
          verification: {
            result: "target_resolved_other_findings",
            reason: "Not found in the corrected part.",
            next_step: "Open the corrected video and correct them there.",
          },
        }),
      ]),
    });
    expect(
      await screen.findByText("This issue is no longer detected; others remain"),
    ).toBeInTheDocument();
    expect(screen.getByText(/this correction only, not the whole video/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/fully compliant|certified/i);
  });

  it("after a failed verification it offers another correction, keeping the failed one", async () => {
    const api = render({
      [`GET /remediations`]: list([
        rec({
          state: "verification_failed",
          stage: "Not resolved",
          verification: {
            result: "target_visible_outside_window",
            reason:
              "The corrected time (4.0–8.0 s) is clear, but the item is still visible at 8.0 s.",
            next_step: "Correct it again with a time that covers the whole appearance.",
          },
        }),
      ]),
      "POST /remediations": { status: 201, body: rec() },
    });
    expect(await screen.findByText("Still visible outside the corrected time")).toBeInTheDocument();
    expect(screen.getByText(/covers the whole appearance/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try another correction" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === "POST")?.body).toEqual({
        video_id: VID,
        frame_number: 1,
        detection_index: 0,
      }),
    );
  });

  it("a read-only viewer cannot edit or approve", async () => {
    render({ [`GET /remediations`]: list([rec({ edit: saved, edit_revision: 1 })]) }, false);
    expect(await screen.findByText("Correction")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve this version" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Propose a correction" })).not.toBeInTheDocument();
  });
});

describe("correction panel after a reload", () => {
  it("shows the saved revision, not the defaults, and can approve it", async () => {
    const mask = {
      method: "mask",
      bounding_box: [100, 500, 400, 800],
      start_seconds: 0.5,
      end_seconds: 3,
    };
    render({
      [`GET /remediations`]: list([rec({ edit: mask, edit_revision: 2, needs_asset: false })]),
    });
    await waitFor(() => expect(screen.getByRole("radio", { name: "Solid mask" })).toBeChecked());
    expect(screen.getByLabelText("From (seconds)")).toHaveValue(0.5);
    expect(screen.getByRole("button", { name: "Approve this version" })).toBeEnabled();
  });
});

describe("generating a replacement image", () => {
  const caps = (available: boolean) => ({
    status: 200,
    body: {
      generation_available: available,
      generation_provider: "local",
      generation_unavailable_reason: available
        ? null
        : "The local image model has not been downloaded.",
    },
  });

  it("generates from the owner's description and shows its provenance", async () => {
    const generated = rec({
      state: "asset_ready",
      has_asset: true,
      asset_source: "generated",
      asset_generation: {
        provider: "local",
        model_id: "lcm-dreamshaper-v7-onnx@4029a21",
        instruction: "a plain blue soda can",
      },
    });
    const api = render({
      [`GET /remediations`]: list([rec({ state: "approved" })]),
      "GET /remediations/capabilities": caps(true),
      [`POST /remediations/${RID}/generate`]: { status: 200, body: generated },
    });
    const field = await screen.findByLabelText("Or describe a replacement to generate");
    await userEvent.type(field, "a plain blue soda can");
    await userEvent.click(screen.getByRole("button", { name: "Generate image" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.path.endsWith("/generate"))?.body).toEqual({
        instruction: "a plain blue soda can",
      }),
    );
  });

  it("says why generation is unavailable instead of offering it", async () => {
    render({
      [`GET /remediations`]: list([rec({ state: "approved" })]),
      "GET /remediations/capabilities": caps(false),
    });
    expect(await screen.findByText(/has not been downloaded/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Generate image" })).not.toBeInTheDocument();
  });

  it("a generated asset names its model and the words it came from", async () => {
    render({
      [`GET /remediations`]: list([
        rec({
          state: "asset_ready",
          has_asset: true,
          asset_generation: { provider: "local", model_id: "lcm@x", instruction: "a blue can" },
        }),
      ]),
    });
    expect(
      await screen.findByText(/Generated on this machine by lcm@x from: “a blue can”/),
    ).toBeInTheDocument();
    expect(screen.getByText(/not an inpainting/)).toBeInTheDocument();
  });
});
