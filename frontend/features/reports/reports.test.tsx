import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, project, renderApp } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { AnalyticsBody, ProjectReports, known } from "./project-reports";
import { ReportBody, cost } from "./report-view";
import type { Analytics, Report } from "@/lib/api/reports";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/projects",
}));
afterEach(() => vi.unstubAllGlobals());

const PID = "7c2b3c3e-0000-4000-8000-000000000001";
const sev = { high: 2, medium: 1, low: 0, unreported: 1 };

function analytics(over: Partial<Analytics> = {}): Analytics {
  return {
    start: "2026-12-15",
    end: "2026-12-18",
    timezone: "UTC",
    videos_analysed: 2,
    per_day: [
      { date: "2026-12-15", analysed: 0, findings: 0 },
      { date: "2026-12-18", analysed: 2, findings: 4 },
    ],
    findings_by_category: { competitor_branding: 3, unsafe_content: 1 },
    findings_by_severity: sev,
    usage: {
      provider_calls: 4,
      input_tokens: null,
      output_tokens: null,
      videos_without_token_counts: 2,
    },
    ...over,
  };
}

const report: Report = {
  report_id: "rpt_0000000000000001",
  project_id: PID,
  generated_at: "2026-12-19T01:00:00Z",
  content_sha256: "f".repeat(64),
  schema_version: "report-v1",
  project: { project_id: PID, name: "Launch", policy: null },
  videos: [
    {
      video_id: "vid_1",
      filename: "cut.mp4",
      status: "analysed",
      published_attempt: 1,
      provider: "fixture",
      is_test_provider: true,
      model_id: "fixture",
      policy_version: "baseline-policy-v1",
      frames_analyzed: 4,
      findings: 4,
      findings_by_category: { competitor_branding: 4 },
      findings_by_severity: sev,
      rule_checks: [],
      remediations: {},
      verified_corrections: 0,
      usage: { provider_calls: 4, input_tokens: null, output_tokens: null },
      cost: { basis: "unknown", estimated_usd: null },
    },
  ],
  totals: {
    videos: 1,
    analysed: 1,
    findings: 4,
    provider_calls: 4,
    input_tokens: 0,
    output_tokens: 0,
    verified_corrections: 0,
    test_provider_results: 1,
    tokens_known: false,
    estimated_cost_usd: null,
  },
  findings_by_category: { competitor_branding: 4 },
  findings_by_severity: sev,
  truncated: false,
  limitations: "This report is not a legal or regulatory certification.",
};

describe("analytics", () => {
  it("shows counts as text with bars, and unknown usage as unknown", () => {
    render(<AnalyticsBody a={analytics()} />);
    const sevTable = screen.getByRole("table", { name: /Findings by severity/ });
    expect(within(sevTable).getByRole("row", { name: /Not reported 1/ })).toBeInTheDocument();
    expect(screen.getAllByText("Not reported").length).toBeGreaterThan(1);
    expect(screen.getByText("2 analysis(es)")).toBeInTheDocument();
  });

  it("an empty range is zero analyses, not zero findings", () => {
    render(<AnalyticsBody a={analytics({ videos_analysed: 0 })} />);
    expect(screen.getByText(/That is zero analyses, not zero findings/)).toBeInTheDocument();
  });

  it("formats unknown values honestly", () => {
    expect(known(null)).toBe("Not reported");
    expect(known(0)).toBe("0");
  });
});

describe("report", () => {
  it("states limitations, labels test-provider rows and never invents a cost", () => {
    render(<ReportBody report={report} />);
    expect(screen.getByText(/not a legal or regulatory certification/)).toBeInTheDocument();
    expect(screen.getByText("Test provider")).toBeInTheDocument();
    expect(screen.getByText(/Unknown \(prices not set/)).toBeInTheDocument();
    expect(screen.getByText("Not reported for every result")).toBeInTheDocument();
    expect(screen.getByText("f".repeat(64))).toBeInTheDocument();
  });

  it("generates a snapshot and opens it", async () => {
    const api = fakeApi({
      "GET /auth/session": { status: 200, body: SESSION },
      [`GET /projects/${PID}`]: { status: 200, body: project() },
      [`GET /projects/${PID}/reports`]: { status: 200, body: { items: [] } },
      [`POST /projects/${PID}/reports`]: { status: 201, body: report },
      [`GET /projects/${PID}/analytics`]: { status: 200, body: analytics() },
    });
    renderApp(
      <RequireSession>
        <ProjectReports projectId={PID} />
      </RequireSession>,
    );
    expect(await screen.findByText("No reports yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Generate report" }));
    await waitFor(() =>
      expect(push).toHaveBeenCalledWith(`/projects/${PID}/reports/rpt_0000000000000001`),
    );
    expect(api.calls.some((c) => c.method === "POST")).toBe(true);
  });
});

