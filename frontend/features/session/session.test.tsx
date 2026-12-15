import { act, screen, waitFor } from "@testing-library/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getCsrfToken, setCsrfToken } from "@/lib/api/csrf";
import { ACCOUNT, SESSION, fakeApi, renderApp } from "@/test-utils/app";
import { useSession, useSignOut, useStartSession, userKey } from "./session";

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function Probe() {
  const state = useSession();
  return (
    <p data-testid="state">
      {state.status}
      {state.status === "signed-in" ? `:${state.session.user.display_name}` : ""}
      {state.status === "signed-out" && state.reason ? `:${state.reason}` : ""}
    </p>
  );
}

const state = () => screen.getByTestId("state").textContent;

describe("useSession", () => {
  it("restores a session and keeps its CSRF token in memory", async () => {
    fakeApi({ "GET /auth/session": { status: 200, body: SESSION } });
    renderApp(<Probe />);
    await waitFor(() => expect(state()).toBe("signed-in:Ada"));
    expect(getCsrfToken()).toBe(SESSION.csrf_token);
    expect(Object.keys(localStorage)).toEqual([]);
    expect(Object.keys(sessionStorage)).toEqual([]);
  });

  it("treats 401 as signed out, not as an error", async () => {
    fakeApi({ "GET /auth/session": { status: 401, body: { code: "not_authenticated" } } });
    renderApp(<Probe />);
    await waitFor(() => expect(state()).toBe("signed-out"));
    expect(getCsrfToken()).toBeNull();
  });

  it("treats an outage as unavailable, never as signed out", async () => {
    fakeApi({ "GET /auth/session": { status: 503, body: { code: "auth_unavailable" } } });
    renderApp(<Probe />);
    await waitFor(() => expect(state()).toBe("unavailable"), { timeout: 5000 });
  });
});

/** An account query whose answer the test controls. */
function AccountData({ onClient }: { onClient: (c: ReturnType<typeof useQueryClient>) => void }) {
  const client = useQueryClient();
  onClient(client);
  const state = useSession();
  const id = state.status === "signed-in" ? state.session.user.id : "none";
  const query = useQuery({
    queryKey: userKey(id, "secret"),
    queryFn: async () => {
      const response = await fetch("http://api.test/secret", { credentials: "include" });
      if (response.status === 401) {
        const { ApiError } = await import("@/lib/api/client");
        throw new ApiError("http", "401", 401, { code: "not_authenticated" });
      }
      return (await response.json()) as { value: string };
    },
    enabled: state.status === "signed-in",
    retry: false,
  });
  return (
    <>
      <Probe />
      <p data-testid="data">{query.data?.value ?? "none"}</p>
    </>
  );
}

describe("cache isolation", () => {
  it("a 401 on account data ends the session and drops that account's cache", async () => {
    let secretStatus = 200;
    fakeApi({
      "GET /auth/session": { status: 200, body: SESSION },
      "GET /secret": () =>
        secretStatus === 200 ? { status: 200, body: { value: "ada's data" } } : { status: 401 },
    });
    let client!: ReturnType<typeof useQueryClient>;
    renderApp(<AccountData onClient={(c) => (client = c)} />);
    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("ada's data"));

    secretStatus = 401;
    await act(() => client.invalidateQueries({ queryKey: ["user"] }));
    await waitFor(() => expect(state()).toBe("signed-out:expired"));
    expect(client.getQueryData(userKey(ACCOUNT.id, "secret"))).toBeUndefined();
    expect(getCsrfToken()).toBeNull();
  });

  it("starting another account's session clears everything of the previous one", async () => {
    fakeApi({
      "GET /auth/session": { status: 200, body: SESSION },
      "GET /secret": { status: 200, body: { value: "ada's data" } },
    });
    let client!: ReturnType<typeof useQueryClient>;
    const other = {
      ...SESSION,
      csrf_token: "bob-token",
      user: { ...ACCOUNT, id: "usr_bob", display_name: "Bob" },
    };
    function Starter() {
      const start = useStartSession();
      return <button onClick={() => start(other)}>switch account</button>;
    }
    renderApp(
      <>
        <AccountData onClient={(c) => (client = c)} />
        <Starter />
      </>,
    );
    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("ada's data"));
    act(() => screen.getByText("switch account").click());
    await waitFor(() => expect(state()).toBe("signed-in:Bob"));
    expect(client.getQueryData(userKey(ACCOUNT.id, "secret"))).toBeUndefined();
    expect(getCsrfToken()).toBe("bob-token");
  });
});

