import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import {
  API_URL,
  PASSWORD,
  apiFromPage,
  createProject,
  newSignedInContext,
  signIn,
  signOut,
  signUp,
  uniqueEmail,
  uniqueName,
} from "./helpers";

// REAL INTEGRATION (Phase 2 §28): the production Next.js build, the real
// FastAPI backend and a disposable MongoDB. No request is intercepted or
// mocked. If the backend is not running these tests FAIL; they never skip.

async function expectNoAxeViolations(page: import("@playwright/test").Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
}

test("journey 1: a new user registers, creates a project and it survives a reload", async ({
  page,
}) => {
  const email = uniqueEmail("j1");
  await page.goto("/");
  await page.getByRole("link", { name: "Get started" }).first().click();
  await signUp(page, email, "Ada Journey");
  await expect(page.getByRole("heading", { level: 1, name: /Ada Journey/ })).toBeVisible();
  await expect(page.getByText("No projects yet")).toBeVisible();

  const name = uniqueName("Spring launch");
  const id = await createProject(page, name, "30 second vertical cut");
  await expect(page).toHaveURL(new RegExp(`/projects/${id}$`));
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  await expect(page.getByText("30 second vertical cut")).toBeVisible();
  await expect(page).toHaveTitle(`${name} · NovaFlow`);
});

test("journey 2: an existing user signs back in, edits, and the edit persists", async ({
  page,
}) => {
  const email = uniqueEmail("j2");
  await signUp(page, email);
  const name = uniqueName("Brand refresh");
  const id = await createProject(page, name);
  await signOut(page);

  await signIn(page, email.toUpperCase()); // email sign-in is case-insensitive
  await page.goto("/projects");
  await expect(page.getByRole("link", { name })).toBeVisible();
  await page.goto(`/projects/${id}/settings`);
  await page.getByLabel("Name", { exact: true }).fill(`${name} v2`);
  await page.getByLabel("Description").fill("Updated brief");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Changes saved").first()).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue(`${name} v2`);
  await expect(page.getByLabel("Description")).toHaveValue("Updated brief");
});

