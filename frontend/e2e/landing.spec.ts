import { expect, expectNoAxeViolations, test } from "./fixtures";

test.describe("landing page", () => {
  test("loads with one h1 and the expected landmarks", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveTitle(/NovaFlow/);
    await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
    await expect(page.getByRole("heading", { level: 1 })).toHaveAccessibleName(
      "Mark it up. Don't guess. Prove it.",
    );
    for (const landmark of ["banner", "main", "contentinfo"] as const) {
      await expect(page.getByRole(landmark)).toHaveCount(1);
    }
  });

  test("labels the illustrative frame as illustrative where it appears", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText("Illustrative · review")).toBeVisible();
    await expect(page.getByText("Finding · illustrative")).toBeVisible();
  });

  test("anyone can try a sample review on this page, without an account", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: "Try me" }).last().click();
    await page.getByRole("button", { name: "Check this advert" }).click();
    await page
      .locator("#try ol")
      .getByRole("button", { name: /ZESTRA/ })
      .click();
    await expect(page.getByTestId("sample-region")).toBeVisible(); // the video really seeked
    await page.getByRole("button", { name: /Next: correct/ }).click();
    await page.getByRole("radio", { name: /Solid mask/ }).check();
    await page.getByRole("button", { name: /Approve/ }).click();
    await expect(page.getByRole("heading", { name: /no longer detected/ })).toBeVisible();
    await expect
      .poll(() => page.locator("#try video").evaluate((v: HTMLVideoElement) => v.currentTime))
      .toBeCloseTo(6, 1);
    await expect(page).toHaveURL(/#try$/);
    await expectNoAxeViolations(page);
  });

  test("has no broken internal links or anchors", async ({ page, request }) => {
    await page.goto("/");
    const hrefs = await page
      .locator("a[href]")
      .evaluateAll((links) => [...new Set(links.map((a) => a.getAttribute("href") ?? ""))]);
    for (const href of hrefs.filter((h) => h.startsWith("/"))) {
      const [path, hash] = href.split("#");
      const response = await request.get(path || "/");
      expect(response.status(), href).toBe(200);
      if (hash) await expect(page.locator(`#${hash}`), href).toHaveCount(1);
    }
    for (const external of await page.locator('a[target="_blank"]').all()) {
      await expect(external).toHaveAttribute("rel", /noopener/);
    }
  });

  test("passes automated accessibility checks", async ({ page }) => {
    await page.goto("/");
    await expectNoAxeViolations(page);
  });

  test("never scrolls sideways", async ({ page }) => {
    await page.goto("/");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
});

test.describe("keyboard and motion", () => {
  test("the first Tab reaches a visible skip link that moves focus to main", async ({
    page,
    browserName,
  }) => {
    test.skip(browserName !== "chromium");
    await page.goto("/");
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "Skip to content" });
    await expect(skip).toBeFocused();
    await expect(skip).toBeInViewport();
    await page.keyboard.press("Enter");
    await expect(page.locator("main#main")).toBeFocused();
  });

  test("focused controls show a visible outline", async ({ page }) => {
    await page.goto("/");
    const cta = page.getByRole("link", { name: /See how it works/ });
    await cta.focus();
    const outline = await cta.evaluate((el) => getComputedStyle(el).outlineStyle);
    expect(outline).not.toBe("none");
  });

  test("honours prefers-reduced-motion", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/");
    const duration = await page
      .getByRole("link", { name: /See how it works/ })
      .evaluate((el) => getComputedStyle(el).transitionDuration);
    expect(Number.parseFloat(duration)).toBeLessThan(0.001);
  });
});

test.describe("mobile navigation", () => {
  test("opens a menu dialog, closes on Escape and restores focus", async ({ page, isMobile }) => {
    test.skip(!isMobile, "The menu button exists below the md breakpoint only.");
    await page.goto("/");
    const trigger = page.getByRole("button", { name: "Open menu" });
    await trigger.click();
    const dialog = page.getByRole("dialog", { name: "Menu" });
    await expect(dialog.getByRole("link", { name: "Method" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(trigger).toBeFocused();
  });

  test("menu links navigate and close the menu", async ({ page, isMobile }) => {
    test.skip(!isMobile);
    await page.goto("/");
    await page.getByRole("button", { name: "Open menu" }).click();
    await page.getByRole("dialog").getByRole("link", { name: "Architecture" }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(page).toHaveURL(/#architecture$/);
  });
});
