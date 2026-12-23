// Records the portfolio walkthrough and screenshots from the REAL application
// (the demo profile, results of a real scripts/local_ai_journey.py run).
//   node scripts/record-walkthrough.mjs EMAIL PROJECT_ID VIDEO_ID CORRECTED_ID POLICY_ID OUT_DIR
// Nothing is mocked: every screen is the running app with its own data.
import { chromium } from "playwright";

const [email, projectId, videoId, correctedId, policyId, out] = process.argv.slice(2);
const base = process.env.NOVAFLOW_WEB_ORIGIN ?? "http://localhost:8080";
const password = "a long journey passphrase";
const pause = (page, ms = 1800) => page.waitForTimeout(ms);

async function signIn(page) {
  await page.goto(`${base}/sign-in`, { waitUntil: "networkidle" });
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.keyboard.press("Enter");
  await page.waitForURL(/dashboard|projects/, { timeout: 30000 });
}

async function glide(page, total, steps = 8) {
  for (let i = 0; i < steps; i++) {
    await page.mouse.wheel(0, total / steps);
    await page.waitForTimeout(120);
  }
}

const browser = await chromium.launch({ channel: "msedge" });

// 1. Walkthrough video (desktop).
const ctx = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  recordVideo: { dir: out, size: { width: 1440, height: 900 } },
});
const page = await ctx.newPage();
await signIn(page);
await pause(page);
await page.goto(`${base}/projects/${projectId}`, { waitUntil: "networkidle" });
await pause(page);
await page.goto(`${base}/projects/${projectId}/videos/${videoId}`, { waitUntil: "networkidle" });
await pause(page, 2500);
const video = page.locator("video").first();
await video.evaluate((v) => v.play().catch(() => {}));
await pause(page, 3500);
await video.evaluate((v) => v.pause());
const finding = page.getByRole("button", { name: /^0:0\d/ }).first();
if (await finding.count()) {
  await finding.scrollIntoViewIfNeeded();
  await finding.click();
  await pause(page, 2500);
}
await page.mouse.move(1100, 500);
await glide(page, 1400);
await pause(page, 2500);
await glide(page, 1400);
await pause(page, 2500);
await glide(page, 1400);
await pause(page, 2500);
await page.goto(`${base}/projects/${projectId}/videos/${correctedId}`, {
  waitUntil: "networkidle",
});
await pause(page, 2500);
await glide(page, 900);
await pause(page, 2500);
await page.goto(`${base}/projects/${projectId}/reports`, { waitUntil: "networkidle" });
await pause(page, 2500);
await page.goto(`${base}/policies/${policyId}`, { waitUntil: "networkidle" });
await pause(page, 2500);
const recorded = await page.video().path();
await ctx.close();

// 2. Screenshots for the gallery.
const shots = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
const s = await shots.newPage();
await signIn(s);
await s.goto(`${base}/projects/${projectId}/videos/${videoId}`, { waitUntil: "networkidle" });
const first = s.getByRole("button", { name: /^0:0\d/ }).first();
if (await first.count()) await first.click();
await s.waitForTimeout(1200);
await s.screenshot({ path: `${out}/workspace-desktop.png` });
await s.goto(`${base}/policies/${policyId}`, { waitUntil: "networkidle" });
await s.waitForTimeout(800);
await s.screenshot({ path: `${out}/policy-desktop.png` });
await shots.close();

const phone = await browser.newContext({
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
});
const m = await phone.newPage();
await signIn(m);
await m.goto(`${base}/projects/${projectId}/videos/${videoId}`, { waitUntil: "networkidle" });
await m.waitForTimeout(1200);
await m.screenshot({ path: `${out}/workspace-mobile.png` });
await m.goto(`${base}/dashboard`, { waitUntil: "networkidle" });
await m.waitForTimeout(800);
await m.screenshot({ path: `${out}/dashboard-mobile.png` });
await phone.close();
await browser.close();
process.stdout.write(`${JSON.stringify({ recorded })}\n`);
