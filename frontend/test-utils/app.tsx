import { render } from "@testing-library/react";
import { ToastProvider } from "@/components/ui/toast";
import { AppProviders } from "@/features/session/session";

/**
 * Unit-test harness: the real providers (TanStack Query, session, toasts) and
 * a fake API answering by "METHOD /path". Every request is recorded so tests
 * can assert what was - and was not - sent.
 */
export type Answer =
  { status: number; body?: unknown; headers?: Record<string, string> } | "offline";
export type Routes = Record<string, Answer | ((init: RequestInit) => Answer)>;

export interface Call {
  method: string;
  path: string;
  url: URL;
  init: RequestInit;
  body: unknown;
}

export function fakeApi(routes: Routes) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: URL | string, init: RequestInit = {}) => {
    const url = new URL(String(input));
    const method = init.method ?? "GET";
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method, path: url.pathname, url, init, body });
    const key = `${method} ${url.pathname}`;
    const route = routes[key] ?? routes[`${method} ${url.pathname}${url.search}`];
    const answer = typeof route === "function" ? route(init) : route;
    if (!answer || answer === "offline") throw new TypeError("Failed to fetch");
    return new Response(answer.body === undefined ? null : JSON.stringify(answer.body), {
      status: answer.status,
      headers: { "Content-Type": "application/json", ...answer.headers },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock, routes };
}

export function renderApp(ui: React.ReactNode) {
  return render(
    <AppProviders>
      <ToastProvider>{ui}</ToastProvider>
    </AppProviders>,
  );
}

export const ACCOUNT = {
  id: "usr_0123456789abcdef0123456789abcdef",
  email: "ada@example.com",
  display_name: "Ada",
  role: "client",
  created_at: "2026-12-14T09:00:00Z",
};

export const SESSION = {
  user: ACCOUNT,
  csrf_token: "csrf-token-for-tests",
  expires_at: "2026-12-21T09:00:00Z",
};

export function project(overrides: Record<string, unknown> = {}) {
  return {
    project_id: "7c2b3c3e-0000-4000-8000-000000000001",
    name: "Spring launch",
    description: "30s vertical cut",
    lifecycle: "active",
    created_at: "2026-12-14T09:00:00Z",
    updated_at: "2026-12-14T10:00:00Z",
    archived_at: null,
    revision: 1,
    access: "owner",
    migrated: false,
    ...overrides,
  };
}