describe("useSignOut", () => {
  function SignOutButton() {
    const signOut = useSignOut();
    return (
      <>
        <Probe />
        <button onClick={() => signOut.mutate()}>out</button>
        <p data-testid="err">{signOut.isError ? "failed" : ""}</p>
      </>
    );
  }

  it("ends the session only after the server confirms", async () => {
    const api = fakeApi({
      "GET /auth/session": { status: 200, body: SESSION },
      "POST /auth/logout": { status: 204 },
    });
    renderApp(<SignOutButton />);
    await waitFor(() => expect(state()).toBe("signed-in:Ada"));
    screen.getByText("out").click();
    await waitFor(() => expect(state()).toBe("signed-out:signed-out"));
    const logout = api.calls.find((c) => c.path === "/auth/logout")!;
    expect((logout.init.headers as Record<string, string>)["X-CSRF-Token"]).toBe(
      SESSION.csrf_token,
    );
  });

  it("stays signed in when the server could not be told", async () => {
    fakeApi({
      "GET /auth/session": { status: 200, body: SESSION },
      "POST /auth/logout": "offline",
    });
    renderApp(<SignOutButton />);
    await waitFor(() => expect(state()).toBe("signed-in:Ada"));
    screen.getByText("out").click();
    await waitFor(() => expect(screen.getByTestId("err").textContent).toBe("failed"));
    expect(state()).toBe("signed-in:Ada");
  });
});

describe("unexpected answers", () => {
  it("a malformed session body is an outage, not a sign-in and not a sign-out", async () => {
    fakeApi({ "GET /auth/session": { status: 200, body: { user: { id: 1 } } } });
    renderApp(<Probe />);
    await waitFor(() => expect(state()).toBe("unavailable"), { timeout: 5000 });
    expect(getCsrfToken()).toBeNull();
  });

  it("a wrong-password 401 is not mistaken for an ended session", async () => {
    const { isUnauthorized } = await import("./session");
    const { ApiError } = await import("@/lib/api/client");
    expect(isUnauthorized(new ApiError("http", "x", 401, { code: "invalid_credentials" }))).toBe(
      false,
    );
    expect(isUnauthorized(new ApiError("http", "x", 401, { code: "not_authenticated" }))).toBe(
      true,
    );
    expect(isUnauthorized(new ApiError("http", "x", 403, { code: "csrf_failed" }))).toBe(false);
  });
});

describe("a session that ends while the page is open", () => {
  it("is reported as expired and drops that account's cached data", async () => {
    let sessionStatus = 200;
    fakeApi({
      "GET /auth/session": () =>
        sessionStatus === 200
          ? { status: 200, body: SESSION }
          : { status: 401, body: { code: "not_authenticated" } },
      "GET /secret": { status: 200, body: { value: "ada's data" } },
    });
    let client!: ReturnType<typeof useQueryClient>;
    renderApp(<AccountData onClient={(c) => (client = c)} />);
    await waitFor(() => expect(screen.getByTestId("data").textContent).toBe("ada's data"));
    sessionStatus = 401;
    await act(() => client.refetchQueries({ queryKey: ["session"] }));
    await waitFor(() => expect(state()).toBe("signed-out:expired"));
    expect(client.getQueryData(userKey(ACCOUNT.id, "secret"))).toBeUndefined();
  });

  it("a first visit with no session is simply signed out, not 'expired'", async () => {
    fakeApi({ "GET /auth/session": { status: 401, body: { code: "not_authenticated" } } });
    renderApp(<Probe />);
    await waitFor(() => expect(state()).toBe("signed-out"));
  });
});
