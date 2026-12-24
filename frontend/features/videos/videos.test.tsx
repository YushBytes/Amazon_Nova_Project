import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, project, renderApp, type Routes } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { VideoLibrary } from "./video-library";
import { VideoWorkspace } from "./video-workspace";
import { UnassignedVideos } from "./unassigned-videos";
import { pollInterval } from "./queries";
import type { Project } from "@/lib/api/projects";

const asProject = (over: Record<string, unknown> = {}) => project(over) as Project;

const router = { replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/projects",
}));
vi.mock("@/lib/config/env", async (original) => ({
  ...(await original<typeof import("@/lib/config/env")>()),
  uploadOrigin: "https://uploads.test",
}));

const PID = "7c2b3c3e-0000-4000-8000-000000000001";
const VID = "vid_0000abcd";
const SIGNED_IN: Routes = { "GET /auth/session": { status: 200, body: SESSION } };

function job(over: Record<string, unknown> = {}) {
  return {
    state: "completed",
    stage: "Analysis complete",
    is_terminal: true,
    is_active: false,
    attempt: 1,
    max_attempts: 3,
    recovered_count: 0,
    retry_available: true,
    ...over,
  };
}

function video(over: Record<string, unknown> = {}) {
  return {
    video_id: VID,
    project_id: PID,
    original_filename: "launch-cut.mp4",
    content_type: "video/mp4",
    size_bytes: 2_500_000,
    created_at: "2026-12-18T09:00:00Z",
    updated_at: "2026-12-18T09:05:00Z",
    upload: { state: "complete" },
    media: {
      duration_seconds: 4,
      width: 640,
      height: 360,
      frame_rate: 25,
      codec: "h264",
      has_audio: true,
    },
    job: job(),
    result: {
      attempt: 1,
      provider: "bedrock",
      is_test_provider: false,
      model_id: "amazon.nova-pro-v1:0",
      prompt_version: "baseline-v1",
      frames_analyzed: 4,
      frames_reused: 0,
      frames_truncated: false,
      sample_fps: 1,
      detections: 2,
      usage: {
        provider_calls: 4,
        calls_without_usage: 0,
        input_tokens: null,
        output_tokens: null,
        reused_frames: 0,
        cost: { basis: "unknown" },
      },
    },
    playback_url: "http://localhost:8000/uploads/vid_0000abcd.mp4?access_token=t",
    thumbnail_url: null,
    ...over,
  };
}

function finding(over: Record<string, unknown> = {}) {
  return {
    finding_id: "1:1:0",
    frame_number: 1,
    detection_index: 0,
    timestamp: 1,
    category: "Competitor Logo",
    category_key: "competitor_branding",
    description: "A rival mark in the upper right.",
    severity: "high",
    model_confidence: 0.82,
    bounding_box: [120, 560, 420, 900],
    frame_width: 640,
    frame_height: 360,
    frame_url: "http://localhost:8000/videos/vid_0000abcd/frames/1/image?access_token=t",
    ...over,
  };
}

function findings(items: unknown[], over: Record<string, unknown> = {}) {
  return {
    status: 200,
    body: {
      video_id: VID,
      published: true,
      attempt: 1,
      provider: "bedrock",
      items,
      next_cursor: null,
      ...over,
    },
  };
}

function signedIn(routes: Routes, ui: React.ReactNode) {
  const api = fakeApi({ ...SIGNED_IN, ...routes });
  renderApp(<RequireSession>{ui}</RequireSession>);
  return api;
}

beforeEach(() => {
  router.push.mockReset();
  router.replace.mockReset();
});
afterEach(() => vi.unstubAllGlobals());

// ---------------------------------------------------------------------------
// library
// ---------------------------------------------------------------------------

