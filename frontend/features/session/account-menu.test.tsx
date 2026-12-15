import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, renderApp } from "@/test-utils/app";
import { AccountMenu } from "./account-menu";

const router = { replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/projects",
}));

afterEach(() => {
  vi.unstubAllGlobals();
  router.replace.mockReset();
});

it("offers sign-in to an anonymous visitor", async () => {
  fakeApi({ "GET /auth/session": { status: 401, body: { code: "not_authenticated" } } });
  renderApp(<AccountMenu />);
  expect(await screen.findByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/sign-in");
});

it("signs out and returns to sign-in, remembering the page", async () => {
  fakeApi({
    "GET /auth/session": { status: 200, body: SESSION },
    "POST /auth/logout": { status: 204 },
  });
  renderApp(<AccountMenu />);
  await userEvent.click(await screen.findByRole("button", { name: "Account: Ada" }));
  expect(screen.getByText("ada@example.com")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
  await waitFor(() =>
    expect(router.replace).toHaveBeenCalledWith("/sign-in?next=%2Fprojects&reason=signed-out"),
  );
});

it("says plainly that a failed sign-out left the person signed in", async () => {
  fakeApi({ "GET /auth/session": { status: 200, body: SESSION }, "POST /auth/logout": "offline" });
  renderApp(<AccountMenu />);
  await userEvent.click(await screen.findByRole("button", { name: "Account: Ada" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
  expect((await screen.findAllByText("You are still signed in")).length).toBeGreaterThan(0);
  expect(router.replace).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Account: Ada" })).toBeInTheDocument();
});

it("treats a logout the server already considers signed out as done", async () => {
  fakeApi({
    "GET /auth/session": { status: 200, body: SESSION },
    "POST /auth/logout": { status: 401, body: { code: "not_authenticated" } },
  });
  renderApp(<AccountMenu />);
  await userEvent.click(await screen.findByRole("button", { name: "Account: Ada" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
  await waitFor(() => expect(router.replace).toHaveBeenCalled());
});
