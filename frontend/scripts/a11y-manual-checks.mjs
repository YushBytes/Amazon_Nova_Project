// Feasible "manual" accessibility checks, automated against the running
// production build (Microsoft Edge). Records results; changes nothing.
//   node scripts/a11y-manual-checks.mjs EMAIL PASSWORD PROJECT_ID VIDEO_ID OUT_DIR
import { chromium } from "playwright";

const [email, password, projectId, videoId, out] = process.argv.slice(2);
const base = process.env.NOVAFLOW_WEB_ORIGIN ?? "http://localhost:3000";
const pages = [
  "/",
  "/dashboard",
  `/projects/${projectId}`,
  `/projects/${projectId}/videos/${videoId}`,
  "/policies",
];
const browser = await chromium.launch({ channel: "msedge" });
const result = {};

async function signIn(context) {
  const page = await context.newPage();
  await page.goto(base + "/sign-in", { waitUntil: "networkidle" });
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.keyboard.press("Enter"); // keyboard submit
  await page.waitForURL(/dashboard|projects/, { timeout: 30000 });
  return page;
}

// 1. Keyboard: every focus stop shows a visible indicator (outline or ring).
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await signIn(ctx);
  result.keyboard = {};
  for (const path of pages) {
    await page.goto(base + path, { waitUntil: "networkidle" });
    let stops = 0,
      invisible = [];
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press("Tab");
      const info = await page.evaluate(() => {
        const el = document.activeElement;
        if (!el || el === document.body) return null;
        const s = getComputedStyle(el);
        const visible =
          (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) ||
          (s.boxShadow && s.boxShadow !== "none");
        return {
          tag: el.tagName,
          label: (el.getAttribute("aria-label") || el.textContent || "").trim().slice(0, 30),
          visible,
        };
      });
      if (!info) break;
      stops++;
      if (!info.visible) invisible.push(`${info.tag}:${info.label}`);
    }
    result.keyboard[path] = { stops, without_visible_focus: invisible };
  }
  await ctx.close();
}

// 2. Windows High Contrast (forced colors) and 3. text spacing, 4. 320 px reflow.
for (const [name, options, css] of [
  ["forced-colors", { viewport: { width: 1440, height: 900 }, forcedColors: "active" }, null],
  [
    "text-spacing",
    { viewport: { width: 1440, height: 900 } },
    "* { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important; } p { margin-bottom: 2em !important; }",
  ],
  ["reflow-320", { viewport: { width: 320, height: 256 } }, null],
]) {
  const ctx = await browser.newContext({ ...options, reducedMotion: "reduce" });
  const page = await signIn(ctx);
  result[name] = {};
  for (const path of pages) {
    await page.goto(base + path, { waitUntil: "networkidle" });
    if (css) await page.addStyleTag({ content: css });
    await page.waitForTimeout(500);
    const metrics = await page.evaluate(() => {
      const doc = document.documentElement;
      const clipped = [
        ...document.querySelectorAll("button, a, label, h1, h2, h3, p, td, th, span"),
      ].filter((el) => {
        const s = getComputedStyle(el);
        return (
          (s.overflow === "hidden" || s.overflowX === "hidden") &&
          el.scrollWidth > el.clientWidth + 1 &&
          el.clientWidth > 0
        );
      }).length;
      return {
        horizontal_overflow: doc.scrollWidth > doc.clientWidth + 1,
        clipped_text_elements: clipped,
      };
    });
    result[name][path] = metrics;
    const slug = path.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "") || "landing";
    if (name !== "text-spacing" || path.includes("videos")) {
      await page.screenshot({
        path: `${out}/a11y-${name}-${slug.slice(0, 40)}.png`,
        fullPage: name !== "reflow-320",
      });
    }
  }
  await ctx.close();
}
await browser.close();
process.stdout.write(`${JSON.stringify(result, null, 1)}\n`);
