import { defineConfig, devices } from "@playwright/test";

// The browser suite runs against a PRODUCTION build, so it sees what users
// get: real security headers, the dev-only showcase served as 404.
const API_URL = process.env.E2E_API_URL ?? "http://localhost:8000";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      // Mocked: every backend call is intercepted (e2e/fixtures.ts).
      name: "chromium-desktop",
      testIgnore: /integration\//,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
    },
    {
      name: "chromium-mobile",
      testIgnore: /integration\//,
      use: { ...devices["Pixel 7"], viewport: { width: 390, height: 844 } },
    },
    {
      // Real: NO interception. Needs the FastAPI backend at E2E_API_URL with a
      // disposable MongoDB behind it. Never calls AWS or Bedrock.
      name: "integration",
      testMatch: /integration\/.*\.spec\.ts/,
      use: { ...devices["Desktop Chrome"] },
      // One real backend serves every worker; Argon2 sign-ups are CPU-bound.
      expect: { timeout: 10_000 },
    },
  ],
  webServer: {
    command: "npm run build && npm run start",
    url: "http://localhost:3000",
    reuseExistingServer: !process.env.CI,
    timeout: 240_000,
    env: {
      NEXT_PUBLIC_API_URL: API_URL,
      // Upgrade Phase 3: the storage origin the CSP lets uploads reach (Moto in CI).
      NEXT_PUBLIC_UPLOAD_ORIGIN: process.env.E2E_UPLOAD_ORIGIN ?? "",
      NEXT_TELEMETRY_DISABLED: "1",
    },
  },
});
