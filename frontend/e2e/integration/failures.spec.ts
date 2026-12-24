import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import {
  API_URL,
  BROKEN_API_URL,
  apiFromPage,
  createProject,
  signUp,
  uniqueEmail,
  uniqueName,
} from "./helpers";

// Journey 6 - failure recovery, against the real stack. Failures are injected
// locally and visibly: a refused connection (the backend is down) or a REAL
// second backend whose MongoDB is unreachable. Nothing fakes a response body.

test("backend unavailable: an error with a retry, then recovery", async ({ page }) => {
  await signUp(page, uniqueEmail("down"));
  await page.route(`${API_URL}/**`, (route) => route.abort("connectionrefused"));
  await page.goto("/projects");
  const alert = page.getByRole("alert").filter({ hasText: "could not be checked" });
  await expect(alert).toBeVisible({ timeout: 15_000 });
  await expect(alert).toContainText("could not be reached");
  await page.unroute(`${API_URL}/**`);
  await alert.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Projects" })).toBeVisible();
});

test("MongoDB unavailable: a real 503 is shown as an outage, never as a sign-out", async ({
  page,
}) => {
  await signUp(page, uniqueEmail("mongo"));
  // Same requests, answered by a real API instance whose database is down.
  await page.route(`${API_URL}/**`, async (route) => {
    const url = route.request().url().replace(API_URL, BROKEN_API_URL);
    await route.fulfill({ response: await route.fetch({ url, timeout: 20_000 }) });
  });
  await page.goto("/dashboard");
  const alert = page.getByRole("alert").filter({ hasText: "could not be checked" });
  await expect(alert).toBeVisible({ timeout: 30_000 });
  await expect(alert).toContainText("temporarily unavailable");
  await expect(page).toHaveURL(/\/dashboard$/); // not sent to sign-in

  await page.unroute(`${API_URL}/**`);
  await alert.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /Test Person/ })).toBeVisible();
});

test("a session revoked elsewhere ends here with an explanation", async ({ page, context }) => {
  await signUp(page, uniqueEmail("expire"));
  await page.goto("/dashboard");
  const elsewhere = await context.newPage();
  await elsewhere.goto("/dashboard");
  // Sign out from the other tab: the server revokes the shared session.
  expect((await apiFromPage(elsewhere, "POST", "/auth/logout")).status).toBe(204);

  await page.getByRole("link", { name: "Projects", exact: true }).first().click();
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fprojects&reason=expired/);
  await expect(page.getByRole("status").filter({ hasText: "Your session ended" })).toBeVisible();
});

test("a failed create is reported and creates nothing", async ({ page }) => {
  await signUp(page, uniqueEmail("create-fail"));
  await page.goto("/projects");
  await page.route(`${API_URL}/projects`, (route) =>
    route.request().method() === "POST" ? route.abort("connectionrefused") : route.continue(),
  );
  await page.getByRole("button", { name: "New project" }).click();
  const dialog = page.getByRole("dialog", { name: "New project" });
  await dialog.getByLabel("Name", { exact: true }).fill("Never saved");
  await dialog.getByRole("button", { name: "Create project" }).click();
  await expect(dialog.getByRole("alert").filter({ hasText: "could not be reached" })).toBeVisible();
  await expect(dialog).toBeVisible(); // the typed name is not lost
  await page.unroute(`${API_URL}/projects`);
  const summary = await apiFromPage(page, "GET", "/projects/summary");
  expect(summary.body.active).toBe(0);
});

test("a concurrent edit is a conflict the person can resolve", async ({ page, context }) => {
  await signUp(page, uniqueEmail("conflict"));
  const id = await createProject(page, uniqueName("Shared draft"));
  const other = await context.newPage();
  await page.goto(`/projects/${id}/settings`);
  await other.goto(`/projects/${id}/settings`);

  await other.getByLabel("Name", { exact: true }).fill("Saved first");
  await other.getByRole("button", { name: "Save changes" }).click();
  await expect(other.getByText("Changes saved").first()).toBeVisible();

  await page.getByLabel("Name", { exact: true }).fill("Saved second");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "changed somewhere else" })).toBeVisible();
  await page.getByRole("button", { name: "Load the latest version" }).click();
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Saved first");
  const stored = await apiFromPage(page, "GET", `/projects/${id}`);
  expect(stored.body).toMatchObject({ name: "Saved first", revision: 2 });
});

test("a project that does not exist", async ({ page }) => {
  await signUp(page, uniqueEmail("missing"));
  await page.goto(`/projects/${randomUUID()}`);
  await expect(page.getByRole("heading", { level: 1, name: "Project not found" })).toBeVisible();
  await page.getByRole("link", { name: "Back to projects" }).click();
  await expect(page).toHaveURL(/\/projects$/);
});

test("wrong credentials are refused in plain words", async ({ page }) => {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(uniqueEmail("nobody"));
  await page.getByLabel("Password", { exact: true }).fill("not the right passphrase");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "do not match an account" }),
  ).toBeVisible();
});

test("returning to the tab notices a session revoked elsewhere", async ({ page, context }) => {
  await signUp(page, uniqueEmail("focus"));
  await page.goto("/projects");
  await expect(page.getByRole("heading", { level: 1, name: "Projects" })).toBeVisible();
  const elsewhere = await context.newPage();
  await elsewhere.goto("/dashboard");
  expect((await apiFromPage(elsewhere, "POST", "/auth/logout")).status).toBe(204);
  await elsewhere.close();

  // No click, no navigation: only the tab regaining focus.
  await page.bringToFront();
  await page.evaluate(() => {
    document.dispatchEvent(new Event("visibilitychange", { bubbles: true }));
    window.dispatchEvent(new Event("focus"));
  });
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fprojects&reason=expired/);
});
