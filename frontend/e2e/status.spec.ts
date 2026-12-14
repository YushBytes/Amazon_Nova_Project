import { expect, expectNoAxeViolations, mockBackend, test } from "./fixtures";

// MOCKED: the backend is replaced by fixed responses. The real-backend
// journey is e2e/integration/real-backend.spec.ts.

test.describe("system status (mocked backend)", () => {
  test("shows a healthy backend from its health endpoints", async ({ page }) => {
    await mockBackend(page, "healthy");
    await page.goto("/status");
    await expect(page.getByText("All reported checks pass", { exact: true })).toBeVisible();
    await expect(page.getByText("Responding")).toBeVisible();
    // The result is also announced to screen readers through the live region.
    await expect(page.getByRole("status")).toContainText("All reported checks pass.");
    await expect(page.getByText("Execution mode: worker").first()).toBeAttached();
    await expect(page.getByText("completed", { exact: true })).toBeVisible();
  });

  test("reports an unreachable backend and recovers when asked to check again", async ({
    page,
  }) => {
    await mockBackend(page, "offline");
    await page.goto("/status");
    await expect(page.getByText("Backend unreachable", { exact: true })).toBeVisible();

    await mockBackend(page, "healthy");
    await page.getByRole("button", { name: /check again/i }).click();
    await expect(page.getByText("All reported checks pass", { exact: true })).toBeVisible();
  });

  test("shows a degraded backend instead of an error page", async ({ page }) => {
    await mockBackend(page, "degraded");
    await page.goto("/status");
    await expect(page.getByText("Backend needs attention", { exact: true })).toBeVisible();
    await expect(page.getByText("Not ready")).toBeVisible();
  });

  test("passes automated accessibility checks", async ({ page }) => {
    await mockBackend(page, "healthy");
    await page.goto("/status");
    await expect(page.getByText("All reported checks pass", { exact: true })).toBeVisible();
    await expectNoAxeViolations(page);
  });

  test("keeps job-state labels inside their cells when zoomed or narrow", async ({ page }) => {
    await mockBackend(page, "healthy");
    // 320 CSS px is a 1280 px window at 400% zoom (WCAG 1.4.10 reflow);
    // 640 is 200% zoom; 1024 is the narrowest width with the sidebar.
    for (const width of [320, 640, 1024]) {
      await page.setViewportSize({ width, height: 640 });
      await page.goto("/status");
      await expect(page.getByText("completed", { exact: true })).toBeVisible();
      const overflowing = await page
        .locator("dl dt")
        .evaluateAll((terms) =>
          terms.filter((dt) => dt.scrollWidth > dt.clientWidth).map((dt) => dt.textContent),
        );
      expect(overflowing, `at ${width}px`).toEqual([]);
    }
  });

  test("offers only built areas as links", async ({ page, isMobile }) => {
    await mockBackend(page, "healthy");
    await page.goto("/status");
    if (isMobile) await page.getByRole("button", { name: "Open navigation" }).click();
    const nav = page.getByRole("navigation", { name: "Application" }).last();
    await expect(nav.getByRole("link")).toHaveText(["System status"]);
    await expect(nav.getByText("Projects")).toBeVisible();
  });
});

test.describe("production build", () => {
  test.describe("dev-only showcase", () => {
    test.use({ allowNotFoundPage: true });
    test("is not served", async ({ request, page }) => {
      const response = await request.get("/dev/components");
      expect(response.status()).toBe(404);
      await page.goto("/dev/components");
      await expect(page.getByRole("heading", { name: "This page does not exist." })).toBeVisible();
    });
  });

  test("sends the security headers", async ({ request }) => {
    const headers = (await request.get("/")).headers();
    expect(headers["content-security-policy"]).toContain("frame-ancestors 'none'");
    expect(headers["content-security-policy"]).toContain("object-src 'none'");
    expect(headers["x-content-type-options"]).toBe("nosniff");
    expect(headers["x-frame-options"]).toBe("DENY");
    expect(headers["referrer-policy"]).toBe("strict-origin-when-cross-origin");
    expect(headers["x-powered-by"]).toBeUndefined();
  });
});
