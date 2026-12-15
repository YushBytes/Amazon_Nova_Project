import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { getCsrfToken, setCsrfToken } from "@/lib/api/csrf";
import { ACCOUNT, SESSION, fakeApi, renderApp } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { AccountSettings } from "./account-settings";

const router = { replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/account",
}));

const ROUTES = {
  "GET /auth/session": { status: 200, body: SESSION },
  "GET /auth/me": { status: 200, body: { ...ACCOUNT, active_sessions: 3 } },
};
const NEW = "a brand new long passphrase";

function renderPage() {
  renderApp(
    <RequireSession>
      <AccountSettings />
    </RequireSession>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
  router.replace.mockReset();
});

it("shows the stored account and says why email cannot change", async () => {
  fakeApi(ROUTES);
  renderPage();
  expect(await screen.findByText("ada@example.com")).toBeInTheDocument();
  expect(screen.getByText(/needs? an email service/)).toBeInTheDocument();
  expect(screen.getByText(/this browser and 2 other sessions/)).toBeInTheDocument();
  expect(screen.queryByRole("textbox", { name: "Email" })).not.toBeInTheDocument();
});

it("a wrong current password is reported on that field", async () => {
  fakeApi({
    ...ROUTES,
    "POST /auth/password": { status: 400, body: { detail: "x", code: "invalid_current_password" } },
  });
  renderPage();
  await userEvent.type(await screen.findByLabelText("Current password"), "not it at all");
  await userEvent.type(screen.getByLabelText("New password"), NEW);
  await userEvent.type(screen.getByLabelText("Repeat new password"), NEW);
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  const current = screen.getByLabelText("Current password");
  await waitFor(() => expect(current).toHaveAttribute("aria-invalid", "true"));
  expect(current).toHaveAccessibleDescription("This is not your current password.");
});

it("mismatched new passwords never reach the server", async () => {
  const api = fakeApi(ROUTES);
  renderPage();
  await userEvent.type(await screen.findByLabelText("Current password"), "current pass phrase");
  await userEvent.type(screen.getByLabelText("New password"), NEW);
  await userEvent.type(screen.getByLabelText("Repeat new password"), `${NEW}x`);
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  expect(await screen.findByText("The two new passwords do not match.")).toBeInTheDocument();
  expect(api.calls.filter((c) => c.method === "POST")).toEqual([]);
});

it("a successful change installs the fresh session and its new CSRF token", async () => {
  fakeApi({
    ...ROUTES,
    "POST /auth/password": { status: 200, body: { ...SESSION, csrf_token: "fresh-token" } },
  });
  renderPage();
  await userEvent.type(await screen.findByLabelText("Current password"), "current pass phrase");
  await userEvent.type(screen.getByLabelText("New password"), NEW);
  await userEvent.type(screen.getByLabelText("Repeat new password"), NEW);
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  expect((await screen.findAllByText("Password changed")).length).toBeGreaterThan(0);
  expect(getCsrfToken()).toBe("fresh-token");
});

it("signing out other sessions installs the reissued session", async () => {
  const api = fakeApi({
    ...ROUTES,
    "POST /auth/sessions/revoke-others": {
      status: 200,
      body: { ...SESSION, csrf_token: "reissued" },
    },
  });
  renderPage();
  await userEvent.click(await screen.findByRole("button", { name: "Sign out other sessions" }));
  await waitFor(() => expect(getCsrfToken()).toBe("reissued"));
  expect(api.calls.some((c) => c.path === "/auth/sessions/revoke-others")).toBe(true);
});

it("updates the display name everywhere it is shown", async () => {
  const api = fakeApi({
    ...ROUTES,
    "PATCH /auth/me": { status: 200, body: { ...ACCOUNT, display_name: "Countess" } },
  });
  renderPage();
  const name = await screen.findByLabelText("Name");
  await userEvent.clear(name);
  await userEvent.type(name, "Countess");
  await userEvent.click(screen.getByRole("button", { name: "Save name" }));
  expect((await screen.findAllByText("Name updated")).length).toBeGreaterThan(0);
  expect(api.calls.find((c) => c.method === "PATCH")!.body).toEqual({ display_name: "Countess" });
});

it("reusing the current password is refused on the new-password field", async () => {
  fakeApi({
    ...ROUTES,
    "POST /auth/password": { status: 400, body: { detail: "x", code: "password_unchanged" } },
  });
  renderPage();
  await userEvent.type(await screen.findByLabelText("Current password"), NEW);
  await userEvent.type(screen.getByLabelText("New password"), NEW);
  await userEvent.type(screen.getByLabelText("Repeat new password"), NEW);
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  await waitFor(() =>
    expect(screen.getByLabelText("New password")).toHaveAccessibleDescription(
      /different from your current one/,
    ),
  );
});

it("an empty name is refused before anything is sent", async () => {
  const api = fakeApi(ROUTES);
  renderPage();
  await userEvent.clear(await screen.findByLabelText("Name"));
  await userEvent.click(screen.getByRole("button", { name: "Save name" }));
  expect(await screen.findByText("Enter a name.")).toBeInTheDocument();
  expect(api.calls.filter((c) => c.method === "PATCH")).toEqual([]);
});

it("an outage while changing the password is reported without leaving the page", async () => {
  fakeApi({ ...ROUTES, "POST /auth/password": "offline" });
  renderPage();
  await userEvent.type(await screen.findByLabelText("Current password"), "current pass phrase");
  await userEvent.type(screen.getByLabelText("New password"), NEW);
  await userEvent.type(screen.getByLabelText("Repeat new password"), NEW);
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  expect(await screen.findByText(/could not be reached/)).toBeInTheDocument();
});
