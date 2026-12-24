# NovaFlow frontend

The public site, accounts and the project workspace for NovaFlow. Built in
upgrade Phase 1 (foundation) and Phase 2 (accounts, sessions, projects) to the
approved **Redline + dark viewer** direction.

**Before changing anything visual, read the root [`DESIGN.md`](../DESIGN.md).**
It is the authoritative visual specification; `app/globals.css` implements its
tokens and nothing else may introduce a colour, size or duration.

## What exists (Phase 3)

| Route                                                    | What it is                                                                                                         | Data                                                                             |
| :------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------- |
| `/`                                                      | Marketing landing page with Sign in / Get started                                                                  | Static content. The viewer frame is **illustrative** and labelled so             |
| `/sign-in`, `/sign-up`                                   | Authentication (editorial split layout)                                                                            | Real accounts, server-side sessions                                              |
| `/recover`                                               | New password from a single-use link the operator issued                                                            | `POST /auth/recover`                                                             |
| `/dashboard`                                             | Greeting, real project counts, recent projects                                                                     | `/auth/session`, `/projects/summary`, `/projects`                                |
| `/projects`                                              | Search, Active / Archived tabs, sort, cursor pages, row actions                                                    | `/projects` (state kept in the URL)                                              |
| `/projects/[id]`, `.../settings`                         | Project overview; edit, archive, restore                                                                           | `/projects/{id}` and mutations with revision checks                              |
| `/projects/[id]/videos/[videoId]`                        | Video workspace: player, evidence timeline, findings, rule outcomes, review workflow, corrections and verification | `/videos/*`, `/workflows/*`, `/remediations/*` (polls only while work is active) |
| `/projects/[id]/knowledge`, `.../knowledge/[documentId]` | Guideline documents: upload, indexing state, cited search, reader with suggested rules                             | `/projects/{id}/documents/*`                                                     |
| `/projects/[id]/reports`, `.../reports/[reportId]`       | Analytics by UTC day; immutable report snapshots, CSV, print to PDF                                                | `/projects/{id}/reports`, `/projects/{id}/analytics`                             |
| `/policies`, `/policies/[id]`                            | Brand policies: rule editor, live validation, publish, versions                                                    | `/policies/*`                                                                    |
| `/evaluation`                                            | Recorded evaluation runs with honest metrics (read only)                                                           | `/evaluations`                                                                   |
| `/account`                                               | Name, sign-in email (read-only), password, sessions                                                                | `/auth/me` and account mutations                                                 |
| `/status`                                                | System status (public)                                                                                             | **Live** from the backend's `/health/live`, `/health/ready`, `/health/worker`    |
| `/dev/components`                                        | Design-system showcase                                                                                             | Development only - a production build serves 404                                 |

Videos, brand policies, knowledge base, remediation and reports are shown with
their phase and are not links: they are not built.

### Upgrade Phase 3 additions

- **Project video library** (`/projects/[id]`): real records with the first
  analysed frame as a thumbnail (or "No preview yet"), status, duration, size.
- **Upload panel**: drag and drop or an ordinary file input, local preview,
  real byte progress (XMLHttpRequest upload events) and cancel, "Upload and
  analyze" / "Upload only", a plain statement that uploads cannot resume.
- **Video workspace** (`/projects/[id]/videos/[videoId]`): authorized playback
  on the dark viewer, measured processing stages and frame counts (polling
  2 s, then 5 s, stopping at a terminal state), cancel and retry, findings with
  category and severity filters, timestamp seek, finding markers, the exact
  analysed frame with its region placed over the letterboxed content, honest
  no-findings / failed / cancelled / interrupted states, and a "Test provider -
  not Amazon Nova" label wherever scripted findings appear.
- **Earlier uploads** on the dashboard: videos from before projects held
  videos, each movable into a project once.

Configuration: `NEXT_PUBLIC_UPLOAD_ORIGIN` - the exact storage origin the
presigned POST goes to (Moto locally). It is the only non-API origin in the
CSP `connect-src`; unset means uploads are blocked and the panel says so.

## Stack

Next.js 16.5.1 (App Router) · React 19.3 · TypeScript 6.0.3 (`strict`) ·
Tailwind CSS 4.3 · Radix UI primitives · zod/mini · TanStack Query 5 ·
lucide-react · Vitest + Testing Library · Playwright + axe. Decisions and
versions: ADR 0002. Not installed: Zustand, `motion`, charting libraries.

## Prerequisites

- Node.js `^22.22.2 || ^24.15.0 || >=26.0.0` and npm. **Node 24 is recommended**
  (the development version); CI tests 22 and 24. Node 20 is not supported: the
  test toolchain (jsdom, undici, Vitest) requires Node 22 or later.
- The NovaFlow backend on `http://localhost:8000` with a MongoDB behind it (root
  README, "Local walkthrough"). Without it the status page says "Backend
  unreachable" and signed-in pages say the session could not be checked.

