// Browser checks for the static portfolio page (site/).
//   node scripts/check-site.mjs http://127.0.0.1:8090 OUT_DIR
// axe (WCAG 2.2 AA tags), console/page/request errors, forced colours,
// 200% zoom reflow, and screenshots at desktop and phone sizes. Exit 1 on any problem.
import AxeBuilder from "@axe-core/playwright";
import { chromium } from "playwright";

const [base, out] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "msedge" });
const problems = [];
// Links: every #anchor exists, and local paths are relative, so the page also
// works under a project path such as /Amazon_Nova_Project/.
const html = await (await fetch(base + "/")).text();
const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]));
for (const [, link] of html.matchAll(/(?:href|src|poster)="([^"]+)"/g)) {
  if (link.startsWith("#")) {
    if (!ids.has(link.slice(1))) problems.push(`no target for ${link}`);
  } else if (link.startsWith("/")) problems.push(`absolute path breaks on Pages: ${link}`);
  else if (!link.startsWith("http")) {
    const r = await fetch(`${base}/${link}`, { method: "HEAD" });
    if (!r.ok) problems.push(`HTTP ${r.status} ${link}`);
  }
}
if (html.includes("@@")) problems.push("unfilled placeholder");
for (const [name, viewport, extra] of [
  ["desktop", { width: 1440, height: 900 }, {}],
  ["mobile", { width: 390, height: 844 }, { deviceScaleFactor: 2 }],
  ["forced-colors", { width: 1280, height: 900 }, { forcedColors: "active" }],
]) {
  const ctx = await browser.newContext({ viewport, ...extra });
  const page = await ctx.newPage();
  page.on("console", (m) => m.type() === "error" && problems.push(`${name} console: ${m.text()}`));
  page.on("pageerror", (e) => problems.push(`${name} pageerror: ${e}`));
  page.on("requestfailed", (r) => {
    // A media element aborts its own metadata probe; that is not a failure.
    if (!r.failure()?.errorText.includes("ERR_ABORTED"))
      problems.push(`${name} requestfailed: ${r.url()}`);
  });
  page.on(
    "response",
    (r) => r.status() >= 400 && problems.push(`${name} HTTP ${r.status()} ${r.url()}`),
  );
  await page.goto(base + "/", { waitUntil: "networkidle" });
  // Bring each lazy image into view, as a reader would, and wait for it to decode.
  const broken = [];
  for (const img of await page.locator("img").all()) {
    await img.scrollIntoViewIfNeeded();
    const ok = await img.evaluate((i) =>
      i
        .decode()
        .then(() => i.naturalWidth > 0)
        .catch(() => false),
    );
    if (!ok) broken.push(await img.getAttribute("src"));
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  for (const src of broken) problems.push(`${name} image did not load: ${src}`);
  const axe = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  for (const v of axe.violations) problems.push(`${name} axe ${v.id}: ${v.nodes.length} node(s)`);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  if (overflow > 1) problems.push(`${name} horizontal overflow ${overflow}px`);
  await page.screenshot({ path: `${out}/site-${name}.png`, fullPage: name !== "forced-colors" });
  if (name === "desktop") {
    // 200% text zoom (WCAG 1.4.4 / 1.4.10): no horizontal scrolling.
    await page.evaluate(() => (document.documentElement.style.fontSize = "200%"));
    const z = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (z > 1) problems.push(`zoom200 horizontal overflow ${z}px`);
    const playable = await page
      .locator("video")
      .evaluate((v) => v.canPlayType("video/mp4") && v.textTracks.length);
    if (!playable) problems.push("walkthrough video not playable");
  }
  await ctx.close();
}
await browser.close();
process.stdout.write(`${JSON.stringify({ problems }, null, 1)}\n`);
process.exit(problems.length ? 1 : 0);