test("journey 3: archive and restore, with filtering, persisted", async ({ page }) => {
  await signUp(page, uniqueEmail("j3"));
  const name = uniqueName("Seasonal");
  const id = await createProject(page, name);
  await page.getByRole("button", { name: "Archive" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText(`Archive “${name}”?`);
  await dialog.getByRole("button", { name: "Archive project" }).click();
  await expect(page.getByText(/^Archived /)).toBeVisible();

  await page.goto("/projects");
  await expect(page.getByRole("link", { name })).toHaveCount(0);
  await page.getByRole("tab", { name: /Archived/ }).click();
  await expect(page).toHaveURL(/view=archived/);
  await expect(page.getByRole("link", { name })).toBeVisible();

  await page.goto(`/projects/${id}`);
  await page.getByRole("button", { name: "Restore" }).click();
  await expect(page.getByRole("button", { name: "Archive" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Active").first()).toBeVisible();
  await page.goto("/projects");
  await expect(page.getByRole("link", { name })).toBeVisible();
});

test("journey 4: another user can neither see nor change a private project", async ({
  browser,
}) => {
  const a = await newSignedInContext(browser, "owner-a");
  const name = uniqueName("Private brief");
  const id = await createProject(a.page, name, "Confidential");

  const b = await newSignedInContext(browser, "intruder-b");
  await b.page.goto(`/projects/${id}`);
  await expect(b.page.getByRole("heading", { level: 1, name: "Project not found" })).toBeVisible();
  await expect(b.page.getByText(name)).toHaveCount(0);
  await expect(b.page.getByText("Confidential")).toHaveCount(0);
  await expect(b.page).toHaveTitle("Project · NovaFlow");

  // Through the real API, with B's real session and CSRF token.
  const read = await apiFromPage(b.page, "GET", `/projects/${id}`);
  const write = await apiFromPage(b.page, "PATCH", `/projects/${id}`, {
    revision: 1,
    name: "pwned",
  });
  const archive = await apiFromPage(b.page, "POST", `/projects/${id}/archive`, { revision: 1 });
  expect([read.status, write.status, archive.status]).toEqual([404, 404, 404]);
  expect(JSON.stringify([read.body, write.body])).not.toContain(name);
  const search = await apiFromPage(b.page, "GET", `/projects?q=${encodeURIComponent("Private")}`);
  expect(search.body.items).toEqual([]);

  // A's record is untouched and still A's.
  await a.page.reload();
  await expect(a.page.getByRole("heading", { level: 1, name })).toBeVisible();
  const mine = await apiFromPage(a.page, "GET", `/projects/${id}`);
  expect(mine.body).toMatchObject({ name, revision: 1, lifecycle: "active" });
  await a.context.close();
  await b.context.close();
});

test("journey 5: session cookie, restoration, sign-out and replay", async ({ page, context }) => {
  const email = uniqueEmail("j5");
  await signUp(page, email);

  const cookies = await context.cookies(API_URL);
  const session = cookies.find((c) => c.name === "novaflow_session");
  expect(session).toBeDefined();
  expect(session).toMatchObject({ httpOnly: true, sameSite: "Strict", path: "/" });
  expect(session!.domain.startsWith(".")).toBe(false); // host-only
  // Nothing the page's scripts can reach holds a credential.
  const exposed = await page.evaluate(() => ({
    cookie: document.cookie,
    local: Object.keys(localStorage).length,
    session: Object.keys(sessionStorage).length,
  }));
  expect(exposed).toEqual({ cookie: "", local: 0, session: 0 });

  await page.reload();
  await expect(page.getByRole("button", { name: /^Account:/ })).toBeVisible();

  await signOut(page);
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fdashboard/);

  // The old cookie value, replayed, is dead on the server.
  await context.addCookies([{ ...session!, expires: -1 }]);
  const replay = await apiFromPage(page, "GET", "/auth/session");
  expect(replay.status).toBe(401);
});

test("CSRF: a mutation without the session's token is refused and changes nothing", async ({
  page,
}) => {
  await signUp(page, uniqueEmail("csrf"), "Original Name");
  const attempt = await apiFromPage(
    page,
    "PATCH",
    "/auth/me",
    { display_name: "Forged" },
    { csrf: false },
  );
  expect(attempt.status).toBe(403);
  expect(attempt.body.code).toBe("csrf_failed");
  const me = await apiFromPage(page, "GET", "/auth/me");
  expect(me.body.display_name).toBe("Original Name");
});

test("CSRF: another origin cannot read or write with the user's session", async ({ page }) => {
  await signUp(page, uniqueEmail("xorigin"));
  const before = await apiFromPage(page, "GET", "/projects/summary");

  // Same app, different origin (127.0.0.1 is another site than localhost):
  // the browser withholds the SameSite=Strict cookie and CORS refuses it.
  const evil = await page.context().newPage();
  await evil.goto("http://127.0.0.1:3000/sign-in");
  const outcome = await evil.evaluate(async (api) => {
    const results: string[] = [];
    for (const [method, path, body] of [
      ["GET", "/auth/session", undefined],
      ["POST", "/projects", JSON.stringify({ name: "Planted" })],
    ] as const) {
      try {
        const response = await fetch(`${api}${path}`, {
          method,
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body,
        });
        results.push(`${method} ${response.status}`);
      } catch {
        results.push(`${method} blocked`);
      }
    }
    return results;
  }, API_URL);
  expect(outcome).toEqual(["GET blocked", "POST blocked"]);
  const after = await apiFromPage(page, "GET", "/projects/summary");
  expect(after.body).toEqual(before.body);
});

test("password change signs out the other browser; the old password stops working", async ({
  browser,
}) => {
  const first = await newSignedInContext(browser, "pw");
  const second = await browser.newContext();
  const other = await second.newPage();
  await signIn(other, first.email);
  await other.goto("/projects");

  await first.page.goto("/account");
  await first.page.getByLabel("Current password").fill(PASSWORD);
  await first.page.getByLabel("New password", { exact: true }).fill("a brand new long passphrase");
  await first.page.getByLabel("Repeat new password").fill("a brand new long passphrase");
  await first.page.getByRole("button", { name: "Change password" }).click();
  // The toast title is rendered once visibly and once for screen readers.
  await expect(first.page.getByText("Password changed").first()).toBeVisible();
  await first.page.reload();
  await expect(
    first.page.getByRole("heading", { level: 1, name: "Account settings" }),
  ).toBeVisible();

  await other.reload();
  await expect(other).toHaveURL(/\/sign-in\?next=%2Fprojects/);
  const fresh = await browser.newContext();
  const check = await fresh.newPage();
  await check.goto("/sign-in");
  await check.getByLabel("Email").fill(first.email);
  await check.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await check.getByRole("button", { name: "Sign in" }).click();
  await expect(check.getByRole("alert").filter({ hasText: "do not match" })).toBeVisible();
  await Promise.all([first.context.close(), second.close(), fresh.close()]);
});

test("switching accounts in one tab never shows the previous account's projects", async ({
  page,
}) => {
  const first = uniqueEmail("switch-a");
  await signUp(page, first);
  const secret = uniqueName("Account A only");
  await createProject(page, secret);
  await page.goto("/projects");
  await expect(page.getByRole("link", { name: secret })).toBeVisible();
  await signOut(page);

  // Record any moment the previous account's project name is on screen.
  await page.evaluate((text) => {
    const w = window as unknown as { __leaked: boolean };
    w.__leaked = false;
    new MutationObserver(() => {
      if (document.body.innerText.includes(text)) w.__leaked = true;
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
  }, secret);
  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Account B");
  await page.getByLabel("Email").fill(uniqueEmail("switch-b"));
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  // Signed up from a sign-in page that remembered /projects: lands there.
  await expect(page).toHaveURL(/\/projects$/);
  await expect(page.getByRole("button", { name: "Account: Account B" })).toBeVisible();
  await expect(page.getByText("No projects yet")).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __leaked: boolean }).__leaked)).toBe(
    false,
  );
});

test("search, sort and server pagination over real data", async ({ page }) => {
  await signUp(page, uniqueEmail("pages"));
  // 23 projects through the API (the UI path is covered above): one more page
  // than the default page size of 20.
  for (let i = 0; i < 23; i++) {
    const created = await apiFromPage(page, "POST", "/projects", {
      name: `Batch ${String(i).padStart(2, "0")}${i % 5 === 0 ? " campaign" : ""}`,
    });
    expect(created.status).toBe(201);
  }
  await page.goto("/projects?sort=name");
  const rows = page.getByRole("list", { name: "Projects" }).getByRole("listitem");
  await expect(rows).toHaveCount(20);
  await expect(rows.first()).toContainText("Batch 00 campaign");
  await page.getByRole("button", { name: "Load more projects" }).click();
  await expect(rows).toHaveCount(23);
  await expect(page.getByRole("button", { name: "Load more projects" })).toHaveCount(0);

  await page.getByLabel("Search by name").fill("CAMPAIGN");
  await expect(page).toHaveURL(/q=CAMPAIGN/);
  await expect(rows).toHaveCount(5);
  await expect(page.getByRole("status").filter({ hasText: "match" })).toContainText(
    "5 projects match",
  );
  await page.getByLabel("Search by name").fill("no such thing");
  await expect(page.getByText("No projects match “no such thing”")).toBeVisible();
  await page.getByRole("button", { name: "Clear search" }).first().click();
  // Back to the unfiltered list, both pages already loaded (cached per account).
  await expect(rows).toHaveCount(23);
});

test("signed-in pages pass automated accessibility checks with real data", async ({ page }) => {
  await signUp(page, uniqueEmail("a11y"));
  const id = await createProject(page, uniqueName("Accessible"), "Brief text");
  for (const path of [
    "/dashboard",
    "/projects",
    `/projects/${id}`,
    `/projects/${id}/settings`,
    "/account",
  ]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
    await expectNoAxeViolations(page);
  }
});

test("an anonymous visit checks the session once, quietly, with no loop", async ({ page }) => {
  // The one expected 401: GET /auth/session answers "not signed in". It is
  // handled as a normal state - no error UI, no retry, no redirect.
  const checks: number[] = [];
  const failures: string[] = [];
  page.on("response", (r) => r.url() === `${API_URL}/auth/session` && checks.push(r.status()));
  page.on("pageerror", (e) => failures.push(e.message));
  for (const path of ["/sign-in", "/sign-up"]) {
    checks.length = 0;
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForTimeout(1_000);
    // Leaving and returning to the tab does not ask again for an anonymous visitor.
    await page.evaluate(() => {
      window.dispatchEvent(new Event("blur"));
      document.dispatchEvent(new Event("visibilitychange", { bubbles: true }));
      window.dispatchEvent(new Event("focus"));
    });
    await page.waitForTimeout(1_000);
    expect(checks, path).toEqual([401]);
    expect(page.url()).toMatch(new RegExp(`${path}$`));
    await expect(page.getByText("Your session ended")).toHaveCount(0);
    await expect(page.getByRole("alert").filter({ hasText: /./ })).toHaveCount(0);
  }
  // The public landing page does not ask at all.
  checks.length = 0;
  await page.goto("/");
  await page.waitForTimeout(500);
  expect(checks).toEqual([]);
  expect(failures).toEqual([]);
});
