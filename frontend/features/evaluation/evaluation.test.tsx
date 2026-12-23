import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, renderApp } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { EvaluationDashboard, interval, pct } from "./evaluation-dashboard";
import { VerdictEvidence } from "@/features/remediation/correction-panel";
import type { Remediation } from "@/lib/api/remediations";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/evaluation",
}));

afterEach(() => vi.unstubAllGlobals());

const summary = {
  tp: 2,
  fp: 8,
  fn: 8,
  precision: 0.2,
  recall: 0.2,
  f1: 0.2,
  precision_n: 10,
  recall_n: 10,
  precision_ci95: [0.057, 0.51],
  recall_ci95: [0.057, 0.51],
};
const run = {
  run_id: "eval_1",
  dataset_version: "dataset-v1",
  dataset_sha256: "a".repeat(64),
  split: "test",
  matcher_version: "match-v1",
  iou_threshold: 0.3,
  provider: "fixture",
  is_test_provider: true,
  model_id: "fixture",
  prompt_version: "baseline-v1",
  sampling_profile: "fixed",
  clips: 4,
  frames: 19,
  failed_frames: 0,
  metrics: {
    ...summary,
    events: 6,
    events_detected: 3,
    events_unsampled: 1,
    event_recall: 0.5,
    event_recall_ci95: [0.19, 0.81],
    unlocalized: 1,
    per_category: {
      competitor_branding: summary,
      offensive_text: {
        ...summary,
        tp: 0,
        fp: 0,
        fn: 0,
        precision: null,
        recall: null,
        f1: null,
        precision_n: 0,
        recall_n: 0,
        precision_ci95: null,
        recall_ci95: null,
      },
    },
  },
  per_clip: [
    {
      clip: "c07",
      frames: 5,
      objects: 1,
      tp: 0,
      fp: 1,
      fn: 0,
      unlocalized: 0,
      events_detected: 0,
      events_unsampled: [0],
      false_positives: [{ timestamp: 1, category: "competitor_branding", box: null }],
      false_negatives: [],
    },
  ],
  latency: { mean_seconds: 0.001, p95_seconds: 0.002 },
  usage: { provider_calls: 19, input_tokens: null, output_tokens: null },
  limitations: "Synthetic clips. The test provider returns SCRIPTED findings.",
  started_at: "2026-12-19T01:00:00Z",
  finished_at: "2026-12-19T01:00:05Z",
};

describe("evaluation dashboard", () => {
  it("shows real metrics with sample sizes, intervals and the test-provider warning", async () => {
    fakeApi({
      "GET /auth/session": { status: 200, body: SESSION },
      "GET /evaluations": {
        status: 200,
        body: {
          items: [
            {
              run_id: "eval_1",
              dataset_version: "dataset-v1",
              split: "test",
              provider: "fixture",
              is_test_provider: true,
              model_id: "fixture",
              sampling_profile: "fixed",
              clips: 4,
              frames: 19,
              precision: 0.2,
              recall: 0.2,
              f1: 0.2,
              started_at: run.started_at,
            },
          ],
        },
      },
      "GET /evaluations/eval_1": { status: 200, body: run },
    });
    renderApp(
      <RequireSession>
        <EvaluationDashboard />
      </RequireSession>,
    );
    expect(await screen.findByText(/measure the evaluation harness/)).toBeInTheDocument();
    expect(screen.getAllByText("n = 10")).toHaveLength(2);
    expect(screen.getAllByText("95% CI 5.7%–51.0%")).toHaveLength(2);
    // An undefined category metric says so; it is never shown as 0%.
    const table = screen.getByRole("table");
    expect(within(table).getAllByText("Undefined")).toHaveLength(2);
    await userEvent.click(screen.getByRole("button", { name: /c07/ }));
    expect(screen.getByText("1.00 s · competitor branding")).toBeInTheDocument();
    expect(screen.getByText(/1 between samples/)).toBeInTheDocument();
    // Identifiers live in a collapsed technical-details section, not the main view.
    expect(screen.getByRole("heading", { name: /^Run of / })).toBeInTheDocument();
    const details = screen.getByText("Technical details").closest("details");
    expect(details).not.toHaveAttribute("open");
    expect(within(details as HTMLElement).getByText(run.run_id)).toBeInTheDocument();
    expect(within(details as HTMLElement).getByText(run.dataset_sha256)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Limitations" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Performance" })).toBeInTheDocument();
  });

  it("says when there are no runs", async () => {
    fakeApi({
      "GET /auth/session": { status: 200, body: SESSION },
      "GET /evaluations": { status: 200, body: { items: [] } },
    });
    renderApp(
      <RequireSession>
        <EvaluationDashboard />
      </RequireSession>,
    );
    expect(await screen.findByText("No evaluation runs yet")).toBeInTheDocument();
  });

  it("formats undefined honestly", () => {
    expect(pct(null)).toBe("Undefined");
    expect(interval(null)).toBe("No interval (n = 0)");
  });
});

describe("verdict evidence", () => {
  it("shows the reason, the covering frames and the policies compared", () => {
    render(
      <VerdictEvidence
        record={
          {
            verification: {
              reason: "The targeted thing is still detected.",
              covered_timestamps: [1, 2],
              target_matches: [{}],
              other_finding_count: 0,
              source_policy_version: "p@v1",
              output_policy_version: "p@v1",
              source_published_attempt: 1,
              output_published_attempt: 1,
            },
          } as unknown as Remediation
        }
      />,
    );
    expect(screen.getByText("The targeted thing is still detected.")).toBeInTheDocument();
    expect(screen.getByText("1.0 s, 2.0 s")).toBeInTheDocument();
    expect(screen.getByText("Same policy version for both")).toBeInTheDocument();
  });
});

describe("model and scripted runs are kept apart", () => {
  it("opens a real-model run by default and lists scripted runs separately", async () => {
    const real = {
      ...run,
      run_id: "eval_real",
      provider: "ollama",
      is_test_provider: false,
      model_id: "qwen3.5:4b@d8b0f5e9760c",
    };
    const summary = (r: typeof run) => ({
      run_id: r.run_id,
      dataset_version: "dataset-v2",
      split: "test",
      provider: r.provider,
      is_test_provider: r.is_test_provider,
      model_id: r.model_id,
      sampling_profile: "fixed",
      clips: 4,
      frames: 19,
      precision: 0.8,
      recall: 0.8,
      f1: 0.8,
      started_at: r.started_at,
    });
    fakeApi({
      "GET /auth/session": { status: 200, body: SESSION },
      "GET /evaluations": { status: 200, body: { items: [summary(run), summary(real)] } },
      "GET /evaluations/eval_real": { status: 200, body: real },
      "GET /evaluations/eval_1": { status: 200, body: run },
    });
    renderApp(
      <RequireSession>
        <EvaluationDashboard />
      </RequireSession>,
    );
    expect(await screen.findByRole("heading", { name: "Model evaluations" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Software test runs" })).toBeInTheDocument();
    expect(await screen.findByText(/Local model analysed 19 frames/)).toBeInTheDocument();
  });
});
