import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, project, renderApp, type Routes } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { ProjectSettings } from "@/features/projects/project-detail";
import { VideoWorkspace } from "@/features/videos/video-workspace";
import { PolicyLibrary } from "./policy-library";
import { PolicyDetail } from "./policy-editor";

const router = { replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/policies",
}));

const POL = "5f0c2a8e-0000-4000-8000-0000000000aa";
const PID = "7c2b3c3e-0000-4000-8000-000000000001";
const VID = "vid_0000abcd";
const SIGNED_IN: Routes = { "GET /auth/session": { status: 200, body: SESSION } };

const RULES = [
  {
    rule_id: "r_00000000aa",
    kind: "prohibited_visual",
    title: "No rival logos",
    description: "Any rival soft-drink logo.",
    category: "competitor",
    severity: "high",
    check: null,
    value: null,
  },
  {
    rule_id: "r_00000000bb",
    kind: "media",
    title: "At most 30 s",
    description: "",
    category: "format",
    severity: "low",
    check: "max_duration_seconds",
    value: 30,
  },
];

function policy(over: Record<string, unknown> = {}) {
  return {
    policy_id: POL,
    name: "Retail 2027",
    description: "",
    lifecycle: "active",
    revision: 3,
    latest_version: 1,
    draft_rules: RULES,
    draft_counts: { model_judged: 1, deterministic: 1, not_checked: 0 },
    unpublished_changes: false,
    versions: [
      { version: 1, published_at: "2026-12-19T09:00:00Z", rule_count: 2, content_sha256: "ab" },
    ],
    projects_using: 0,
    created_at: "2026-12-19T08:00:00Z",
    updated_at: "2026-12-19T09:00:00Z",
    archived_at: null,
    ...over,
  };
}

const PREVIEW_OK = {
  status: 200,
  body: {
    valid: true,
    issues: [],
    counts: { model_judged: 1, deterministic: 1, not_checked: 0 },
    compiled_chars: 2100,
    max_compiled_chars: 14000,
    max_rules: 30,
  },
};

function signedIn(routes: Routes, ui: React.ReactNode) {
  const api = fakeApi({ ...SIGNED_IN, ...routes });
  renderApp(<RequireSession>{ui}</RequireSession>);
  return api;
}

beforeEach(() => router.push.mockReset());
afterEach(() => vi.unstubAllGlobals());

