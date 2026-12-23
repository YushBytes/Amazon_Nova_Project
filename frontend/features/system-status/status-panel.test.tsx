import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StatusPanel } from "./status-panel";

type Routes = Record<string, { status: number; body: unknown } | "offline">;

const HEALTHY: Routes = {
  "/health/live": { status: 200, body: { status: "alive", mode: "worker" } },
  "/health/ready": {
    status: 200,
    body: {
      status: "ready",
      checks: [
        { name: "configuration", ok: true, detail: "validated at startup" },
        { name: "mongodb", ok: true, detail: "ok" },
      ],
    },
  },
  "/health/worker": {
    status: 200,
    body: {
      status: "ok",
      execution_mode: "worker",
      counts: { queued: 3 },
      active: 0,
      abandoned: 0,
      note: "Inferred from the job queue; the worker process is not contacted.",
    },
  },
};

const OFFLINE: Routes = {
  "/health/live": "offline",
  "/health/ready": "offline",
  "/health/worker": "offline",
};

/** Routes fetch by path; returns the mock so tests can count calls. */
function serve(routes: Routes) {
  const fetchMock = vi.fn(async (url: URL | string) => {
    const route = routes[new URL(String(url)).pathname];
    if (!route || route === "offline") throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(route.body), {
      status: route.status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("StatusPanel", () => {
  it("shows a labelled loading state, then the real answers", async () => {
    serve(HEALTHY);
    render(<StatusPanel />);

    expect(screen.getByText("Checking NovaFlow…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /check again/i })).toBeDisabled();

    expect(await screen.findByText("All reported checks pass")).toBeInTheDocument();
    expect(screen.getByText("Responding")).toBeInTheDocument();
    expect(screen.getByText("Ready")).toBeInTheDocument();
    expect(screen.getByText("Healthy")).toBeInTheDocument();
    // Counts come from the response, not from the UI.
    expect(screen.getByText("Queued").nextElementSibling).toHaveTextContent("3");
  });

  it("says what it does not check, so a pass cannot be over-read", async () => {
    serve(HEALTHY);
    render(<StatusPanel />);
    expect(await screen.findByText(/do not test video analysis/)).toBeInTheDocument();
  });

  it("keeps internal details (endpoint paths, API address, infrastructure names) off the page", async () => {
    serve(HEALTHY);
    const { container } = render(<StatusPanel />);
    await screen.findByText("All reported checks pass");
    expect(container).not.toHaveTextContent(
      /\/health\/|localhost|mongodb|DynamoDB|S3|Bedrock|worker|lease|Execution mode|backend/i,
    );
  });

  it("reports an unreachable backend and recovers on an explicit retry", async () => {
    const fetchMock = serve(OFFLINE);
    const user = userEvent.setup();
    render(<StatusPanel />);

    expect(await screen.findByText("Service unreachable")).toBeInTheDocument();
    expect(screen.getAllByText("Unreachable")).toHaveLength(3);
    expect(screen.queryByText("Jobs by state")).not.toBeInTheDocument();
    const callsAfterLoad = fetchMock.mock.calls.length;

    serve(HEALTHY);
    await user.click(screen.getByRole("button", { name: /check again/i }));
    expect(await screen.findByText("All reported checks pass")).toBeInTheDocument();
    expect(callsAfterLoad).toBe(3); // exactly one GET per endpoint, no silent retries
  });

  it("shows a degraded backend from its 503 bodies instead of failing", async () => {
    serve({
      ...HEALTHY,
      "/health/ready": {
        status: 503,
        body: {
          status: "not_ready",
          checks: [{ name: "mongodb", ok: false, detail: "timed out" }],
        },
      },
      "/health/worker": {
        status: 503,
        body: { status: "unknown", detail: "job store unreachable" },
      },
    });
    render(<StatusPanel />);

    expect(await screen.findByText("Service needs attention")).toBeInTheDocument();
    expect(screen.getByText("Not ready")).toBeInTheDocument();
    expect(screen.getAllByText("Database: not ready").length).toBeGreaterThan(0);
    expect(screen.getByText("Unknown")).toBeInTheDocument();
  });

  it("announces loading, then the result, through ONE persistent live region", async () => {
    // Screen readers often ignore text that arrives inside a newly inserted
    // live region, so the same element must exist first and change its text.
    serve(HEALTHY);
    const user = userEvent.setup();
    render(<StatusPanel />);

    const regions = screen.getAllByRole("status");
    expect(regions).toHaveLength(1);
    const live = regions[0]!;
    expect(live).toHaveTextContent("Checking NovaFlow…");

    await waitFor(() => expect(live).toHaveTextContent("All reported checks pass"));
    expect(screen.getAllByRole("status")).toEqual([live]); // still the same, single element

    await user.click(screen.getByRole("button", { name: /check again/i }));
    await waitFor(() => expect(live).toHaveTextContent("All reported checks pass"));
    expect(screen.getAllByRole("status")).toEqual([live]);
  });

  it("announces an unreachable backend through the same live region", async () => {
    serve(OFFLINE);
    render(<StatusPanel />);
    const live = screen.getByRole("status");
    await waitFor(() => expect(live).toHaveTextContent("Service unreachable"));
  });
});
