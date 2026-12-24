import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, renderApp, type Routes } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { useVideo } from "@/features/videos/queries";
import { ReviewWorkflow, summarize } from "./review-workflow";
import type { WorkflowStep } from "@/lib/api/workflows";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/projects",
}));

const VID = "vid_0000abcd00001234";
const RUN = "run_00000000000000aa";
const HASH = "a".repeat(64);
const SIGNED_IN: Routes = { "GET /auth/session": { status: 200, body: SESSION } };

function step(over: Partial<WorkflowStep> & { index: number; tool: string }): WorkflowStep {
  return {
    label: over.tool,
    effect: "read",
    rationale: "Because.",
    status: "pending",
    requires_approval: false,
    pending_action_hash: null,
    action_description: null,
    approved_at: null,
    output: null,
    error: null,
    attempts: 0,
    started_at: null,
    ended_at: null,
    ...over,
  };
}

function run(over: Record<string, unknown> = {}) {
  return {
    run_id: RUN,
    video_id: VID,
    workflow: "compliance_review",
    state: "awaiting_approval",
    steps: [
      step({
        index: 0,
        tool: "inspect_video",
        label: "Inspect the video",
        status: "completed",
        output: { analysed: false, findings: 0, policy: "Baseline" },
      }),
      step({
        index: 1,
        tool: "start_analysis",
        label: "Start analysis",
        effect: "spend",
        requires_approval: true,
        status: "awaiting_approval",
        pending_action_hash: HASH,
        action_description: "Start one analysis of this video.",
      }),
    ],
    usage: { analysis_starts: 0, proposals_created: 0, steps_run: 1 },
    budget: { max_steps: 12, max_analysis_starts: 1, max_proposals: 5, analysis_wait_minutes: 30 },
    cancel_requested: false,
    error: null,
    retry_available: false,
    created_at: "2026-12-19T09:00:00Z",
    updated_at: "2026-12-19T09:00:01Z",
    ended_at: null,
    ...over,
  };
}