## Run it (Windows PowerShell)

```powershell
cd frontend
npm ci                       # exact versions from package-lock.json
$env:NEXT_PUBLIC_API_URL = "http://localhost:8000"
npm run build
npm run start                # production server on http://localhost:3000
# or: npm run dev            # development server (CSP allows eval there only)
```

`NEXT_PUBLIC_API_URL` defaults to `http://localhost:8000` in development. It is
**required** for `npm run build` **and** `npm run start`, must be an http(s)
origin with no path, and is compiled in (rebuild after changing it). It is
public - never put a secret in a `NEXT_PUBLIC_*` variable.

Use **`localhost`** for both the frontend and the API. `127.0.0.1` is a
different site, so the `SameSite=Strict` session cookie would not be sent.
The backend allows `http://localhost:3000` by default (`CORS_ALLOWED_ORIGINS`).

## Check it

| Command                              | What it runs                                                                                                                                                                                                                 |
| :----------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `npm run lint`                       | ESLint (Next core-web-vitals + TypeScript rules; `any`, `@ts-ignore`, `alert`, and importing `zod`/`zod/mini` outside `lib/zod.ts` are errors)                                                                               |
| `npm run format:check`               | Prettier (`lib/api/schema.d.ts` is generated and excluded)                                                                                                                                                                   |
| `npm run typecheck`                  | `tsc --noEmit`, including the Zod-vs-generated-type drift checks                                                                                                                                                             |
| `npm test` / `npm run test:coverage` | Vitest: 260 unit and component tests (fetch is stubbed; no server is reached)                                                                                                                                                |
| `npm run test:e2e`                   | Playwright, **backend mocked**, desktop 1440×900 and mobile 390×844, against a production build                                                                                                                              |
| `npm run test:e2e:integration`       | Playwright against the **real** backend: 40 journeys (accounts, CSRF, pipeline, policies, knowledge, workflows, corrections, evaluation, reports, an every-page quality sweep). Fails - does not skip - if a backend is down |

First run of the browser tests: `npx playwright install chromium`. The
integration suite needs the API on :8000 and a second API on :8001 whose
MongoDB is unreachable - exact commands in the root README.

The browser suites fail on any console error, any Content-Security-Policy
violation and any axe (WCAG 2.2 A/AA) violation.

## Structure

```
proxy.ts             per-request CSP nonce (lib/security/csp.ts)
app/                 (marketing)/, (auth)/sign-in|sign-up, (application)/status,
                     (application)/(workspace)/dashboard|projects|account
                     (guarded), dev/components, error and 404 boundaries
components/ui/       design-system primitives (Radix behaviour, our styling)
components/layout/   application shell, navigation, breadcrumbs
features/session/    TanStack Query + session provider, guard, account menu
features/auth/       sign-in / sign-up forms, password field
features/projects/   list, detail, settings, dialogs, query hooks
features/dashboard/  features/account/  features/system-status/
lib/api/             client (credentials, CSRF, typed errors, zod-validated
                     responses), auth.ts, projects.ts, generated schema.d.ts
lib/navigation/      safe post-sign-in redirects
lib/zod.ts           the only Zod import: zod/mini, jitless (CSP-safe, small bundle)
test-utils/          unit-test harness (providers + fake API)
e2e/                 Playwright; e2e/integration/ is the real-backend suite
```

## Rules that bind this code

- **Real data only.** No fabricated statistics, activity, findings or health.
  Illustrative content is labelled where it appears (DESIGN.md §9).
- **Account data is cached per account** (`userKey`) and cleared on sign-out
  and account change. Never cache it under a key without the account id.
- **Credentials never touch storage.** The session is an HttpOnly cookie; the
  CSRF token lives in memory (`lib/api/csrf.ts`). Nothing goes in URLs.
- **Mutations are never retried automatically**; reads retry only on transient
  failures. A lifecycle change is never shown before the server confirms it.
- **No request URL in any message or log** - media URLs carry tokens.
- **Status never by colour alone**; every state has a word.
- **Responsive visibility goes on a wrapper**, not on a `Button` or `Badge`:
  their own `inline-flex` beats `hidden` (this bug shipped twice and was caught
  by the overflow tests).
- **A dialog opened from code returns focus** through `returnFocus`.

## Security

`docs/security/FRONTEND_SECURITY.md` and `docs/security/AUTHENTICATION.md`. In
short: a per-request nonce CSP with `'strict-dynamic'` (no `'unsafe-inline'`
for scripts; inline styles are the one documented exception), `connect-src`
limited to the backend, `frame-ancestors 'none'`, `object-src 'none'`,
`X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy:
strict-origin-when-cross-origin`, a restrictive `Permissions-Policy`, HSTS in
production. Fonts are self-hosted at build time.
