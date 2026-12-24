import { expect, type Browser, type BrowserContext, type Page } from "@playwright/test";

// REAL INTEGRATION helpers: nothing here intercepts a request. The backend at
// E2E_API_URL and its disposable MongoDB are real; every account and project
// is unique to the test that creates it.

export const API_URL = process.env.E2E_API_URL ?? "http://localhost:8000";
/** A second backend whose MongoDB is unreachable (journey 6). */
export const BROKEN_API_URL = process.env.E2E_BROKEN_API_URL ?? "http://localhost:8001";
export const PASSWORD = "a long and memorable passphrase";

export function uniqueEmail(label: string): string {
  return `${label}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
}

export function uniqueName(label: string): string {
  return `${label} ${Math.random().toString(36).slice(2, 7)}`;
}

export async function signUp(page: Page, email: string, name = "Test Person") {
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

export async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/sign-in/);
}

export async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in\?.*reason=signed-out/);
}

/** Create a project through the UI; returns its id from the URL. */
export async function createProject(page: Page, name: string, description = "") {
  await page.goto("/projects");
  await page.getByRole("button", { name: "New project" }).click();
  const dialog = page.getByRole("dialog", { name: "New project" });
  await dialog.getByLabel("Name", { exact: true }).fill(name);
  if (description) await dialog.getByLabel("Description").fill(description);
  await dialog.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  return new URL(page.url()).pathname.split("/").pop()!;
}

/**
 * Call the real API from inside the page, as the app itself does: with the
 * session cookie (credentials: include) and, for mutations, the CSRF token
 * read from GET /auth/session. Returns status and parsed body.
 */
export async function apiFromPage(
  page: Page,
  method: string,
  path: string,
  body?: unknown,
  { csrf = true }: { csrf?: boolean } = {},
) {
  return page.evaluate(
    async ({ api, method, path, body, csrf }) => {
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (csrf && method !== "GET") {
        const session = await fetch(`${api}/auth/session`, { credentials: "include" });
        if (session.ok) headers["X-CSRF-Token"] = (await session.json()).csrf_token;
      }
      const response = await fetch(`${api}${path}`, {
        method,
        credentials: "include",
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const text = await response.text();
      return { status: response.status, body: text ? JSON.parse(text) : null };
    },
    { api: API_URL, method, path, body, csrf },
  );
}

export async function newSignedInContext(browser: Browser, label: string) {
  const context: BrowserContext = await browser.newContext();
  const page = await context.newPage();
  const email = uniqueEmail(label);
  await signUp(page, email, label);
  return { context, page, email };
}