describe("policy library", () => {
  it("lists real policies with their published state", async () => {
    signedIn(
      {
        "GET /policies?lifecycle=active": {
          status: 200,
          body: {
            items: [
              {
                policy_id: POL,
                name: "Retail 2027",
                description: "Shelf ads",
                lifecycle: "active",
                latest_version: 2,
                rule_count: 4,
                updated_at: "2026-12-19T09:00:00Z",
              },
              {
                policy_id: "6f0c2a8e-0000-4000-8000-0000000000bb",
                name: "Draft only",
                description: "",
                lifecycle: "active",
                latest_version: 0,
                rule_count: 0,
                updated_at: "2026-12-19T09:00:00Z",
              },
            ],
          },
        },
      },
      <PolicyLibrary />,
    );
    expect(await screen.findByRole("link", { name: "Retail 2027" })).toHaveAttribute(
      "href",
      `/policies/${POL}`,
    );
    expect(screen.getByText("Version 2")).toBeInTheDocument();
    expect(screen.getByText("Not published")).toBeInTheDocument();
  });

  it("explains the baseline when there are no policies, and a failure offers a retry", async () => {
    let fail = true;
    signedIn(
      {
        "GET /policies?lifecycle=active": () =>
          fail ? { status: 503, body: { detail: "down" } } : { status: 200, body: { items: [] } },
      },
      <PolicyLibrary />,
    );
    expect(
      await screen.findByText("Policies could not be loaded", {}, { timeout: 5000 }),
    ).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No brand policies yet")).toBeInTheDocument();
    expect(screen.getByText(/fixed baseline/)).toBeInTheDocument();
  });

  it("creates a policy and opens it", async () => {
    const api = signedIn(
      {
        "GET /policies?lifecycle=active": { status: 200, body: { items: [] } },
        "POST /policies": { status: 201, body: policy({ latest_version: 0, versions: [] }) },
      },
      <PolicyLibrary />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "New policy" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create policy" }));
    expect(within(dialog).getByText("Give the policy a name.")).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Name"), "Retail 2027");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create policy" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/policies/${POL}`));
    expect(api.calls.find((c) => c.method === "POST")?.body).toEqual({
      name: "Retail 2027",
      description: "",
    });
  });
});

describe("policy editor", () => {
  function editor(routes: Routes = {}, body = policy()) {
    // The server's current copy: a successful change replaces it, as a real
    // refetch after the change would.
    let current: unknown = body;
    const changing = (answer: Routes[string]) =>
      typeof answer === "object" && answer.status === 200
        ? () => {
            current = answer.body;
            return answer;
          }
        : answer;
    const wrapped = Object.fromEntries(
      Object.entries(routes).map(([key, answer]) => [
        key,
        key.startsWith("PATCH") || key.endsWith("/publish") ? changing(answer) : answer,
      ]),
    ) as Routes;
    return signedIn(
      {
        [`GET /policies/${POL}`]: () => ({ status: 200, body: current }),
        "POST /policies/preview": PREVIEW_OK,
        ...wrapped,
      },
      <PolicyDetail policyId={POL} />,
    );
  }

  it("shows each rule with who decides it, and a validation preview", async () => {
    editor();
    expect(await screen.findByDisplayValue("No rival logos")).toBeInTheDocument();
    expect(screen.getByText("Model judgment, per sampled frame")).toBeInTheDocument();
    expect(screen.getByText("Measured exactly from the file")).toBeInTheDocument();
    expect(await screen.findByText("Valid")).toBeInTheDocument();
    expect(screen.getByText(/2,100 of 14,000 characters/)).toBeInTheDocument();
    // Nothing to publish: the draft matches version 1.
    expect(screen.getByRole("button", { name: "Publish version 2" })).toBeDisabled();
  });

  it("saves the draft with its revision, then publishes only after confirmation", async () => {
    const api = editor({
      [`PATCH /policies/${POL}`]: {
        status: 200,
        body: policy({
          revision: 4,
          unpublished_changes: true,
          draft_rules: [{ ...RULES[0], title: "No rival marks" }, RULES[1]],
        }),
      },
      [`POST /policies/${POL}/publish`]: {
        status: 200,
        body: policy({ revision: 5, latest_version: 2 }),
      },
    });
    const title = await screen.findByDisplayValue("No rival logos");
    await userEvent.clear(title);
    await userEvent.type(title, "No rival marks");
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish version 2" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PATCH")).toBe(true));
    const patch = api.calls.find((c) => c.method === "PATCH");
    expect((patch?.body as { revision: number }).revision).toBe(3);

    const publish = await screen.findByRole("button", { name: "Publish version 2" });
    await waitFor(() => expect(publish).toBeEnabled());
    await userEvent.click(publish);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/permanent/)).toBeInTheDocument();
    expect(api.calls.some((c) => c.path.endsWith("/publish"))).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "Publish" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.path.endsWith("/publish"))?.body).toEqual({ revision: 4 }),
    );
  });

  it("shows located validation problems from the server", async () => {
    editor({
      "POST /policies/preview": {
        status: 200,
        body: {
          ...PREVIEW_OK.body,
          valid: false,
          issues: [
            { rule_index: 0, field: "description", message: "must not contain ` < > { or }" },
          ],
        },
      },
    });
    expect(await screen.findByText("1 problem")).toBeInTheDocument();
    expect(screen.getByText("must not contain ` < > { or }")).toBeInTheDocument();
  });

  it("a revision conflict explains itself and offers to load the latest", async () => {
    editor({
      [`PATCH /policies/${POL}`]: {
        status: 409,
        body: { detail: "changed", code: "revision_conflict" },
      },
    });
    const title = await screen.findByDisplayValue("No rival logos");
    await userEvent.type(title, "!");
    await userEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(await screen.findByText(/changed somewhere else/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Load the latest version" })).toBeInTheDocument();
  });

  it("an archived policy is read-only", async () => {
    editor({}, policy({ lifecycle: "archived", archived_at: "2026-12-19T10:00:00Z" }));
    expect(await screen.findByText(/Archived policies are read-only/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save draft" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Restore" })).toBeInTheDocument();
  });

  it("another account's policy reads as not found", async () => {
    signedIn(
      {
        [`GET /policies/${POL}`]: {
          status: 404,
          body: { detail: "Policy not found", code: "policy_not_found" },
        },
      },
      <PolicyDetail policyId={POL} />,
    );
    expect(await screen.findByText("Policy not found")).toBeInTheDocument();
  });
});

