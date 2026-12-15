import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";

export const API_URL = process.env.E2E_API_URL ?? "http://localhost:8000";

type Scenario = "healthy" | "offline" | "degraded";

const BODIES: Record<
  Exclude<Scenario, "offline">,
  Record<string, { status: number; body: unknown }>
> = {
  healthy: {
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
        counts: { queued: 2, completed: 7 },
        active: 1,
        abandoned: 0,
        note: "Inferred from the job queue; the worker process is not contacted.",
      },
    },
  },
  degraded: {
    "/health/live": { status: 200, body: { status: "alive", mode: "worker" } },
    "/health/ready": {
      status: 503,
      body: { status: "not_ready", checks: [{ name: "mongodb", ok: false, detail: "timed out" }] },
    },
    "/health/worker": { status: 503, body: { status: "unknown", detail: "job store unreachable" } },
  },
};

/** Replace the backend with a fixed scenario. Mocked projects only. */
export async function mockBackend(page: Page, scenario: Scenario) {
  await page.unroute(`${API_URL}/**`);
  await page.route(`${API_URL}/**`, async (route) => {
    if (scenario === "offline") return route.abort("connectionrefused");
    const path = new URL(route.request().url()).pathname;
    const answer = BODIES[scenario][path];
    if (!answer) return route.abort("failed");
    return route.fulfill({
      status: answer.status,
      contentType: "application/json",
      // As the real backend answers this origin (CORS_ALLOWED_ORIGINS):
      // requests carry the session cookie, so credentials must be allowed.
      headers: {
        "Access-Control-Allow-Origin": "http://localhost:3000",
        "Access-Control-Allow-Credentials": "true",
      },
      body: JSON.stringify(answer.body),
    });
  });
}

export async function expectNoAxeViolations(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.length})`)).toEqual([]);
}

export const test = base.extend<{ consoleErrors: string[]; allowNotFoundPage: boolean }>({
  /** Set in the one test that deliberately loads a 404 page. */
  allowNotFoundPage: [false, { option: true }],
  consoleErrors: [
    async ({ page, allowNotFoundPage }, use) => {
      const errors: string[] = [];
      page.on("console", (message) => {
        if (message.type() !== "error") return;
        const text = message.text();
        const source = message.location().url;
        // The browser logs every non-2xx or refused load itself. For the mocked
        // backend those responses ARE the scenario under test (503 bodies,
        // refused connections), so only they are exempt - never app errors.
        if (text.startsWith("Failed to load resource") && source.startsWith(API_URL)) return;
        if (allowNotFoundPage && text.includes("status of 404")) return;
        errors.push(text);
      });
      page.on("pageerror", (error) => errors.push(error.message));
      // Chrome does not report CSP violations as console errors; record them.
      await page.addInitScript(() => {
        const store: string[] = [];
        (window as unknown as { __cspViolations: string[] }).__cspViolations = store;
        document.addEventListener("securitypolicyviolation", (event) =>
          store.push(`${event.violatedDirective} blocked ${event.blockedURI}`),
        );
      });
      // Default for mocked tests: the backend is unreachable unless a test says otherwise.
      await page.route(`${API_URL}/**`, (route) => route.abort("connectionrefused"));
      await use(errors);
      expect(errors, "browser console errors").toEqual([]);
      if (page.url().startsWith("http")) {
        const csp = await page.evaluate(
          () => (window as unknown as { __cspViolations?: string[] }).__cspViolations ?? [],
        );
        expect(csp, "Content-Security-Policy violations").toEqual([]);
      }
    },
    { auto: true },
  ],
});

export { expect };
