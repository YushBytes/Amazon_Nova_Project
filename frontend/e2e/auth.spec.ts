import { expect, expectNoAxeViolations, test } from "./fixtures";

// MOCKED: the backend is unreachable here (fixtures.ts), which is enough for
// the parts of sign-in and sign-up that never reach it: validation, labels,
// keyboard use and accessibility. Real sign-in is e2e/integration/.

test.describe("sign-in and sign-up pages", () => {
  test("the landing page leads to both", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: "Get started" }).first().click();
    await expect(page).toHaveURL(/\/sign-up$/);
    await expect(page.getByRole("heading", { level: 1, name: "Start a workspace." })).toBeVisible();
    await page.getByRole("link", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/sign-in$/);
  });

  test("sign-up checks every field before sending anything", async ({ page }) => {
    const sent: string[] = [];
    page.on("request", (r) => r.method() === "POST" && sent.push(r.url()));
    await page.goto("/sign-up");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Enter the name to show in NovaFlow.")).toBeVisible();
    await expect(page.getByText("Enter a valid email address.")).toBeVisible();
    await expect(page.getByText("Use at least 12 characters.")).toBeVisible();
    // The first invalid field takes focus and names its error.
    const name = page.getByLabel("Name");
    await expect(name).toBeFocused();
    await expect(name).toHaveAttribute("aria-invalid", "true");
    await expect(name).toHaveAccessibleDescription(/Enter the name/);
    expect(sent).toEqual([]);
  });

  test("the password toggle is a labelled, pressed-state button", async ({ page }) => {
    await page.goto("/sign-in");
    const password = page.getByLabel("Password", { exact: true });
    await password.fill("correct horse battery");
    const toggle = page.getByRole("button", { name: "Show password" });
    await expect(toggle).toHaveAttribute("aria-pressed", "false");
    await toggle.click();
    await expect(password).toHaveAttribute("type", "text");
    await expect(page.getByRole("button", { name: "Hide password" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  test("an unreachable server is reported in words, without leaving the form", async ({ page }) => {
    await page.goto("/sign-in");
    await page.getByLabel("Email").fill("ada@example.com");
    await page.getByLabel("Password", { exact: true }).fill("any password at all");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "could not be reached" })).toBeVisible();
    await expect(page).toHaveURL(/\/sign-in$/);
  });

  test("an expired session is explained on arrival", async ({ page }) => {
    await page.goto("/sign-in?next=%2Fprojects&reason=expired");
    await expect(page.getByRole("status").filter({ hasText: "Your session ended" })).toBeVisible();
  });

  test("a protected page sends an anonymous visitor to sign in", async ({ page }) => {
    // The session check is refused, as an unreachable server would - the
    // guard must not show the page; it reports the problem.
    await page.goto("/dashboard");
    await expect(
      page.getByRole("alert").filter({ hasText: "Your session could not be checked" }),
    ).toBeVisible();
  });

  for (const path of ["/sign-in", "/sign-up", "/recover"]) {
    test(`${path} passes automated accessibility checks`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expectNoAxeViolations(page);
    });
  }
});
