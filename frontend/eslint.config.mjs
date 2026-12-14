import nextCoreWebVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

const config = [
  ...nextCoreWebVitals,
  ...nextTypescript,
  {
    rules: {
      // Project rules carried over from the removed frontend (CLAUDE.md §8).
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/ban-ts-comment": "error",
      "no-alert": "error",
      "no-console": ["error", { allow: ["warn", "error"] }],
      // lib/zod.ts sets jitless so Zod never trips the CSP's eval ban.
      "@typescript-eslint/no-restricted-imports": [
        "error",
        {
          paths: [
            {
              name: "zod",
              message: 'Import { z } from "@/lib/zod" (CSP-safe, size-safe configuration).',
              allowTypeImports: true,
            },
            {
              name: "zod/mini",
              message: 'Import { z } from "@/lib/zod" (CSP-safe, size-safe configuration).',
              allowTypeImports: true,
            },
          ],
        },
      ],
    },
  },
  { files: ["lib/zod.ts"], rules: { "@typescript-eslint/no-restricted-imports": "off" } },
  {
    ignores: [
      ".next/**",
      "coverage/**",
      "playwright-report/**",
      "test-results/**",
      "next-env.d.ts",
    ],
  },
];
export default config;
