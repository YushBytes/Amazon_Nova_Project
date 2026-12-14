# NovaFlow frontend

The public site and the application shell for NovaFlow. Built in upgrade
Phase 1 to the approved **Redline + dark viewer** direction.

**Before changing anything visual, read the root [`DESIGN.md`](../DESIGN.md).**
It is the authoritative visual specification; `app/globals.css` implements its
tokens and nothing else may introduce a colour, size or duration.

## What exists (Phase 1)

| Route             | What it is                        | Data                                                                          |
| :---------------- | :-------------------------------- | :---------------------------------------------------------------------------- |
| `/`               | Marketing landing page            | Static. The viewer frame is **illustrative** and labelled so                  |
| `/status`         | Application shell + system status | **Live** from the backend's `/health/live`, `/health/ready`, `/health/worker` |
| `/dev/components` | Design-system showcase            | Development only — a production build serves 404                              |

Everything else in the navigation (projects, videos, policies, …) is shown as
"Phase N" and is not a link: those areas are not built.

## Stack

Next.js 16.5.1 (App Router) · React 19.3 · TypeScript 6.0.3 (`strict`) ·
Tailwind CSS 4.3 · Radix UI primitives · zod · lucide-react · Vitest + Testing
Library · Playwright + axe. Decisions and versions: ADR 0002.
Deliberately **not** installed yet: TanStack Query, `motion`, charting or
canvas libraries — each arrives with the phase that needs it.

## Prerequisites

- Node.js `^22.22.2 || ^24.15.0 || >=26.0.0` and npm. **Node 24 is recommended**
  (the development version); CI tests 22 and 24. Node 20 is not supported: the
  test toolchain (jsdom, undici, Vitest) requires Node 22 or later.
- For live data on `/status`: the NovaFlow backend running locally (see the
  root README). Without it the page shows "Backend unreachable", truthfully.

## Run it (Windows PowerShell)

```powershell
cd frontend
npm ci                       # exact versions from package-lock.json
Copy-Item .env.example .env.local   # optional in development
npm run dev                  # http://localhost:3000
```

`NEXT_PUBLIC_API_URL` defaults to `http://localhost:8000` in development. It is
**required** for `npm run build` **and** `npm run start` (production), and must
be an http(s) origin with no path. It is public — never put a secret in a
`NEXT_PUBLIC_*` variable.

```powershell
$env:NEXT_PUBLIC_API_URL = "http://localhost:8000"
npm run build
npm run start                # production server on :3000
```

The backend allows `http://localhost:3000` by default (`CORS_ALLOWED_ORIGINS`).
Use port 3000, or add your origin there.

## Check it

| Command                              | What it runs                                                                                                                                                   |
| :----------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `npm run lint`                       | ESLint (Next core-web-vitals + TypeScript rules; `any`, `@ts-ignore`, `alert`, and importing `zod`/`zod/mini` outside `lib/zod.ts` are errors)                 |
| `npm run format:check`               | Prettier                                                                                                                                                       |
| `npm run typecheck`                  | `tsc --noEmit`                                                                                                                                                 |
| `npm test` / `npm run test:coverage` | Vitest unit and component tests (fetch is stubbed; no server is reached)                                                                                       |
| `npm run test:e2e`                   | Playwright, **backend mocked**, desktop 1440×900 and mobile 390×844, against a production build                                                                |
| `npm run test:e2e:integration`       | Playwright against the **real** backend at `http://localhost:8000` (start it first, with a disposable MongoDB). Fails — does not skip — if the backend is down |

First run of the browser tests: `npx playwright install chromium`.

The browser suites fail on any console error, any Content-Security-Policy
violation and any axe (WCAG 2.2 A/AA) violation.

## Structure

```
app/                 routes: (marketing)/, (application)/status, dev/components,
                     layout (fonts, skip link), error and 404 boundaries
components/ui/       design-system primitives (Radix behaviour, our styling)
components/layout/   application shell, navigation, breadcrumbs
components/marketing/landing-page sections
features/system-status/   health interpretation (pure), data hook, panel
lib/api/             GET-only client: timeout, cancellation, typed errors,
                     zod-validated responses; health endpoint contracts
lib/config/env.ts    NEXT_PUBLIC_API_URL validation (shared with next.config.ts)
lib/zod.ts           the only Zod import: zod/mini, jitless (CSP-safe, small bundle)
e2e/                 Playwright suites; e2e/integration/ is the real-backend one
```

## Rules that bind this code

- **Real data only.** No fabricated statistics, activity, findings or health.
  Illustrative content is labelled where it appears (DESIGN.md §9).
- **No request URL in any message or log** — future media URLs carry tokens.
- **GET is the only request type in Phase 1**; retry is always an explicit
  user action, never automatic for anything non-idempotent.
- **Status never by colour alone**; every state has a word.
- **Responsive visibility goes on a wrapper**, not on a `Button`: its own
  `inline-flex` beats `hidden` (this bug shipped once and was caught by the
  overflow test).

## Security

Every response carries a Content-Security-Policy (`default-src 'self'`,
`connect-src` limited to the backend origin, `frame-ancestors 'none'`,
`object-src 'none'`), `X-Frame-Options: DENY`, `nosniff`,
`Referrer-Policy: strict-origin-when-cross-origin`, a restrictive
`Permissions-Policy`, and HSTS in production. Known limit: `script-src` allows
`'unsafe-inline'` because statically rendered App Router pages inline their
bootstrap scripts; moving to a per-request nonce is planned when pages become
dynamic (Phase 2). Fonts are self-hosted at build time — the browser never
contacts Google.
