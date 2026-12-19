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
    await expect(nav.getByRole("link")).toHaveText([
      "Dashboard",
      "Projects",
      "Brand policies",
      "Evaluation",
      "System status",
    ]);
    // Unbuilt areas are text with their phase, never links.
    await expect(nav.getByText("Reports")).toBeVisible();
    await expect(nav.getByRole("link", { name: "Reports" })).toHaveCount(0);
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

  test("every page response carries its own CSP nonce and no inline-script allowance", async ({
    request,
  }) => {
    const policies = await Promise.all(
      ["/", "/", "/sign-in", "/status"].map(
        async (path) => (await request.get(path)).headers()["content-security-policy"] ?? "",
      ),
    );
    const nonces = policies.map((policy) => /'nonce-([A-Za-z0-9+/=]+)'/.exec(policy)?.[1]);
    expect(nonces.every((nonce) => nonce && nonce.length >= 22)).toBe(true);
    expect(new Set(nonces).size).toBe(nonces.length);
    for (const policy of policies) {
      const scriptSrc = policy.split(";").find((d) => d.trim().startsWith("script-src")) ?? "";
      expect(scriptSrc).toContain("'strict-dynamic'");
      expect(scriptSrc).not.toContain("unsafe-inline");
      expect(scriptSrc).not.toContain("unsafe-eval");
    }
  });

  test("the browser refuses injected markup's inline script", async ({ page, consoleErrors }) => {
    // What an HTML-injection (XSS) bug would plant: an inline event handler.
    // `page.evaluate` itself is privileged and bypasses CSP, so the payload
    // is inserted as markup and left to the page's own policy.
    await page.goto("/");
    await page.evaluate(() => {
      document.body.insertAdjacentHTML(
        "beforeend",
        '<img alt="" src="/no-such-image.png" onerror="window.__injected = true">',
      );
    });
    await page.waitForTimeout(500);
    const ran = await page.evaluate(
      () => (window as unknown as { __injected?: boolean }).__injected === true,
    );
    expect(ran).toBe(false);
    const violations = await page.evaluate(() => {
      const w = window as unknown as { __cspViolations: string[] };
      const found = [...w.__cspViolations];
      w.__cspViolations.length = 0; // expected here; the fixture checks the rest
      return found;
    });
    expect(violations.some((v) => v.startsWith("script-src"))).toBe(true);
    consoleErrors.length = 0; // the refused handler and the missing image are the point
  });

  test("Next.js's own scripts carry the response nonce", async ({ page }) => {
    const response = await page.goto("/sign-in");
    const nonce = /'nonce-([^']+)'/.exec(response?.headers()["content-security-policy"] ?? "")?.[1];
    const scriptNonces = await page.$$eval("script", (scripts) =>
      scripts.map((s) => (s as HTMLScriptElement).nonce),
    );
    expect(scriptNonces.length).toBeGreaterThan(0);
    expect(scriptNonces.every((value) => value === nonce)).toBe(true);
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
