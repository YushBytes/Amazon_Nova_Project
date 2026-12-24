import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, project, renderApp, type Routes } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { Dashboard } from "@/features/dashboard/dashboard";
import { ProjectList } from "./project-list";
import { ProjectOverview, ProjectSettings } from "./project-detail";

const router = { replace: vi.fn(), push: vi.fn() };
let search = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => search,
  usePathname: () => "/projects",
}));

const SIGNED_IN = { "GET /auth/session": { status: 200, body: SESSION } };
const SUMMARY = {
  "GET /projects/summary": { status: 200, body: { active: 2, archived: 0, assigned: 0 } },
};

function page(items: unknown[], next_cursor: string | null = null) {
  return { status: 200, body: { items, next_cursor } };
}

function signedIn(routes: Routes, ui: React.ReactNode) {
  const api = fakeApi({ ...SIGNED_IN, ...SUMMARY, ...routes });
  renderApp(<RequireSession>{ui}</RequireSession>);
  return api;
}

beforeEach(() => {
  router.replace.mockReset();
  router.push.mockReset();
  search = new URLSearchParams();
});
afterEach(() => vi.unstubAllGlobals());

describe("RequireSession", () => {
  it("sends an anonymous visitor to sign in, remembering the page", async () => {
    fakeApi({ "GET /auth/session": { status: 401, body: { code: "not_authenticated" } } });
    renderApp(
      <RequireSession>
        <p>secret page</p>
      </RequireSession>,
    );
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/sign-in?next=%2Fprojects"));
    expect(screen.queryByText("secret page")).not.toBeInTheDocument();
  });
});