describe("project policy assignment", () => {
  it("shows the pinned version and who may change it", async () => {
    signedIn(
      {
        [`GET /projects/${PID}`]: {
          status: 200,
          body: project({ policy: { policy_id: POL, version: 1, name: "Retail 2027" } }),
        },
        "GET /policies?lifecycle=active": { status: 200, body: { items: [] } },
        [`GET /policies/${POL}`]: { status: 200, body: policy() },
      },
      <ProjectSettings projectId={PID} />,
    );
    expect(await screen.findByRole("link", { name: "Retail 2027" })).toBeInTheDocument();
    expect(screen.getByText("v1")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Save policy" })).toBeDisabled();
  });
});

describe("policy outcomes in the workspace", () => {
  it("lists every rule's outcome, never 'compliant', and names findings by rule", async () => {
    const result = {
      attempt: 1,
      provider: "bedrock",
      is_test_provider: false,
      frames_analyzed: 4,
      frames_reused: 0,
      frames_truncated: false,
      detections: 1,
      policy: {
        policy_id: POL,
        version: 1,
        name: "Retail 2027",
        content_sha256: "ab",
        rules: RULES.map((r) => ({ ...r, description: undefined })),
        rule_checks: [
          {
            rule_id: "r_00000000aa",
            kind: "prohibited_visual",
            status: "findings",
            detail: "1 finding(s) in sampled frames.",
          },
          {
            rule_id: "r_00000000bb",
            kind: "media",
            status: "passed",
            detail: "Duration 4.0 s; the limit is 30 s.",
          },
          {
            rule_id: "r_00000000cc",
            kind: "required_visual",
            status: "not_observed",
            detail: "None of the listed text was recognised on screen.",
            checked_by: "recognised_text",
          },
        ],
      },
    };
    signedIn(
      {
        [`GET /projects/${PID}`]: { status: 200, body: project() },
        [`GET /videos/${VID}`]: {
          status: 200,
          body: {
            video_id: VID,
            project_id: PID,
            original_filename: "cut.mp4",
            created_at: "2026-12-19T09:00:00Z",
            updated_at: "2026-12-19T09:05:00Z",
            upload: { state: "complete" },
            job: {
              state: "completed",
              stage: "Analysis complete",
              is_terminal: true,
              is_active: false,
              attempt: 1,
              max_attempts: 3,
              recovered_count: 0,
              retry_available: true,
            },
            result,
          },
        },
        [`GET /videos/${VID}/findings`]: {
          status: 200,
          body: {
            video_id: VID,
            published: true,
            attempt: 1,
            provider: "bedrock",
            items: [
              {
                finding_id: "1:1:0",
                frame_number: 1,
                detection_index: 0,
                timestamp: 1,
                category: "competitor",
                category_key: "competitor",
                description: "A rival can.",
                rule_id: "r_00000000aa",
              },
            ],
            next_cursor: null,
          },
        },
      },
      <VideoWorkspace projectId={PID} videoId={VID} />,
    );
    const checks = await screen.findByRole("list", { name: "Outcome per rule" });
    expect(within(checks).getByText("Findings")).toBeInTheDocument();
    expect(within(checks).getByText("Passed")).toBeInTheDocument();
    expect(within(checks).getByText("Measured exactly from the file")).toBeInTheDocument();
    // A text-checked rule says so, not "model judgment" (ADR 0030).
    expect(
      within(checks).getByText("Listed text, read on screen in sampled frames"),
    ).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/compliant/i);
    const list = await screen.findByRole("list", { name: "Findings, in time order" });
    expect(within(list).getByText("No rival logos")).toBeInTheDocument();
  });
});

