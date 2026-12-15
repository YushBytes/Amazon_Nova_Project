# ADR 0002 — Frontend stack

- Status: **Accepted**, implemented 2026-12-14 (upgrade Phase 1). Proposed
  2026-12-13; the visual direction was approved by the owner the same day.
- Versions checked against the npm registry and the GitHub Advisory Database.

## Context

The previous Next.js frontend was removed for a redesign (upgrade Phase 0).
Its last scheduled `npm audit` runs failed on Next.js advisories against
16.4.2. The replacement needs a public marketing site and an authenticated
professional workspace that talks to the existing FastAPI backend over REST,
with no AWS credentials in the browser.

## Decision (as built)

| Concern | Choice | Version | Why |
| :-- | :-- | :-- | :-- |
| Framework | **Next.js App Router** | 16.5.1 | Static marketing routes and client-heavy app routes in one project; route groups separate them. Past every Next.js advisory listed on 2026-12-13 (latest fix floor 16.4.5, incl. CRITICAL GHSA-673q-mjm6-r5xr). `engines.node >= 20.9.0` |
| UI runtime | React | 19.3.1 | Required by Next 16 |
| Language | TypeScript, `strict` + `noUncheckedIndexedAccess` | **6.0.3** | npm's `latest` is 7.0.2, but `eslint-config-next@16.5.1` declares a peer range of `typescript >=4.8.4 <6.1.0`, so npm refused the install. Not forced: 6.0.3 is the newest supported version. Revisit when the Next toolchain supports 7 |
| Styling | Tailwind CSS v4, tokens in `app/globals.css` `@theme` | 4.3.5 | The default palette is reset (`--color-*: initial`), so only DESIGN.md tokens can compile |
| Primitives | **Radix UI** (`radix-ui`): Dialog, Tooltip, DropdownMenu, Tabs, Select, Toast, Slot | 1.8.4 | Accessible behaviour without a default look; styled in-house |
| Runtime validation | **`zod/mini`**, configured `jitless` in `lib/zod.ts` | 4.6.7 | Validates API response bodies. `jitless` stops Zod probing `new Function`, which the CSP forbids (found by a Lighthouse issue, reproduced, fixed, now caught by the browser suite). The full `zod` entry shipped an 86 KiB-gzip chunk to the status page; `zod/mini` re-exported with `export *` ships 19 KiB. `NEXT_PUBLIC_API_URL` is checked with plain `URL` logic, no schema library. ESLint forbids importing `zod` or `zod/mini` anywhere but `lib/zod.ts` |
| Icons | lucide-react | 1.91.0 | One stroke icon set, 1.5px |
| Fonts | Newsreader, IBM Plex Sans, IBM Plex Mono via `next/font` | — | SIL OFL; self-hosted at build time. Newsreader is loaded **without** its optical-size axis: the axis took the font from 58 KiB to 130 KiB and was the main LCP cost (landing Lighthouse performance 79 → 91) |
| Unit tests | Vitest + React Testing Library + jsdom | 5.1.2 / 16.3.3 / 31.3.0 | |
| Browser tests | Playwright + @axe-core/playwright | 1.66.0 / 4.14.1 | Mocked desktop + mobile projects, plus one real-backend project |
| Format / lint | Prettier, ESLint (next core-web-vitals + typescript) | 3.10.2 / 10.17.0 | |
| Node | 24 for development; CI on 22 and 24 | `^22.22.2 \|\| ^24.15.0 \|\| >=26.0.0` | The intersection of every installed package's `engines.node` (jsdom 31 and w3c-xmlserializer set it); Next.js alone allows 20.9+ |

**Deferred, not installed** (YAGNI; each arrives with the feature that needs it):

- **TanStack Query** — Phase 1 makes three GETs from one panel; a 40-line hook
  with `AbortController` covers it. Add it when Phase 2 introduces several
  related server-state views with caching and invalidation.
- **`motion`** — every transition DESIGN.md permits is a CSS transition on a
  token. Add it only if a choreographed sequence is designed and approved.
- React Flow, charting, video timeline/canvas libraries, Three.js — later
  phases.
- `openapi-typescript` — Phase 2 onwards, per ADR 0003.

## Alternatives

- **Vite + React Router SPA.** Smaller and simpler, but the marketing site
  would ship as client-rendered JavaScript and a second tool would be needed
  for static pages. Rejected narrowly.
- **Astro (marketing) + SPA (app).** Two projects, two pipelines; rejected for
  a single-developer portfolio.
- **shadcn/ui CLI defaults.** Rejected as the visual baseline (the brief
  forbids default component-library styling); its copy-in pattern is kept.
- **TypeScript 7 with `--force`.** Rejected: it would install against a peer
  range the framework's own lint config declares, i.e. an untested combination.

## Consequences

- Node toolchain and `npm audit --omit=dev` (blocking) are back in CI.
- Providers ship JavaScript: Toast and Tooltip providers are mounted only by a
  page that uses them (the status page uses neither).
- Measured 2026-12-14, Lighthouse 12.8.2 mobile, production build, median of 3
  valid runs — applied throttling: landing 94 (LCP 2.26 s), status 93 (LCP
  1.82 s); Lighthouse's default simulation: landing 88 (LCP 3.10 s), status 86
  (LCP 3.60 s). A real throttled trace showed one LCP candidate at first paint
  (1.36 s / 0.95 s); the simulated gap is the estimator's model of
  script-blocked rendering. Initial JS: landing 198 KiB gzip, status 218 KiB,
  of which React DOM + Next.js runtime is ~155 KiB.
- Next.js advisories are frequent; upgrades within 16.x are expected.
- `script-src 'unsafe-inline'` is required while pages are statically rendered;
  a nonce-based CSP is planned for Phase 2 when pages become dynamic.

## Amendment - upgrade Phase 2 (2026-12-14)

- **`@tanstack/react-query` 5.108.7** (MIT, owner decision D5) for server state:
  project lists with cursor pages, details, counts and mutation-driven
  refreshes. Keys are scoped by account and cleared on sign-out or account
  change (`frontend/features/session/session.tsx`). No Zustand.
- **Nonce-based CSP** replaced `script-src 'unsafe-inline'` (owner decision D4):
  `proxy.ts` + `lib/security/csp.ts`; every page now renders per request. The
  "`'unsafe-inline'` is required" consequence above no longer holds.
- No openapi-typescript (see ADR 0003 amendment).
- Measurements after the change: `docs/architecture/PERFORMANCE.md`.