describe("video library", () => {
  it("lists real videos with truthful status and no invented metadata", async () => {
    signedIn(
      {
        [`GET /projects/${PID}/videos`]: {
          status: 200,
          body: {
            items: [
              video(),
              video({
                video_id: "vid_0000abce",
                original_filename: "second.mov",
                media: null,
                job: job({ state: "queued", is_terminal: false, is_active: true }),
                result: null,
              }),
            ],
            next_cursor: null,
          },
        },
      },
      <VideoLibrary project={asProject()} />,
    );
    expect(await screen.findByRole("link", { name: "launch-cut.mp4" })).toHaveAttribute(
      "href",
      `/projects/${PID}/videos/${VID}`,
    );
    expect(screen.getByText("Analysed")).toBeInTheDocument();
    expect(screen.getByText("Queued")).toBeInTheDocument();
    expect(screen.getByText("Duration not known yet")).toBeInTheDocument();
    expect(screen.getAllByText("No preview yet")).toHaveLength(2);
  });

  it("labels a test-provider result everywhere it is listed", async () => {
    signedIn(
      {
        [`GET /projects/${PID}/videos`]: {
          status: 200,
          body: {
            items: [
              video({ result: { ...video().result, provider: "fixture", is_test_provider: true } }),
            ],
            next_cursor: null,
          },
        },
      },
      <VideoLibrary project={asProject()} />,
    );
    expect(await screen.findByText("Test provider")).toBeInTheDocument();
  });

  it("an archived project explains why nothing can be uploaded", async () => {
    signedIn(
      { [`GET /projects/${PID}/videos`]: { status: 200, body: { items: [], next_cursor: null } } },
      <VideoLibrary project={asProject({ lifecycle: "archived" })} />,
    );
    expect(await screen.findByText(/nothing can be uploaded or analysed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /upload/i })).not.toBeInTheDocument();
  });

  it("a load failure offers a retry, not an empty list", async () => {
    signedIn(
      { [`GET /projects/${PID}/videos`]: { status: 503, body: { detail: "down" } } },
      <VideoLibrary project={asProject()} />,
    );
    expect(await screen.findByRole("alert", {}, { timeout: 10_000 })).toHaveTextContent(
      "The videos could not be loaded",
    );
    expect(screen.queryByText("No videos yet")).not.toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// upload
// ---------------------------------------------------------------------------

class FakeXhr {
  static last: FakeXhr | null = null;
  upload: { onprogress: ((e: ProgressEvent) => void) | null } = { onprogress: null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  status = 0;
  url = "";
  sent: FormData | null = null;
  aborted = false;
  constructor() {
    FakeXhr.last = this;
  }
  open(_method: string, url: string) {
    this.url = url;
  }
  send(body: FormData) {
    this.sent = body;
  }
  abort() {
    this.aborted = true;
    this.onabort?.();
  }
  progress(loaded: number, total: number) {
    this.upload.onprogress?.({ lengthComputable: true, loaded, total } as ProgressEvent);
  }
  finish(status = 204) {
    this.status = status;
    this.onload?.();
  }
}

const GRANT = {
  url: "https://uploads.test/",
  fields: {
    key: `incoming/${VID}/u1`,
    policy: "p",
    "x-amz-signature": "s",
    "Content-Type": "video/mp4",
  },
  expires_at: "2026-12-18T10:00:00Z",
  max_bytes: 104857600,
};

async function openPanel() {
  await userEvent.click(await screen.findByRole("button", { name: "Upload video" }));
}

describe("upload", () => {
  beforeEach(() => {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    URL.createObjectURL = vi.fn(() => "blob:preview");
    URL.revokeObjectURL = vi.fn();
  });

  const LIBRARY: Routes = {
    [`GET /projects/${PID}/videos`]: { status: 200, body: { items: [], next_cursor: null } },
  };

  it("refuses an unsupported file locally, sending nothing", async () => {
    const api = signedIn(LIBRARY, <VideoLibrary project={asProject()} />);
    await openPanel();
    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
    await userEvent.upload(input, new File(["<script>"], "page.html", { type: "text/html" }), {
      applyAccept: false,
    });
    expect(screen.getByRole("alert")).toHaveTextContent("is not a supported video");
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("uploads with real progress, finalizes with consent and opens the video", async () => {
    const api = signedIn(
      {
        ...LIBRARY,
        [`POST /projects/${PID}/videos`]: {
          status: 201,
          body: {
            video: video({
              upload: { state: "pending" },
              result: null,
              job: job({ state: "uploaded", is_terminal: false, retry_available: false }),
            }),
            upload: GRANT,
          },
        },
        [`POST /videos/${VID}/upload/complete`]: {
          status: 200,
          body: {
            video: video({ job: job({ state: "queued", is_terminal: false, is_active: true }) }),
            analysis_started: true,
          },
        },
      },
      <VideoLibrary project={asProject()} />,
    );
    await openPanel();
    const file = new File([new Uint8Array(2000)], "launch-cut.mp4", { type: "video/mp4" });
    await userEvent.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, file);
    expect(screen.getByText("launch-cut.mp4")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Upload and analyze" }));

    await waitFor(() => expect(FakeXhr.last?.sent).not.toBeNull());
    expect(FakeXhr.last!.url).toBe("https://uploads.test/");
    // The file is the LAST form field, after the signed policy fields.
    const keys = [...FakeXhr.last!.sent!.keys()];
    expect(keys.at(-1)).toBe("file");
    act(() => FakeXhr.last!.progress(1000, 2000));
    expect(screen.getByRole("progressbar", { name: "Upload progress" })).toHaveAttribute(
      "aria-valuenow",
      "50",
    );
    expect(screen.getByText(/50% · 1.0 KB of 2.0 KB sent/)).toBeInTheDocument();
    act(() => FakeXhr.last!.finish());

    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/projects/${PID}/videos/${VID}`));
    const complete = api.calls.find((c) => c.path.endsWith("/upload/complete"));
    expect(complete?.body).toEqual({ start_analysis: true });
    // The session cookie stays with the API; storage never receives the CSRF token.
    expect([...FakeXhr.last!.sent!.keys()]).not.toContain("X-CSRF-Token");
  });

  it("cancelling aborts the transfer and abandons the pending upload", async () => {
    const api = signedIn(
      {
        ...LIBRARY,
        [`POST /projects/${PID}/videos`]: {
          status: 201,
          body: { video: video({ upload: { state: "pending" } }), upload: GRANT },
        },
        [`DELETE /videos/${VID}/upload`]: {
          status: 200,
          body: video({ upload: { state: "cancelled" } }),
        },
      },
      <VideoLibrary project={asProject()} />,
    );
    await openPanel();
    await userEvent.upload(
      document.querySelector<HTMLInputElement>('input[type="file"]')!,
      new File([new Uint8Array(10)], "clip.mp4", { type: "video/mp4" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Upload and analyze" }));
    await userEvent.click(await screen.findByRole("button", { name: "Cancel upload" }));
    expect(FakeXhr.last!.aborted).toBe(true);
    await waitFor(() => expect(api.calls.some((c) => c.method === "DELETE")).toBe(true));
    expect(router.push).not.toHaveBeenCalled();
  });

  it("an interrupted upload says it cannot resume and offers to start again", async () => {
    signedIn(
      {
        ...LIBRARY,
        [`POST /projects/${PID}/videos`]: {
          status: 201,
          body: { video: video({ upload: { state: "pending" } }), upload: GRANT },
        },
        [`DELETE /videos/${VID}/upload`]: { status: 200, body: video() },
      },
      <VideoLibrary project={asProject()} />,
    );
    await openPanel();
    await userEvent.upload(
      document.querySelector<HTMLInputElement>('input[type="file"]')!,
      new File([new Uint8Array(10)], "clip.mp4", { type: "video/mp4" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Upload and analyze" }));
    await waitFor(() => expect(FakeXhr.last?.sent).not.toBeNull());
    act(() => FakeXhr.last!.onerror?.());
    expect(await screen.findByText(/Uploads cannot resume/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start again and analyze" })).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// workspace
// ---------------------------------------------------------------------------

function workspace(routes: Routes) {
  return signedIn(
    { [`GET /projects/${PID}`]: { status: 200, body: project() }, ...routes },
    <VideoWorkspace projectId={PID} videoId={VID} />,
  );
}

describe("analysis workspace", () => {
  it("shows measured progress while analysing, never a guess", async () => {
    workspace({
      [`GET /videos/${VID}`]: {
        status: 200,
        body: video({
          result: null,
          job: job({
            state: "analyzing",
            is_terminal: false,
            is_active: true,
            frames_extracted: 10,
            frames_audited: 3,
            frames_failed: 1,
            retry_available: false,
          }),
        }),
      },
    });
    expect(await screen.findByText("4 of 10 sampled frames analysed")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Frames analysed" })).toHaveAttribute(
      "aria-valuenow",
      "4",
    );
    expect(screen.getByRole("button", { name: /Cancel analysis/ })).toBeInTheDocument();
    expect(screen.getByText(/Findings appear when every sampled frame/)).toBeInTheDocument();
  });

  it("before extraction finishes there is no fraction to show", async () => {
    workspace({
      [`GET /videos/${VID}`]: {
        status: 200,
        body: video({
          result: null,
          job: job({
            state: "extracting",
            is_terminal: false,
            is_active: true,
            retry_available: false,
          }),
        }),
      },
    });
    expect(await screen.findByText(/known once extraction finishes/)).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("shows the close-up reading as evidence, never as a verdict", async () => {
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: video() },
      [`GET /videos/${VID}/findings`]: findings([
        finding({ second_look: { read: "diet pepsi" } }),
        finding({ finding_id: "1:2:0", frame_number: 2, timestamp: 2, second_look: { read: "" } }),
      ]),
    });
    await userEvent.click(
      await screen.findByRole("button", { name: /0:01.*Third-party branding/ }),
    );
    expect(screen.getByText("Close-up text")).toBeInTheDocument();
    expect(screen.getByText(/“diet pepsi”/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/confirmed/i);
    await userEvent.click(screen.getByRole("button", { name: /0:02.*Third-party branding/ }));
    expect(screen.getByText(/Nothing legible/)).toBeInTheDocument();
  });

  it("lists findings and opens the evidence for one", async () => {
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: video() },
      [`GET /videos/${VID}/findings`]: findings([
        finding(),
        finding({
          finding_id: "1:2:0",
          frame_number: 2,
          timestamp: 2,
          category: "unsafe",
          category_key: "unsafe_content",
          severity: null,
          model_confidence: null,
          bounding_box: null,
        }),
      ]),
    });
    const first = await screen.findByRole("button", { name: /0:01.*Third-party branding/ });
    await userEvent.click(screen.getByRole("button", { name: /0:02.*Unsafe content/ }));
    expect(screen.getByRole("heading", { name: "Unsafe content · 0:02" })).toBeInTheDocument();
    expect(screen.getByText("No single location reported")).toBeInTheDocument();
    expect(screen.getAllByText("Not reported").length).toBeGreaterThan(0);
    await userEvent.click(first);
    expect(screen.getByText("0.82 (model-reported, uncalibrated)")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Analysed frame at 0:01" })).toBeInTheDocument();
    // Timeline markers follow the same findings.
    expect(
      screen
        .getByRole("group", { name: /^Findings: use the arrow keys/ })
        .querySelectorAll("button"),
    ).toHaveLength(2);
  });

  it("a clean result says what it does NOT prove", async () => {
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: video() },
      [`GET /videos/${VID}/findings`]: findings([]),
    });
    expect(await screen.findByText("No findings detected")).toBeInTheDocument();
    expect(screen.getByText(/not a compliance guarantee/)).toBeInTheDocument();
  });

  it("labels test-provider findings prominently", async () => {
    workspace({
      [`GET /videos/${VID}`]: {
        status: 200,
        body: video({ result: { ...video().result, provider: "fixture", is_test_provider: true } }),
      },
      [`GET /videos/${VID}/findings`]: findings([finding()], {
        provider: "fixture",
        is_test_provider: true,
      }),
    });
    expect(await screen.findByText("Test provider — not Amazon Nova")).toBeInTheDocument();
    expect(screen.getByText("Test provider (not Amazon Nova)")).toBeInTheDocument();
  });

  it("a failed re-run keeps the published result and offers a retry", async () => {
    const api = workspace({
      [`GET /videos/${VID}`]: {
        status: 200,
        body: video({
          job: job({
            state: "failed",
            attempt: 2,
            error_summary: "1 of 4 frames could not be analysed.",
          }),
        }),
      },
      [`GET /videos/${VID}/findings`]: findings([finding()]),
      [`POST /videos/${VID}/analysis/retry`]: {
        status: 200,
        body: video({
          job: job({ state: "queued", is_terminal: false, is_active: true, attempt: 3 }),
        }),
      },
    });
    expect(
      await screen.findByText(/The last completed result is still shown below/),
    ).toBeInTheDocument();
    expect(screen.getByText("Re-run failed")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry analysis" }));
    await waitFor(() =>
      expect(api.calls.some((c) => c.method === "POST" && c.path.endsWith("/analysis/retry"))).toBe(
        true,
      ),
    );
  });

  it("a permanent input failure explains itself instead of offering a retry", async () => {
    workspace({
      [`GET /videos/${VID}`]: {
        status: 200,
        body: video({
          result: null,
          job: job({
            state: "failed",
            failed_stage: "validation",
            retry_available: false,
            error_summary: "The file could not be read as a video.",
          }),
        }),
      },
      [`GET /videos/${VID}/findings`]: findings([]),
    });
    expect(await screen.findByText(/retrying would fail the same way/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Retry analysis/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/No attempts remain/)).not.toBeInTheDocument();
  });

  it("a file the browser cannot play says so over the viewer", async () => {
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: video() },
      [`GET /videos/${VID}/findings`]: findings([]),
    });
    const player = await screen.findByLabelText(/^Video:/);
    fireEvent.error(player);
    expect(await screen.findByText(/This browser cannot play the file/)).toBeInTheDocument();
  });

  it("cost is unknown unless an operator set prices", async () => {
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: video() },
      [`GET /videos/${VID}/findings`]: findings([]),
    });
    expect(await screen.findByText("Unknown")).toBeInTheDocument();
    expect(screen.getByText("Not reported by the provider")).toBeInTheDocument();
  });

  it("a recovered run stays visible after it completes", async () => {
    workspace({
      [`GET /videos/${VID}`]: {
        status: 200,
        body: video({ job: job({ recovered_count: 1, attempt: 2 }) }),
      },
      [`GET /videos/${VID}/findings`]: findings([]),
    });
    expect(
      await screen.findByText("Restarted automatically 1× after an interruption"),
    ).toBeInTheDocument();
  });

  it("another account's video reads as not found", async () => {
    workspace({
      [`GET /videos/${VID}`]: {
        status: 404,
        body: { code: "video_not_found", detail: "Video not found" },
      },
    });
    expect(
      await screen.findByText(/no video at this address that you can open/),
    ).toBeInTheDocument();
  });
});

describe("polling", () => {
  const base = video();
  it("stops for a terminal job", () => {
    expect(pollInterval(base as never)).toBe(false);
  });
  it("polls fast at first and slower after a minute", () => {
    const running = video({
      job: job({
        state: "analyzing",
        is_terminal: false,
        is_active: true,
        started_at: "2026-12-18T09:00:00Z",
      }),
    }) as never;
    expect(pollInterval(running, Date.parse("2026-12-18T09:00:30Z"))).toBe(2000);
    expect(pollInterval(running, Date.parse("2026-12-18T09:05:00Z"))).toBe(5000);
  });
});

describe("earlier uploads", () => {
  it("moves an unassigned video into a chosen project", async () => {
    const api = signedIn(
      {
        "GET /videos/unassigned": {
          status: 200,
          body: {
            items: [video({ project_id: null, original_filename: "legacy.mp4" })],
            next_cursor: null,
          },
        },
        "GET /projects": { status: 200, body: { items: [project()], next_cursor: null } },
        [`POST /videos/${VID}/project`]: { status: 200, body: video() },
      },
      <UnassignedVideos />,
    );
    expect(await screen.findByText("legacy.mp4")).toBeInTheDocument();
    await userEvent.selectOptions(await screen.findByLabelText(/Project for legacy.mp4/), PID);
    await userEvent.click(screen.getByRole("button", { name: "Move to project" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.path.endsWith("/project"))?.body).toEqual({ project_id: PID }),
    );
  });

  it("renders nothing when there are none", async () => {
    signedIn(
      { "GET /videos/unassigned": { status: 200, body: { items: [], next_cursor: null } } },
      <UnassignedVideos />,
    );
    await waitFor(() => expect(screen.queryByText("Earlier uploads")).not.toBeInTheDocument());
  });
});

function issue(over: Record<string, unknown> = {}) {
  return {
    issue_id: "iss_000000000001",
    source: "visual",
    title: "Possible competitor branding",
    rule_id: null,
    rule_title: null,
    category_key: "competitor_branding",
    start: 1,
    end: 2,
    time_label: "0:01–0:02",
    severity: "high",
    observed: "A rival mark in the upper right.",
    why_it_matters: "Flagged by the baseline check for competitor branding.",
    certainty: "needs_confirmation",
    certainty_basis: "Model judgment only. A person should confirm it.",
    recommended_action: "Review the highlighted region.",
    needs_review: true,
    evidence: { frame_number: 1, detection_index: 0, timestamp: 1, bounding_box: [1, 2, 3, 4] },
    findings: [
      { frame_number: 1, detection_index: 0, timestamp: 1 },
      { frame_number: 2, detection_index: 0, timestamp: 2 },
    ],
    correction: null,
    frame_url: null,
    ...over,
  };
}

function issueList(issues: unknown[], over: Record<string, unknown> = {}) {
  return {
    status: 200,
    body: {
      video_id: VID,
      published: true,
      attempt: 1,
      is_test_provider: false,
      issues,
      set_aside: [],
      counts: { high: issues.length, medium: 0, low: 0 },
      finding_count: 2,
      ...over,
    },
  };
}

describe("issues (ADR 0030)", () => {
  it("summarises first, then explains each issue in plain words", async () => {
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: video() },
      [`GET /videos/${VID}/findings`]: findings([
        finding(),
        finding({ finding_id: "1:2:0", frame_number: 2, timestamp: 2 }),
      ]),
      [`GET /videos/${VID}/issues`]: issueList([issue()]),
    });
    expect(await screen.findByRole("heading", { name: "1 issue to review" })).toBeInTheDocument();
    expect(screen.getByText(/1 high\s+severity/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /0:01–0:02.*Possible competitor/ }));
    for (const term of ["What was detected", "Why it matters", "How certain", "Recommended action"])
      expect(screen.getByText(term)).toBeInTheDocument();
    expect(screen.getByText("Human confirmation required")).toBeInTheDocument();
    expect(screen.getByText("Not corrected")).toBeInTheDocument();
    // The evidence finding opens with the issue, so its correction panel is reachable.
    expect(
      screen.getByText("The frame sampled at 0:01 and sent to the model."),
    ).toBeInTheDocument();
  });

  it("only a verified correction is described as resolving the issue", async () => {
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: video() },
      [`GET /videos/${VID}/findings`]: findings([finding()]),
      [`GET /videos/${VID}/issues`]: issueList([
        issue({
          correction: {
            remediation_id: "rem_1",
            state: "applied",
            stage: "Corrected video built; not yet verified",
            is_compliance_claim: false,
          },
        }),
      ]),
    });
    await userEvent.click(await screen.findByRole("button", { name: /Possible competitor/ }));
    expect(screen.getByText("Corrected video built; not yet verified")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Correction verified/);
  });

  it("keeps set-aside issues visible, and an empty result is never called proof", async () => {
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: video() },
      [`GET /videos/${VID}/findings`]: findings([finding()]),
      [`GET /videos/${VID}/issues`]: issueList([], {
        set_aside: [issue({ certainty: "allowed_name_read" })],
        counts: { high: 0, medium: 0, low: 0 },
      }),
    });
    expect(
      await screen.findByRole("heading", { name: "No issues detected in the sampled frames" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Set aside for a check (1)")).toBeInTheDocument();
    expect(
      screen.getAllByText(/not proof that none exist|This is not a guarantee/).length,
    ).toBeGreaterThan(0);
  });

  it("does not call a rule 'Findings' when all of its findings were set aside", async () => {
    const rule = { rule_id: "r_00000000aa", kind: "prohibited_visual", title: "No rivals" };
    const base = video();
    const withPolicy = {
      ...base,
      result: {
        ...(base.result as object),
        policy: {
          policy_id: "pol_00000000000000aa",
          version: 1,
          name: "Retail",
          content_sha256: "ab",
          rules: [{ ...rule, category: "competitor_branding", severity: "high" }],
          rule_checks: [
            { rule_id: rule.rule_id, kind: rule.kind, status: "findings", detail: "4 findings." },
          ],
        },
      },
    };
    workspace({
      [`GET /videos/${VID}`]: { status: 200, body: withPolicy },
      [`GET /videos/${VID}/findings`]: findings([finding()]),
      [`GET /videos/${VID}/issues`]: issueList([], {
        set_aside: [issue({ certainty: "allowed_name_read", rule_id: rule.rule_id })],
      }),
    });
    const checks = await screen.findByRole("list", { name: "Outcome per rule" });
    await waitFor(() => expect(checks).toHaveTextContent("Set aside for a check"));
    expect(checks).not.toHaveTextContent("Findings");
  });
});
