// Walks the portfolio's "Try me" page as a visitor would, at two sizes.
//   node scripts/check-try.mjs http://127.0.0.1:8792/Amazon_Nova_Project OUT_DIR
// The server must support byte ranges (GitHub Pages does; python -m http.server
// does not), or the browser cannot seek. Exit 1 on any problem.
import AxeBuilder from "@axe-core/playwright";
import { chromium } from "playwright";

const [base, out] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "msedge" });
const problems = [];

async function walk(name, viewport) {
  const context = await browser.newContext({ viewport, reducedMotion: "reduce" });
  const page = await context.newPage();
  const say = (text) => problems.push(`${name}: ${text}`);
  const need = (ok, text) => ok || say(text);
  page.on("console", (m) => m.type() === "error" && say(m.text()));
  page.on("pageerror", (e) => say(String(e)));
  page.on("request", (r) => r.url().startsWith(base) || say(`outside request ${r.url()}`));
  const check = async (step) => {
    const axe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    for (const v of axe.violations) say(`${step} ${v.id}: ${v.nodes[0].html.slice(0, 140)}`);
    const text = await page.locator("main").innerText();
    need(!/\b(null|undefined|NaN)\b|\[object/.test(text), `${step} prints a stray value`);
    const top = await page.evaluate(() => {
      const el = document.activeElement.closest(".panel") && document.activeElement;
      const v = document.querySelector(".try-viewer").getBoundingClientRect();
      if (!el || innerWidth >= 1024) return true;
      return el.getBoundingClientRect().top >= v.bottom - 1 || v.top > 0;
    });
    need(top, `${step} focus is hidden under the video`);
    need(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      `${step} scrolls sideways`,
    );
    await page.screenshot({ path: `${out}/try-${name}-${step}.png` });
  };
  const at = (t) =>
    page
      .waitForFunction(
        (s) => {
          const v = document.querySelector("video");
          return v.readyState >= 2 && !v.seeking && Math.abs(v.currentTime - s) < 0.05;
        },
        t,
        { timeout: 8000 },
      )
      .catch(() => say(`video did not reach ${t} s`));
  const press = async (label) => {
    await page.getByRole("button", { name: label }).focus();
    await page.keyboard.press("Enter"); // keyboard only, throughout
  };

  await page.goto(`${base}/index.html`);
  await page.getByRole("link", { name: "Try me: review" }).click();
  await page.getByRole("heading", { name: "Know the rules" }).waitFor();
  await check("1-rules");
  await press("Check this advert");
  need((await page.locator(".issue").count()) === 4, "expected four issues");
  await page.locator(".issue").first().press("Enter");
  await at(6);
  need(await page.locator("#box").isVisible(), "the region is not drawn");
  await press("False alarm");
  need(
    (await page.locator("#answer").innerText()).startsWith("Not quite"),
    "wrong answer accepted",
  );
  await press("Real problem");
  need((await page.locator("#answer").innerText()).startsWith("Correct"), "right answer refused");
  await check("2-issues");
  await page.locator(".issue").nth(3).press("Enter");
  await press("False alarm");
  need((await page.locator("#answer").innerText()).startsWith("Correct"), "false alarm refused");
  await press("Next: correct the rival can");
  need(await page.locator("#approve").isDisabled(), "approval possible without a method");
  await page.getByRole("radio", { name: /Blur/ }).focus();
  await page.keyboard.press("Space");
  await check("3-correct");
  await press("Approve and see the result");
  await page.getByRole("heading", { name: "still visible" }).waitFor();
  await at(6);
  await check("4-blur");
  await press("Try the solid mask instead");
  await page.getByRole("heading", { name: "no longer detected" }).waitFor();
  await at(6);
  await check("4-mask");
  await press("Original");
  need((await page.locator("video").getAttribute("src")).includes("original"), "no original view");
  await press("Start again");
  await page.getByRole("heading", { name: "Know the rules" }).waitFor();
  await context.close();
}

await Promise.all([
  walk("desktop", { width: 1366, height: 768 }),
  walk("phone", { width: 390, height: 844 }),
]);
await browser.close();
process.stdout.write(`${JSON.stringify({ problems }, null, 1)}\n`);
process.exit(problems.length ? 1 : 0);