describe("report cost", () => {
  const withBasis = (...bases: string[]): Report => ({
    ...report,
    videos: bases.map((basis, i) => ({
      ...(report.videos[0] as Report["videos"][number]),
      video_id: `vid_${i}`,
      status: "analysed",
      cost: { basis, estimated_usd: 0 },
    })),
    totals: { ...report.totals, estimated_cost_usd: 0 },
  });

  it("never prices local-only analyses as an estimate", () => {
    expect(cost(withBasis("local", "local"))).toBe(
      "No per-call charge (local model on your hardware)",
    );
  });

  it("says which part of a mixed total is priced", () => {
    expect(cost(withBasis("local", "operator_prices"))).toMatch(/for Amazon Nova analyses/);
    expect(cost(withBasis("operator_prices"))).toBe(
      "≈ $0.0000 (estimate from operator-set prices)",
    );
  });

  it("keeps an unknown cost unknown", () => {
    expect(cost(report)).toMatch(/^Unknown/);
  });
});

describe("report-v2 (ADR 0030)", () => {
  const base = report.videos[0] as Report["videos"][number];
  const v2: Report = {
    ...report,
    schema_version: "report-v2",
    videos: [
      {
        ...base,
        is_test_provider: false,
        provider: "ollama",
        model_id: "qwen3.5:4b@d8b0f5e9760c",
        rule_checks: [
          {
            rule_id: "r_1",
            status: "not_observed",
            title: "Show Terms apply",
            kind: "required_visual",
            detail: "None of the listed text was recognised on screen.",
          },
        ],
        issues: [
          {
            issue_id: "iss_1",
            source: "visual",
            title: "Possible competitor branding",
            rule_title: "No rival cola",
            time_label: "0:03–0:05",
            severity: "high",
            observed: "A red can reading RIVALCOLA.",
            why_it_matters: "Your rule “No rival cola”: Any rival cola brand.",
            certainty: "text_confirmed",
            certainty_basis: "The listed text was read on screen at 0:03.",
            recommended_action: "Review the highlighted region.",
            needs_review: true,
            evidence: { frame_number: 3, timestamp: 3, bounding_box: [100, 200, 300, 400] },
            correction: { state: "verified", stage: "Verified", is_compliance_claim: true },
            frame_url: "/videos/vid_1/frames/3/image?access_token=t",
          },
        ],
        issue_counts: { high: 1, medium: 0, low: 0 },
        set_aside: 0,
        issues_truncated: false,
      },
    ],
    totals: { ...report.totals, issues: 1, issues_needing_review: 1, issues_resolved: 1 },
  };

  it("leads with a summary, then each issue with its reason, action and evidence", () => {
    render(<ReportBody report={v2} />);
    expect(
      screen.getByText(
        /1 issue found; 1 need human confirmation; 1 resolved by a verified correction; 0 still open/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Why it matters")).toBeInTheDocument();
    expect(screen.getByText("Correction verified for this issue")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Analysed frame at 0:03–0:05" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Show Terms apply Not seen/ })).toBeInTheDocument();
    // Model digests and integrity data are not in the main reading flow.
    expect(
      screen.getByText("Technical details and integrity").closest("details"),
    ).not.toHaveAttribute("open");
  });

  it("lists a corrected output under its advert, not as another advert", () => {
    const source = v2.videos[0] as Report["videos"][number];
    const withOutput: Report = {
      ...v2,
      videos: [
        source,
        {
          ...source,
          video_id: "vid_out",
          filename: "cut (corrected).mp4",
          corrected_from: "vid_1",
        },
      ],
      totals: { ...v2.totals, corrected_versions: 1 },
    };
    render(<ReportBody report={withOutput} />);
    expect(
      screen.getByRole("heading", { name: "Corrected version of cut.mp4" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "cut (corrected).mp4" })).not.toBeInTheDocument();
    expect(screen.getByText(/1 corrected version listed under its advert/)).toBeInTheDocument();
  });

  it("a v1 snapshot still renders and says it predates issue summaries", () => {
    render(<ReportBody report={report} />);
    expect(screen.getByText(/predates issue summaries/)).toBeInTheDocument();
  });
});