describe("ProjectList", () => {
  it("lists the server's projects with state and a row menu", async () => {
    signedIn(
      {
        "GET /projects": page([
          project(),
          project({
            project_id: "7c2b3c3e-0000-4000-8000-000000000002",
            name: "Winter",
            description: "",
          }),
        ]),
      },
      <ProjectList />,
    );
    const list = await screen.findByRole("list", { name: "Projects" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(within(list).getByRole("link", { name: "Spring launch" })).toHaveAttribute(
      "href",
      "/projects/7c2b3c3e-0000-4000-8000-000000000001",
    );
    expect(within(list).getByText("No description")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Active (2)" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("an empty workspace invites the first project", async () => {
    signedIn({ "GET /projects": page([]) }, <ProjectList />);
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create your first project" }));
    expect(screen.getByRole("dialog", { name: "New project" })).toBeInTheDocument();
  });

  it("a failed load is an error with a retry, never an empty list", async () => {
    signedIn(
      {
        "GET /projects": {
          status: 503,
          body: {
            detail: "Projects are temporarily unavailable. Try again shortly.",
            code: "store_unavailable",
          },
        },
      },
      <ProjectList />,
    );
    expect(
      await screen.findByText("Projects could not be loaded", {}, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(screen.queryByText("No projects yet")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("asks the server for the next page with its cursor", async () => {
    const api = signedIn(
      {
        "GET /projects": () =>
          api.calls.filter((c) => c.path === "/projects").length === 1
            ? page([project()], "CURSOR1")
            : page([
                project({ project_id: "7c2b3c3e-0000-4000-8000-000000000009", name: "Later" }),
              ]),
      },
      <ProjectList />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Load more projects" }));
    expect(await screen.findByRole("link", { name: "Later" })).toBeInTheDocument();
    const second = api.calls.filter((c) => c.path === "/projects")[1]!;
    expect(second.url.searchParams.get("cursor")).toBe("CURSOR1");
    expect(screen.queryByRole("button", { name: "Load more projects" })).not.toBeInTheDocument();
  });

  it("a search is sent to the server and kept in the URL", async () => {
    search = new URLSearchParams({ q: "spring" });
    const api = signedIn({ "GET /projects": page([]) }, <ProjectList />);
    expect(await screen.findByText("No projects match “spring”")).toBeInTheDocument();
    expect(api.calls.find((c) => c.path === "/projects")!.url.searchParams.get("q")).toBe("spring");
    await userEvent.type(screen.getByLabelText("Search by name"), " launch");
    await waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith("/projects?q=spring+launch", { scroll: false }),
    );
  });

  it("archiving asks first, then sends the revision it was shown", async () => {
    const api = signedIn(
      {
        "GET /projects": page([project({ revision: 3 })]),
        "POST /projects/7c2b3c3e-0000-4000-8000-000000000001/archive": {
          status: 200,
          body: project({ revision: 4, lifecycle: "archived" }),
        },
      },
      <ProjectList />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Actions for Spring launch" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Archive…" }));
    const dialog = screen.getByRole("dialog", { name: "Archive “Spring launch”?" });
    expect(api.calls.filter((c) => c.method === "POST")).toEqual([]);
    await userEvent.click(within(dialog).getByRole("button", { name: "Archive project" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const archive = api.calls.find((c) => c.path.endsWith("/archive"))!;
    expect(archive.body).toEqual({ revision: 3 });
    expect((archive.init.headers as Record<string, string>)["X-CSRF-Token"]).toBe(
      SESSION.csrf_token,
    );
  });

  it("creating a project validates, then opens the new project", async () => {
    const api = signedIn(
      {
        "GET /projects": page([]),
        "POST /projects": { status: 201, body: project({ name: "New one" }) },
      },
      <ProjectList />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "New project" }));
    const dialog = screen.getByRole("dialog", { name: "New project" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Create project" }));
    expect(within(dialog).getByText("Give the project a name.")).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Name"), "  New one ");
    await userEvent.type(screen.getByLabelText("Your brand names"), "NovaFlow, NOVA,");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create project" }));
    await waitFor(() =>
      expect(router.push).toHaveBeenCalledWith("/projects/7c2b3c3e-0000-4000-8000-000000000001"),
    );
    expect(api.calls.find((c) => c.method === "POST")!.body).toEqual({
      name: "New one",
      description: "",
      brand_names: ["NovaFlow", "NOVA"],
    });
  });
});

describe("project detail", () => {
  const ID = "7c2b3c3e-0000-4000-8000-000000000001";

  it("never confirms that someone else's project exists", async () => {
    signedIn(
      {
        [`GET /projects/${ID}`]: {
          status: 404,
          body: { detail: "Project not found", code: "project_not_found" },
        },
      },
      <ProjectOverview projectId={ID} />,
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Project not found" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/belongs to another account/)).toBeInTheDocument();
  });

  it("shows real metadata, the video library, and labels unbuilt sections", async () => {
    signedIn(
      {
        [`GET /projects/${ID}`]: { status: 200, body: project() },
        [`GET /projects/${ID}/videos`]: { status: 200, body: { items: [], next_cursor: null } },
      },
      <ProjectOverview projectId={ID} />,
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Spring launch" }),
    ).toBeInTheDocument();
    // The internal project id is not shown as page content.
    expect(screen.queryByText(ID)).not.toBeInTheDocument();
    // Upgrade Phase 3 built videos: a real library, no longer a placeholder.
    expect(await screen.findByText("No videos yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload video" })).toBeInTheDocument();
    expect(screen.queryByText("Not built yet · Phase 3")).not.toBeInTheDocument();
    // Upgrade Phase 4 built brand policies: the project names its policy instead.
    expect(screen.queryByText("Not built yet · Phase 4")).not.toBeInTheDocument();
    expect(screen.getByText("General check (no brand policy)")).toBeInTheDocument();
    // Every planned area is built now; nothing is advertised as unbuilt.
    expect(screen.queryByText(/Not built yet/)).not.toBeInTheDocument();
  });

  it("an archived project says so and offers restore, not edit", async () => {
    signedIn(
      {
        [`GET /projects/${ID}`]: {
          status: 200,
          body: project({ lifecycle: "archived", archived_at: "2026-12-14T11:00:00Z" }),
        },
      },
      <ProjectOverview projectId={ID} />,
    );
    expect(await screen.findByText(/Restore it to make changes/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Restore" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Edit" })).not.toBeInTheDocument();
  });

  it("a shared legacy project is read-only", async () => {
    signedIn(
      {
        [`GET /projects/${ID}`]: {
          status: 200,
          body: project({ access: "assigned", migrated: true }),
        },
      },
      <ProjectSettings projectId={ID} />,
    );
    expect(
      await screen.findByText("You can read this project but not change it."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save changes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Archive" })).not.toBeInTheDocument();
  });

  it("a stale edit explains the conflict and can load the latest version", async () => {
    let version = 1;
    const api = signedIn(
      {
        [`GET /projects/${ID}`]: () => ({
          status: 200,
          body: project({
            revision: version,
            name: version === 1 ? "Spring launch" : "Changed elsewhere",
          }),
        }),
        [`PATCH /projects/${ID}`]: {
          status: 409,
          body: { detail: "x", code: "revision_conflict" },
          headers: { "X-Current-Revision": "2" },
        },
      },
      <ProjectSettings projectId={ID} />,
    );
    const name = await screen.findByLabelText("Name");
    await userEvent.clear(name);
    await userEvent.type(name, "My edit");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(
      await screen.findByText(/changed somewhere else since you opened it/),
    ).toBeInTheDocument();
    expect(api.calls.find((c) => c.method === "PATCH")!.body).toEqual({
      revision: 1,
      name: "My edit",
      description: "30s vertical cut",
      brand_names: [],
    });
    version = 2;
    await userEvent.click(screen.getByRole("button", { name: "Load the latest version" }));
    await waitFor(() => expect(screen.getByLabelText("Name")).toHaveValue("Changed elsewhere"));
  });
});

describe("Dashboard", () => {
  it("greets the account by name and shows real counts only", async () => {
    signedIn({ "GET /projects": page([project()]) }, <Dashboard />);
    expect(await screen.findByRole("heading", { level: 1, name: /, Ada\.$/ })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "2" })).toHaveAttribute("href", "/projects");
    expect(screen.getByRole("link", { name: "Spring launch" })).toBeInTheDocument();
    // No invented metrics: nothing about analysed videos, scores or findings.
    expect(document.body.textContent).not.toMatch(/videos analy[sz]ed|compliance score|%/i);
    // Every area is built: the dashboard must not claim otherwise (audit D-003).
    expect(screen.queryByText(/Not built yet/)).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/fixed baseline policy/);
  });
});

describe("failure handling", () => {
  const ID = "7c2b3c3e-0000-4000-8000-000000000001";

  it("maps each project error code to words a person can act on", async () => {
    const { projectErrorMessage } = await import("./project-dialogs");
    const { ApiError } = await import("@/lib/api/client");
    const err = (code: string, detail?: string) => new ApiError("http", "x", 409, { code, detail });
    expect(projectErrorMessage(err("revision_conflict"))).toMatch(/changed somewhere else/);
    expect(
      projectErrorMessage(
        err("lifecycle_conflict", "This project is archived. Restore it before editing."),
      ),
    ).toBe("This project is archived. Restore it before editing.");
    expect(projectErrorMessage(err("project_not_found"))).toMatch(
      /no longer exists, or you no longer have access/,
    );
    expect(projectErrorMessage(err("read_only"))).toMatch(/read-only/);
    expect(projectErrorMessage(new ApiError("network", "x"))).toMatch(/could not be reached/);
  });

  it("a failed archive keeps the dialog open with the reason", async () => {
    signedIn(
      {
        "GET /projects": page([project()]),
        [`POST /projects/${ID}/archive`]: {
          status: 409,
          body: { detail: "x", code: "revision_conflict" },
        },
      },
      <ProjectList />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Actions for Spring launch" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Archive…" }));
    await userEvent.click(screen.getByRole("button", { name: "Archive project" }));
    const dialog = screen.getByRole("dialog");
    expect(await within(dialog).findByText(/changed somewhere else/)).toBeInTheDocument();
  });

  it("a failed restore is reported, and nothing is shown as restored", async () => {
    search = new URLSearchParams({ view: "archived" });
    signedIn(
      {
        "GET /projects": page([
          project({ lifecycle: "archived", archived_at: "2026-12-14T11:00:00Z", revision: 2 }),
        ]),
        [`POST /projects/${ID}/restore`]: {
          status: 409,
          body: { detail: "This project is already active.", code: "lifecycle_conflict" },
        },
      },
      <ProjectList />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Actions for Spring launch" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Restore" }));
    expect((await screen.findAllByText("Not restored")).length).toBeGreaterThan(0);
    expect(screen.queryByText("Project restored")).not.toBeInTheDocument();
  });

  it("a failure while loading more keeps the loaded rows and offers a retry", async () => {
    const api = signedIn(
      {
        "GET /projects": () =>
          api.calls.filter((c) => c.path === "/projects").length === 1
            ? page([project()], "CURSOR1")
            : {
                status: 503,
                body: {
                  detail: "Projects are temporarily unavailable. Try again shortly.",
                  code: "store_unavailable",
                },
              },
      },
      <ProjectList />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Load more projects" }));
    expect(
      await screen.findByText("More projects could not be loaded", {}, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Spring launch" })).toBeInTheDocument();
  });

  it.each([
    ["archived", "Nothing archived"],
    ["assigned", "Nothing shared with you"],
  ])("an empty %s view explains itself", async (view, text) => {
    search = new URLSearchParams({ view });
    signedIn({ "GET /projects": page([]) }, <ProjectList />);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("a store outage on a project page is 'unavailable' with a retry, not 'not found'", async () => {
    signedIn(
      {
        [`GET /projects/${ID}`]: {
          status: 503,
          body: {
            detail: "Projects are temporarily unavailable. Try again shortly.",
            code: "store_unavailable",
          },
        },
      },
      <ProjectOverview projectId={ID} />,
    );
    expect(
      await screen.findByRole(
        "heading",
        { level: 1, name: "Project unavailable" },
        { timeout: 5000 },
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Projects are temporarily unavailable. Try again shortly."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("a malformed project body is an error, never rendered", async () => {
    signedIn(
      { [`GET /projects/${ID}`]: { status: 200, body: { project_id: ID, name: 42 } } },
      <ProjectOverview projectId={ID} />,
    );
    expect(
      await screen.findByText(
        "The server sent an answer this page does not understand.",
        {},
        { timeout: 5000 },
      ),
    ).toBeInTheDocument();
  });
});