function render(routes: Routes, canAct = true) {
  const api = fakeApi({ ...SIGNED_IN, ...routes });
  renderApp(
    <RequireSession>
      <ReviewWorkflow videoId={VID} canAct={canAct} />
    </RequireSession>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

function VideoProbe() {
  useVideo(VID);
  return null;
}

describe("review workflow", () => {
  // The page once kept saying "Not analysed" after a workflow's analysis.
  it("refreshes the video when a step advances on the server", async () => {
    let polls = 0;
    const api = fakeApi({
      ...SIGNED_IN,
      [`GET /videos/${VID}`]: { status: 404, body: { detail: "none" } },
      [`GET /videos/${VID}/workflows`]: () => {
        const steps = run().steps.map((s) => (polls ? { ...s, status: "completed" } : s));
        polls += 1;
        return { status: 200, body: { items: [run({ steps, state: "running" })] } };
      },
    });
    renderApp(
      <RequireSession>
        <VideoProbe />
        <ReviewWorkflow videoId={VID} canAct />
      </RequireSession>,
    );
    const reads = () => api.calls.filter((c) => c.path === `/videos/${VID}`).length;
    await waitFor(() => expect(reads()).toBe(1));
    await waitFor(() => expect(reads()).toBeGreaterThan(1), { timeout: 4000 });
  });

  it("shows which planner chose each step, refusals and fallbacks", async () => {
    render({
      [`GET /videos/${VID}/workflows`]: {
        status: 200,
        body: {
          items: [
            run({
              planner_mode: "local",
              steps: [
                step({
                  index: 0,
                  tool: "inspect_video",
                  label: "Inspect the video",
                  status: "completed",
                  planned_by: "workflow",
                  output: { analysed: true, findings: 2, policy: "Baseline" },
                }),
                step({
                  index: 1,
                  tool: "retrieve_guidance",
                  label: "Retrieve guideline evidence",
                  status: "completed",
                  planned_by: "model",
                  planner_model: "qwen3.5:4b@d8b0f5e9760c",
                  rationale: "Two findings may be covered by the guidelines.",
                  output: { queries: 2, citations: [] },
                  rejected_proposals: [
                    {
                      tool: "start_analysis",
                      reason: "start_analysis: the video already has a result",
                    },
                  ],
                }),
                step({
                  index: 2,
                  tool: "plan_verification",
                  label: "Plan verification",
                  planned_by: "rules",
                  fallback_reason: "The planning model was unavailable (OLLAMA_UNREACHABLE).",
                }),
              ],
            }),
          ],
        },
      },
    });
    expect(await screen.findByText(/A local model suggests each next step/)).toBeInTheDocument();
    expect(screen.getByText("Fixed first step")).toBeInTheDocument();
    expect(screen.getByText("Chosen by the local model")).toBeInTheDocument();
    expect(screen.getByText("Chosen by the rules (fallback)")).toBeInTheDocument();
    expect(screen.getByText(/Reason given: Two findings/)).toBeInTheDocument();
    expect(screen.getByText("Model: qwen3.5:4b")).toBeInTheDocument();
    expect(screen.getByText("1 proposal refused by validation")).toBeInTheDocument();
    expect(screen.getByText(/OLLAMA_UNREACHABLE/)).toBeInTheDocument();
  });

  it("says when the planner is choosing the next step", async () => {
    render({
      [`GET /videos/${VID}/workflows`]: {
        status: 200,
        body: {
          items: [
            run({
              planner_mode: "local",
              state: "running",
              steps: [
                step({
                  index: 0,
                  tool: "inspect_video",
                  status: "completed",
                  planned_by: "workflow",
                }),
              ],
            }),
          ],
        },
      },
    });
    expect(await screen.findByText("Choosing the next step…")).toBeInTheDocument();
  });

  it("starts a review when there is none", async () => {
    let started = false;
    const api = render({
      [`GET /videos/${VID}/workflows`]: () => ({
        status: 200,
        body: { items: started ? [run()] : [] },
      }),
      [`POST /videos/${VID}/workflows`]: () => {
        started = true;
        return { status: 201, body: run() };
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Start review" }));
    expect(await screen.findByText("Needs your approval")).toBeInTheDocument();
    expect(api.calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("shows the exact action and approves with its hash", async () => {
    const api = render({
      [`GET /videos/${VID}/workflows`]: { status: 200, body: { items: [run()] } },
      [`POST /workflows/${RUN}/steps/1/approve`]: { status: 200, body: run({ state: "queued" }) },
    });
    const card = await screen.findByRole("group", { name: "Approval needed" });
    expect(within(card).getByText("Start one analysis of this video.")).toBeInTheDocument();
    expect(screen.getByText("Runs an analysis")).toBeInTheDocument();
    expect(screen.getByText("Not analysed yet.")).toBeInTheDocument();
    expect(
      screen.getByText(/1 of 12 steps used · 0 of 1 analyses · 0 of 5 proposals/),
    ).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Approve" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.path.endsWith("/approve"))?.body).toEqual({
        action_hash: HASH,
      }),
    );
  });

  it("a stale approval is explained, not retried", async () => {
    render({
      [`GET /videos/${VID}/workflows`]: { status: 200, body: { items: [run()] } },
      [`POST /workflows/${RUN}/steps/1/approve`]: {
        status: 409,
        body: { detail: "x", code: "approval_not_applicable" },
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/no longer applies/)).toBeInTheDocument();
  });

  it("declining sends a reject", async () => {
    const api = render({
      [`GET /videos/${VID}/workflows`]: { status: 200, body: { items: [run()] } },
      [`POST /workflows/${RUN}/steps/1/reject`]: { status: 200, body: run({ state: "cancelled" }) },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Decline" }));
    await waitFor(() => expect(api.calls.some((c) => c.path.endsWith("/reject"))).toBe(true));
  });

  it("a failed run shows the reason and offers a retry", async () => {
    const failed = run({
      state: "failed",
      error: "The analysis took longer than the workflow's waiting budget.",
      retry_available: true,
      steps: [
        step({
          index: 0,
          tool: "await_analysis",
          label: "Wait for the analysis",
          status: "failed",
          error: "The analysis took longer than the workflow's waiting budget.",
        }),
      ],
    });
    const api = render({
      [`GET /videos/${VID}/workflows`]: { status: 200, body: { items: [failed] } },
      [`POST /workflows/${RUN}/retry`]: { status: 200, body: run({ state: "queued" }) },
    });
    expect((await screen.findAllByText(/waiting budget/)).length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Retry from the failed step" }));
    await waitFor(() => expect(api.calls.some((c) => c.path.endsWith("/retry"))).toBe(true));
  });

  it("read-only viewers see the steps but cannot act", async () => {
    render({ [`GET /videos/${VID}/workflows`]: { status: 200, body: { items: [run()] } } }, false);
    expect(await screen.findByRole("list", { name: "Workflow steps" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel review" })).not.toBeInTheDocument();
  });
});

describe("summarize", () => {
  it("reports only what a tool returned", () => {
    expect(
      summarize(
        step({
          index: 0,
          tool: "propose_remediations",
          output: { created: ["a", "b"], already_open: [], skipped: [{}], eligible: 3 },
        }),
      ),
    ).toBe("2 proposal(s) created, 0 already open, 1 skipped (of 3 eligible).");
    expect(
      summarize(
        step({
          index: 0,
          tool: "retrieve_guidance",
          output: {
            citations: [],
            queries: 2,
            note: "No guideline passage was relevant enough to cite.",
          },
        }),
      ),
    ).toMatch(/relevant enough/);
    expect(summarize(step({ index: 0, tool: "inspect_video" }))).toBeNull();
  });
});
