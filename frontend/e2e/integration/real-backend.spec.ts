import { expect, test } from "@playwright/test";

// REAL INTEGRATION: no request interception. Requires the NovaFlow FastAPI
// backend at E2E_API_URL (default http://localhost:8000) with a reachable,
// disposable MongoDB. The health endpoints touch no AWS service, so this
// journey never calls S3, DynamoDB or Bedrock. If the backend is not running
// this test FAILS - it does not skip.

const API_URL = process.env.E2E_API_URL ?? "http://localhost:8000";

test("the status page reads the real backend's health endpoints", async ({ page }) => {
  const seen: Array<{ path: string; status: number }> = [];
  page.on("response", (response) => {
    // The header also asks whether anyone is signed in (/auth/session); this
    // test is about the health endpoints only.
    if (response.url().startsWith(`${API_URL}/health/`)) {
      seen.push({ path: new URL(response.url()).pathname, status: response.status() });
    }
  });

  await page.goto("/status");

  await expect(page.getByText("All reported checks pass", { exact: true })).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByText(/Database: ok/).first()).toBeAttached();
  await expect(page.getByText("Accepting requests").first()).toBeAttached();

  // Every answer came from the real server, one GET per endpoint.
  expect(seen.map((r) => r.path).sort()).toEqual([
    "/health/live",
    "/health/ready",
    "/health/worker",
  ]);
  expect(seen.every((r) => r.status === 200)).toBe(true);
});