describe("policy editor - rule editing", () => {
  function open(routes: Routes = {}, body = policy()) {
    return signedIn(
      {
        [`GET /policies/${POL}`]: { status: 200, body },
        "POST /policies/preview": PREVIEW_OK,
        ...routes,
      },
      <PolicyDetail policyId={POL} />,
    );
  }

  it("edits a media rule's limit as a number and sends it", async () => {
    const api = open({
      [`PATCH /policies/${POL}`]: { status: 200, body: policy({ revision: 4 }) },
    });
    const limit = await screen.findByLabelText("Limit");
    expect(limit).toHaveValue(30);
    await userEvent.clear(limit);
    await userEvent.type(limit, "45");
    await userEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PATCH")).toBe(true));
    const sent = api.calls.find((c) => c.method === "PATCH")?.body as {
      rules: { value: unknown }[];
    };
    expect(sent.rules[1]?.value).toBe(45);
  });

  it("adds, removes and discards rules locally until saved", async () => {
    const api = open();
    await screen.findByDisplayValue("No rival logos");
    await userEvent.click(screen.getByRole("button", { name: "Add rule" }));
    expect(screen.getAllByLabelText("Title")).toHaveLength(3);
    await userEvent.click(screen.getByRole("button", { name: "Remove rule 1" }));
    expect(screen.queryByDisplayValue("No rival logos")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Discard changes" }));
    expect(screen.getByDisplayValue("No rival logos")).toBeInTheDocument();
    expect(screen.queryByText("Unsaved changes")).not.toBeInTheDocument();
    expect(api.calls.some((c) => c.method === "PATCH")).toBe(false);
  });

  it("an empty draft explains what a rule can be and cannot be published", async () => {
    open({}, policy({ draft_rules: [], latest_version: 0, versions: [] }));
    expect(await screen.findByText("No rules yet")).toBeInTheDocument();
    expect(screen.getByText("Add at least one rule to publish.")).toBeInTheDocument();
    expect(screen.getByText(/Nothing published yet/)).toBeInTheDocument();
  });

  it("an audio rule takes phrases matched in the transcript, and says how it is decided", async () => {
    open(
      {},
      policy({
        draft_rules: [
          {
            ...RULES[0],
            rule_id: "r_00000000cc",
            kind: "audio_content",
            title: "No guarantees",
            phrases: ["guaranteed"],
            phrase_mode: "prohibited",
          },
        ],
      }),
    );
    expect(
      await screen.findByText("Exact phrases, matched in the English transcript"),
    ).toBeInTheDocument();
    const phrases = screen.getByLabelText("Phrases, one per line");
    expect(phrases).toHaveValue("guaranteed");
    await userEvent.type(phrases, "{enter}risk free");
    expect(phrases).toHaveValue("guaranteed\nrisk free");
    expect(screen.getByText(/never as passed/)).toBeInTheDocument();
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
  });

  it("opens a published version's exact rules", async () => {
    open({
      [`GET /policies/${POL}/versions/1`]: {
        status: 200,
        body: {
          policy_id: POL,
          version: 1,
          name: "Retail 2027",
          description: "",
          rules: RULES,
          counts: { model_judged: 1, deterministic: 1, not_checked: 0 },
          content_sha256: "ab",
          template_version: "policy-template-v1",
          published_at: "2026-12-19T09:00:00Z",
        },
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: /Version 1/ }));
    const rules = await screen.findByRole("list", { name: "Rules of version 1" });
    expect(within(rules).getByText("At most 30 s long", { exact: false })).toBeInTheDocument();
    expect(within(rules).getByText("r_00000000aa")).toBeInTheDocument();
  });

  it("archiving a policy in use explains why it was refused", async () => {
    open(
      {
        [`POST /policies/${POL}/archive`]: {
          status: 409,
          body: { detail: "1 project(s) use this policy.", code: "policy_in_use" },
        },
      },
      policy({ projects_using: 1 }),
    );
    expect(await screen.findByText("Used by 1 project")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Archive" }));
    expect(await screen.findByText("1 project(s) use this policy.")).toBeInTheDocument();
  });

  it("a load failure offers a retry", async () => {
    signedIn(
      { [`GET /policies/${POL}`]: { status: 500, body: { detail: "x" } } },
      <PolicyDetail policyId={POL} />,
    );
    expect(
      await screen.findByText("The policy could not be loaded", {}, { timeout: 5000 }),
    ).toBeInTheDocument();
  });
});

describe("project policy assignment - edge cases", () => {
  it("a pinned policy with no published version says to publish first", async () => {
    signedIn(
      {
        [`GET /projects/${PID}`]: {
          status: 200,
          body: project({ policy: { policy_id: POL, version: 1, name: "Retail 2027" } }),
        },
        "GET /policies?lifecycle=active": { status: 200, body: { items: [] } },
        [`GET /policies/${POL}`]: {
          status: 200,
          body: policy({ versions: [], latest_version: 0 }),
        },
      },
      <ProjectSettings projectId={PID} />,
    );
    expect(await screen.findByText(/has no published version yet/)).toBeInTheDocument();
  });

  it("a legacy assignee sees the policy but cannot change it", async () => {
    signedIn(
      {
        [`GET /projects/${PID}`]: { status: 200, body: project({ access: "assigned" }) },
        "GET /policies?lifecycle=active": { status: 200, body: { items: [] } },
      },
      <ProjectSettings projectId={PID} />,
    );
    expect(
      await screen.findByText("Only the project's owner can change its policy."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save policy" })).not.toBeInTheDocument();
  });
});
