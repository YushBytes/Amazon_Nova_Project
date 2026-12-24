import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, renderApp } from "@/test-utils/app";
import { RecoverForm, SignInForm, SignUpForm } from "./auth-forms";

const router = { replace: vi.fn(), push: vi.fn() };
let search = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => search,
  usePathname: () => "/sign-in",
}));

const ANONYMOUS = { "GET /auth/session": { status: 401, body: { code: "not_authenticated" } } };
const PASSWORD = "a long and memorable passphrase";

beforeEach(() => {
  router.replace.mockReset();
  search = new URLSearchParams();
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("SignInForm", () => {
  it("checks the fields before sending anything", async () => {
    const api = fakeApi(ANONYMOUS);
    renderApp(<SignInForm />);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your email address.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveFocus();
    expect(api.calls.filter((c) => c.method === "POST")).toEqual([]);
  });

  it("signs in and goes to a safe destination only", async () => {
    search = new URLSearchParams({ next: "//evil.example/x" });
    const api = fakeApi({ ...ANONYMOUS, "POST /auth/login": { status: 200, body: SESSION } });
    renderApp(<SignInForm />);
    await userEvent.type(screen.getByLabelText("Email"), " ada@example.com ");
    await userEvent.type(screen.getByLabelText("Password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/dashboard"));
    const login = api.calls.find((c) => c.path === "/auth/login")!;
    expect(login.body).toEqual({ login: "ada@example.com", password: PASSWORD });
  });

  it("returns to the page that asked for sign-in", async () => {
    search = new URLSearchParams({ next: "/projects?view=archived", reason: "expired" });
    fakeApi({ ...ANONYMOUS, "POST /auth/login": { status: 200, body: SESSION } });
    renderApp(<SignInForm />);
    expect(screen.getByText(/Your session ended/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/projects?view=archived"));
  });

  it("says wrong credentials plainly and keeps the person on the form", async () => {
    fakeApi({
      ...ANONYMOUS,
      "POST /auth/login": { status: 401, body: { detail: "x", code: "invalid_credentials" } },
    });
    renderApp(<SignInForm />);
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong password!!");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(
      await screen.findByText("That email and password do not match an account."),
    ).toBeInTheDocument();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("shows the server's throttle message", async () => {
    fakeApi({
      ...ANONYMOUS,
      "POST /auth/login": {
        status: 429,
        body: { detail: "Too many attempts for this account.", code: "too_many_attempts" },
      },
    });
    renderApp(<SignInForm />);
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Too many attempts for this account.")).toBeInTheDocument();
  });

  it("sends a signed-in visitor straight on", async () => {
    search = new URLSearchParams({ next: "/projects" });
    fakeApi({ "GET /auth/session": { status: 200, body: SESSION } });
    renderApp(<SignInForm />);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/projects"));
  });

  it("allows only one submission at a time", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    const logins: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: URL | string) => {
        if (String(input).endsWith("/auth/login")) {
          logins.push("login");
          await gate;
          return new Response(JSON.stringify(SESSION), { status: 200 });
        }
        return new Response(JSON.stringify({ code: "not_authenticated" }), { status: 401 });
      }),
    );
    renderApp(<SignInForm />);
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    const pending = await screen.findByRole("button", { name: "Signing in…" });
    expect(pending).toBeDisabled();
    await userEvent.click(pending);
    release();
    await waitFor(() => expect(router.replace).toHaveBeenCalled());
    expect(logins).toHaveLength(1);
  });
});

describe("SignUpForm", () => {
  it("validates every field with the server's rules", async () => {
    const api = fakeApi(ANONYMOUS);
    renderApp(<SignUpForm />);
    await userEvent.type(screen.getByLabelText("Email"), "not-an-email");
    await userEvent.type(screen.getByLabelText("Password"), "short");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Enter the name to show in NovaFlow.")).toBeInTheDocument();
    expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Use at least 12 characters.")).toBeInTheDocument();
    expect(api.calls.filter((c) => c.method === "POST")).toEqual([]);
  });

  it("explains a duplicate email on the email field", async () => {
    fakeApi({
      ...ANONYMOUS,
      "POST /auth/signup": { status: 409, body: { detail: "x", code: "email_taken" } },
    });
    renderApp(<SignUpForm />);
    await userEvent.type(screen.getByLabelText("Name"), "Ada");
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    const email = screen.getByLabelText("Email");
    await waitFor(() => expect(email).toHaveAttribute("aria-invalid", "true"));
    expect(email).toHaveAccessibleDescription(/already exists/);
  });

  it("creates the account, starts the session and leaves the form", async () => {
    const api = fakeApi({ ...ANONYMOUS, "POST /auth/signup": { status: 201, body: SESSION } });
    renderApp(<SignUpForm />);
    await userEvent.type(screen.getByLabelText("Name"), "  Ada  ");
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/dashboard"));
    expect(api.calls.find((c) => c.path === "/auth/signup")!.body).toEqual({
      display_name: "Ada",
      email: "ada@example.com",
      password: PASSWORD,
    });
  });
});

describe("links from the operator", () => {
  it("sends the invitation in the link with the sign-up", async () => {
    window.location.hash = "#invite=abc-123";
    const api = fakeApi({
      ...ANONYMOUS,
      "POST /auth/signup": {
        status: 403,
        body: { code: "invite_required", detail: "Accounts here are by invitation." },
      },
    });
    renderApp(<SignUpForm />);
    await userEvent.type(screen.getByLabelText("Name"), "Ada");
    await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Accounts here are by invitation.")).toBeInTheDocument();
    const sent = api.calls.find((c) => c.path === "/auth/signup")!.body;
    expect(sent).toMatchObject({ invite: "abc-123" });
  });

  it("sets a new password with a recovery link and opens the workspace", async () => {
    window.location.hash = "#token=one-time";
    const api = fakeApi({ ...ANONYMOUS, "POST /auth/recover": { status: 200, body: SESSION } });
    renderApp(<RecoverForm />);
    await userEvent.type(screen.getByLabelText("New password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Save and sign in" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/dashboard"));
    expect(api.calls.find((c) => c.path === "/auth/recover")!.body).toEqual({
      token: "one-time",
      new_password: PASSWORD,
    });
  });

  it("asks for the complete link instead of sending a request without one", async () => {
    const api = fakeApi(ANONYMOUS);
    renderApp(<RecoverForm />);
    await userEvent.type(screen.getByLabelText("New password"), PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Save and sign in" }));
    expect(await screen.findByText(/needs a recovery link/)).toBeInTheDocument();
    expect(api.calls.some((c) => c.path === "/auth/recover")).toBe(false);
  });
});
