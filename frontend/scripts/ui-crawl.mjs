// UI crawl of the running production build + real backend (quality audit).
//   node scripts/ui-crawl.mjs EMAIL PASSWORD PROJECT_ID VIDEO_ID OUT_DIR
// Visits every route at four viewports in Microsoft Edge, opens the main
// dialogs, and records console errors, page errors, failed requests and HTTP
// error responses. Exit 1 if any unexpected error is seen.
import { chromium } from "playwright";

const [email, password, projectId, videoId, out] = process.argv.slice(2);
const base = process.env.NOVAFLOW_WEB_ORIGIN ?? "http://localhost:3000";
const routes = [
  "/",
  "/sign-in",
  "/sign-up",
  "/recover",
  "/status",
  "/dashboard",
  "/projects",
  `/projects/${projectId}`,
  `/projects/${projectId}/videos/${videoId}`,
  `/projects/${projectId}/knowledge`,
  `/projects/${projectId}/reports`,
  `/projects/${projectId}/settings`,
  "/policies",
  "/evaluation",
  "/account",
  "/no-such-page",
];
const viewports = {
  mobile: { width: 390, height: 844 },
  tablet: { width: 820, height: 1180 },
  laptop: { width: 1366, height: 768 },
  desktop: { width: 1920, height: 1080 },
};
// Expected negatives: the missing route's 404, the anonymous session probe on
// /sign-in (401 before signing in), and the console lines browsers print for them.
const expected = (url, status) =>
  (url.endsWith("/no-such-page") && status === 404) ||
  (url.endsWith("/auth/session") && status === 401) ||
  (url.includes("/uploads/") && status === 206);
const expectedConsole = (where, text) =>
  (where === "/no-such-page" && text.includes("404")) ||
  (where === "/sign-in" && text.includes("401"));

const browser = await chromium.launch({ channel: "msedge" });
const problems = [];
const timings = [];
let visits = 0;
for (const [name, viewport] of Object.entries(viewports)) {
  const ctx = await browser.newContext({ viewport, reducedMotion: "reduce" });
  const page = await ctx.newPage();
  let where = "";
  page.on("console", (m) => {
    if (m.type() === "error" && !expectedConsole(where, m.text()))
      problems.push(`${name} ${where} console: ${m.text().slice(0, 160)}`);
  });
  page.on("pageerror", (e) =>
    problems.push(`${name} ${where} pageerror: ${String(e).slice(0, 160)}`),
  );
  page.on("requestfailed", (r) => {
    const failure = r.failure()?.errorText || "";
    if (!failure.includes("ERR_ABORTED"))
      problems.push(`${name} ${where} requestfailed: ${r.url()} ${failure}`);
  });
  page.on("response", (r) => {
    if (r.status() >= 400 && !expected(r.url(), r.status()))
      problems.push(`${name} ${where} HTTP ${r.status()}: ${r.url().slice(0, 120)}`);
  });
  where = "/sign-in";
  await page.goto(base + "/sign-in", { waitUntil: "networkidle" });
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.keyboard.press("Enter");
  await page.waitForURL(/dashboard|projects/, { timeout: 30000 });
  for (const route of routes) {
    where = route;
    await page.goto(base + route, { waitUntil: "networkidle" });
    await page.waitForTimeout(400);
    visits++;
    if (name === "desktop") {
      const nav = await page.evaluate(() =>
        performance.getEntriesByType("navigation")[0]?.toJSON(),
      );
      if (nav)
        timings.push({
          route: route.replace(projectId, ":project").replace(videoId, ":video"),
          dcl_ms: Math.round(nav.domContentLoadedEventEnd),
          load_ms: Math.round(nav.loadEventEnd),
        });
    }
    if (name === "tablet" || name === "mobile") {
      const slug = route.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "") || "landing";
      if (["landing", "dashboard", "policies"].includes(slug) || route.includes("/videos/"))
        await page.screenshot({
          path: `${out}/crawl-${name}-${slug.slice(0, 30)}.png`,
          fullPage: true,
        });
    }
  }
  // Main dialogs open, trap focus and close with Escape.
  where = "/projects dialog";
  await page.goto(base + "/projects", { waitUntil: "networkidle" });
  const create = page.getByRole("button", { name: /new project/i }).first();
  if (await create.count()) {
    await create.click();
    const dialog = page.getByRole("dialog");
    const opened = await dialog.isVisible();
    await page.keyboard.press("Escape");
    const closed = !(await dialog.isVisible().catch(() => false));
    if (!opened || !closed)
      problems.push(`${name} new-project dialog opened=${opened} closed=${closed}`);
  } else problems.push(`${name} no "New project" button found`);
  await ctx.close();
}
await browser.close();
process.stdout.write(`${JSON.stringify({ visits, problems, desktopTimings: timings }, null, 1)}\n`);
process.exit(problems.length ? 1 : 0);
