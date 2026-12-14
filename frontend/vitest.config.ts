import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL(".", import.meta.url)) } },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./vitest.setup.ts"],
    include: ["**/*.test.{ts,tsx}"],
    exclude: ["node_modules/**", "e2e/**", ".next/**"],
    // A fixed, unroutable origin: unit tests must never reach a real server.
    env: { NEXT_PUBLIC_API_URL: "http://api.test" },
    coverage: {
      provider: "v8",
      include: ["lib/**", "features/**", "components/**", "app/**"],
      exclude: ["**/*.test.*", "app/dev/**"],
      reporter: ["text-summary", "text"],
    },
  },
});
