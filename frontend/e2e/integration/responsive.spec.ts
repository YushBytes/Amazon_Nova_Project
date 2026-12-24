import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { PASSWORD, signUp, uniqueEmail, uniqueName } from "./helpers";

// Journey 7 - the signed-in experience on a phone and at 400% zoom, against
// the real stack, driven by keyboard where it matters.

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.scrollingElement!.scrollWidth - window.innerWidth,
  );
  expect(overflow, `horizontal overflow on ${page.url()}`).toBeLessThanOrEqual(0);
}

test.describe("phone (390 px)", () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test("sign up, navigate by drawer, create and archive a project", async ({ page }) => {
    await signUp(page, uniqueEmail("mobile"), "Mobile Person");
    await noHorizontalScroll(page);

    await page.getByRole("button", { name: "Open navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await drawer.getByRole("link", { name: "Projects" }).click();
    await expect(drawer).toBeHidden();
    await expect(page.getByRole("heading", { level: 1, name: "Projects" })).toBeVisible();

    await page.getByRole("button", { name: "New project" }).click();
    const create = page.getByRole("dialog", { name: "New project" });
    const name = uniqueName("Phone project");
    await create.getByLabel("Name", { exact: true }).fill(name);
    await create.getByRole("button", { name: "Create project" }).click();
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    await noHorizontalScroll(page);

    // Keyboard: open the archive dialog, cancel with Escape, focus returns.
    const archive = page.getByRole("button", { name: "Archive" });
    await archive.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(archive).toBeFocused();

    await archive.click();
    await page.getByRole("button", { name: "Archive project" }).click();
    await expect(page.getByRole("button", { name: "Restore" })).toBeVisible();

    for (const path of ["/dashboard", "/projects?view=archived", "/account"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await noHorizontalScroll(page);
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(
        results.violations.map((v) => v.id),
        path,
      ).toEqual([]);
    }
  });
});

test.describe("400% zoom equivalent (320 CSS px)", () => {
  test.use({ viewport: { width: 320, height: 640 }, deviceScaleFactor: 2 });

  test("authentication and project pages reflow without horizontal scrolling", async ({ page }) => {
    for (const path of ["/sign-in", "/sign-up"]) {
      await page.goto(path);
      await noHorizontalScroll(page);
    }
    await page.goto("/sign-up");
    await page.getByLabel("Name", { exact: true }).fill("Zoom Person");
    await page.getByLabel("Email").fill(uniqueEmail("zoom"));
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
    for (const path of ["/dashboard", "/projects", "/account"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await noHorizontalScroll(page);
    }
  });
});

test("keyboard only: sign in and reach a project", async ({ page }) => {
  const address = uniqueEmail("keys");
  await signUp(page, address);
  await page.context().clearCookies();
  await page.goto("/sign-in");
  // The skip link comes first; then the wordmark/Home links; then the form.
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  const email = page.getByLabel("Email");
  for (let i = 0; i < 6 && !(await email.evaluate((el) => el === document.activeElement)); i++) {
    await page.keyboard.press("Tab");
  }
  await expect(email).toBeFocused();
  await page.keyboard.type(address);
  await page.keyboard.press("Tab");
  await page.keyboard.type(PASSWORD);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("button", { name: /^Account:/ })).toBeVisible();
});
