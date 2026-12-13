# Frontend migration record

**Status:** the previous Next.js frontend was **intentionally removed on
2026-12-13** (upgrade Phase 0) to make way for a complete redesign. No
replacement exists yet. This document keeps what the old frontend knew about
the backend, so the new one does not have to rediscover it.

- **Recovery reference:** the last commit containing the old frontend is
  `9b99f6af5f3b7b1fb0607e269daf62358acadb34`. Restore any file with
  `git show 9b99f6a:frontend/<path>` — Git history is the archive; no copy is
  kept in the working tree.
- **Authority:** the backend is the contract. Everything here was read from the
  removed `frontend/app/lib/api.ts`, `jobs.ts`, `remediation.ts`,
  `context/AuthContext.tsx`, its 391 Vitest tests and 52 Playwright tests, all
  of which were themselves written against `backend/app.py`,
  `backend/auth.py`, `backend/remediation_routes.py`, `backend/job_state.py`
  and `backend/remediation_state.py`. **If this file and the backend disagree,
  the backend wins** — re-read the route before building against it.

---

## 1. What was removed

| Area | Removed |
| :-- | :-- |
| Stack | Next.js 16.4.2, React 19.2.3, TypeScript 5.9.3 (strict), Tailwind CSS v4, Framer Motion, lucide-react, clsx, tailwind-merge |
| Routes | `/`, `/login`, `/_not-found`. The shell at `/` switched views in client state (Dashboard, Your Videos, Audit detail, Compliance Log, Infrastructure, Account) — no view was deep-linkable |
| Components | `HUDView` (upload + live audit + bounding-box overlay), `ProjectDetailView` (audit detail), `RemediationPanel`, `ViolationList`, `ClientPortal`, `AgentsView` (worker health), `LogsView` (compliance log), `ui/Feedback` |
| Libraries | `lib/api.ts` (the only API client), `lib/jobs.ts` (status + verdict wording), `lib/remediation.ts` (remediation wording), `lib/utils.ts` (`cn()`), `context/AuthContext.tsx` |
| Tests | 391 Vitest tests in 18 files; 52 Playwright tests in 5 journeys (`e2e/`) with fixtures in `e2e/fixtures/api.ts` |
| Config | `package.json`, `package-lock.json`, `next.config.ts`, `tsconfig.json`, `eslint.config.mjs`, `postcss.config.mjs`, `vitest.config.mts`, `vitest.setup.ts`, `playwright.config.ts`, `amplify.yml` (AWS Amplify build spec — the only frontend deployment definition), `AGENTS.md`, `.gitignore`, `public/` (five 0-byte create-next-app SVGs), `favicon.ico` |
| CI | The `frontend` (Node 20/24) and `e2e` (Playwright) jobs in `ci.yml`; the `javascript-dependencies` job in `security.yml` |

It was removed for a redesign, not because it was broken: on HEAD `9b99f6a` its
CI legs were green. The scheduled `npm audit --omit=dev` gate had, however,
started failing from 2026-11-23 on new Next.js advisories against `next`
16.4.2 (e.g. GHSA-pc58-hwjq-p385, GHSA-rhh4-g77r-r9qj) — the replacement must
start from a patched framework release.

---

## 2. API contract the frontend consumed

All JSON. Every data route requires `Authorization: Bearer <token>`. Errors
are `{"detail": "<safe message>"}`; a 429 carries `Retry-After` (seconds).

| Route | Response (fields the UI used) | Notes |
| :-- | :-- | :-- |
| `POST /auth/signup` / `POST /auth/login` | `{access_token, token_type, role}` | Body is `{username, password}` only. **Never send a role** — the server ignores it and signup always creates `client`. |
| `GET /auth/me` | `{username, role}` | The only trustworthy source of identity and role. |
| `POST /upload-reel` | `{video_id, video_url, filename, original_filename, size_bytes, status, message}` | Multipart field `file`. Do **not** set `Content-Type` (the browser sets the boundary). Stores only; does not start analysis. |
| `POST /analyze/{id}` | `{video_id, status, job}` | Accepted = durably queued, not finished. |
| `POST /analyze/{id}/retry` | `{video_id, status, job}` | Only for a terminal job with attempts left. |
| `GET /jobs/{id}` | `Job` (below) | **Authoritative for progress.** |
| `GET /violations/{id}?cursor=&limit=` | `{video_id, detections[], frame_count, audited_frames, failed_frames, next_cursor, has_more, job}` | Paginated; the old client walked up to 20 pages. `frame_count` is per page — `job.frames_extracted` is the total. |
| `GET /submissions` | `{submissions: [{id, filename, original_filename, title, status, created_at, size_bytes, url}]}` | Caller's own only; capped at 100. `status` may be legacy upper-case. `url` carries a media token. |
| `GET /uploads/{file}?access_token=…` | video bytes | Scoped, short-lived media token — a `<video>` element cannot send a header. |
| `GET /health/worker` | `{status, execution_mode, counts, active, abandoned, note}` | Answers **503 with a useful body** when degraded; inferred from the queue, does not contact the worker. |
| `GET /remediations/capabilities` | `RemediationCapabilities` | Read **before** rendering any remediation control. |
| `GET /remediations?video_id=` | `{remediations: [...]}` | |
| `POST /remediations` | `Remediation` | Body `{video_id, frame_number, detection_index}`. Idempotent per finding (returns the open record, 200). |
| `GET /remediations/{id}` | `Remediation` | |
| `POST /remediations/{id}/approve\|reject\|cancel` | `Remediation` | Body `{note}`. No identity sent — the approver is the token's subject. 409 = state changed underneath you. |
| `POST /remediations/{id}/asset` | `Remediation` | Multipart `file`, PNG/JPEG, ≤ `max_asset_bytes`. The server sniffs bytes; name and declared type are ignored. |
| `POST /remediations/{id}/execute` | `Remediation` | From `asset_ready`: durably queues the build; idempotent. From `approved` with no asset: **503**, record stays `approved`. |
| `GET /remediations/{id}/status` | `Remediation` + `output_analysis: Job \| null` | Polling this also lets the server record a verdict. |
| `GET /remediations/{id}/output` | `{remediation_id, output_video_id, playback_url, duration_seconds, has_audio, size_bytes}` | 404 until an output exists. `playback_url` carries a token. |

Not consumed, deliberately: `POST /execute` (returns placeholder text from an
unimplemented orchestrator — CLAUDE.md §9 q7; **do not wire a control to it**),
`/projects/*`, `/status`.

**`Job`:** `video_id, state, stage, is_terminal, is_active, attempt,
max_attempts, recovered_count, frames_extracted, frames_audited,
frames_failed, detections_recorded, error_summary, model_id,
pipeline_version, original_filename, size_bytes, created_at, updated_at,
completed_at`.

**`Detection`** (all optional — model output is untrusted): `category,
description, confidence, bounding_box [ymin, xmin, ymax, xmax] normalised
0–1000, risk_level, timestamp (s), frame_number, detection_index`. A finding is
addressed by `(video_id, frame_number, detection_index)`; list position in the
flattened `/violations` array is **not** the detection index.

**`Remediation`:** see `docs/REMEDIATION.md` and `remediation_repo.view`. Key
fields: `state, stage, is_terminal, is_active, is_compliance_claim,
source_video_modified, finding, proposal (may be null!), has_asset,
output_video_id, has_output, reconstruction, verification, attempt,
max_attempts, error_summary`.

---

## 3. Rules the old UI enforced (carry these forward)

### Status and verdicts
- **Only `job.state === "completed"` means finished** (analysis done *and*
  persisted). An empty detections list means "no violations found" **only**
  in that state; otherwise it means *unknown*.
- Verdict precedence: no job → `unknown`; `failed` → failed; not completed →
  `pending`; completed → use `job.detections_recorded` (server total) over the
  client's paged count, so a partial fetch cannot read as clean.
- Unrecognised or legacy state strings (e.g. `"UPLOADED"`) are lower-cased; an
  unknown value reads as `uploaded`, the state that claims the least.
- Report the backend's named `stage` and real frame counts — **never a
  percentage** (the total is unknown until extraction ends).
- Labels used: Not analyzed / Queued / Extracting / Analyzing / Analyzed /
  Failed; verdicts: No violations found / Violations found / Analysis failed /
  Analysis incomplete / Status unavailable.

### Findings
- A missing `confidence` renders "Not reported", never `0%`. Values > 1 were
  treated as percentages.
- `risk_level` High/Medium/Low sorts first; anything else is shown verbatim,
  never mapped to a severity it may not mean.
- Skip (don't render) a detection whose box is not four finite numbers.
- Overlays are percentages of the player box — only correct when the video
  fills it.

### Remediation wording (load-bearing)
| State | Label |
| :-- | :-- |
| `proposed` | Awaiting your review |
| `approved` | Approved, awaiting a replacement image |
| `processing` | Generating *(unreachable: no provider)* |
| `asset_ready` | Image ready, video unchanged |
| `reconstructing` | Building a new video, original unchanged |
| `applied` | New video built, not yet checked |
| `verifying` | Checking the new video |
| `verified` | Checked: the finding is gone |
| `verification_failed` | Checked: the finding is still there |
| `rejected` / `cancelled` / `superseded` / `failed` | as named |

- "Compliant" is claimed **only** when the server's `is_compliance_claim` is
  `true`; never derived from the state string; absent = no.
- Keep `target_resolved`, `policy_passed` and `other_findings` as three separate
  facts; `null` = no verdict, not `false`. `pending`/`inconclusive` are neither
  pass nor fail.
- Never use the words "seamless" or "inpaint" — the method is a
  `scaled_overlay` with hard edges.
- Always state that the original upload is unchanged.
- Controls: approve/reject only in `proposed`; cancel up to `asset_ready`;
  asset upload only in `approved` with no asset **and** when
  `asset_upload_supported` / `reconstruction_available`; build only in
  `asset_ready`; retry only for `failed` with `attempt < max_attempts`
  (never for `verification_failed`); no generate control while
  `generation_available` is false — show `generation_unavailable_reason`.
- No player and no download link until `has_output` and the output URL
  resolves. No bulk approve.

### Auth and session
- Token in `localStorage` (`novaflow_token`, user cache `novaflow_user`) —
  storage access wrapped in try/catch (private browsing).
- On load: no token → `/login`. Token present → `GET /auth/me`. **401** clears
  token *and* cached user and redirects; **any other failure** (network, 5xx)
  keeps the cached session rather than signing the user out.
- The server's role overrides a tampered cached role; an unknown role narrows
  to `client`. Role-based navigation is **presentation only**.
- Sign-out clears memory first, then storage, then redirects. It does **not**
  revoke the token server-side; say so.

### Requests and errors
- One request helper; never log a URL (playback URLs carry tokens).
- Show the backend's `detail`; 401 → "Your session has expired. Please sign in
  again."; transport `TypeError` → "Could not reach the server…"; never render
  `String(err)` or a stack.
- 404 and 403 both mean "not found or not yours".
- 429 → report the `Retry-After` wait, not "wrong password". (The backend
  exposes `Retry-After` through CORS for this; a Playwright journey found it.)
- **Never auto-retry an upload, an analysis start, or an asset upload** —
  duplicates storage and re-bills Bedrock per frame. Retry is explicit.
- Polling is scheduled only after the previous request settles; stops on a
  terminal state, on 401/403/404, and on unmount; slows down on 429. Abort
  in-flight requests on unmount.
- Client-side upload validation mirrors `MAX_UPLOAD_BYTES` (100 MiB) and
  `ALLOWED_VIDEO_EXTENSIONS` (`mp4,mov,avi,webm,mkv`) as a courtesy only; the
  server's rejection message is shown verbatim.

### Accessibility conventions
- Errors are `role="alert"`; loading placeholders are labelled and
  `aria-busy`; progress is announced politely; every status badge carries a
  word (colour is never the only signal); file inputs are labelled.
- Every data view has four states: loading, empty, error (with a safe retry),
  loaded. "Nothing yet", "something went wrong" and "not built" are distinct.
- No autoplay of user video.

---

## 4. User journeys and acceptance criteria (from the removed tests)

These were the behaviours the 52 Playwright and 391 unit tests asserted. The
new frontend should re-establish them with its own tests.

**Login** — empty fields send no request; a rejection shows the server's
message in an alert and creates no session; the message does not reveal which
field was wrong; the password never appears in the DOM; a throttled login
reports the wait; an unreachable backend never signs in; a double-click sends
one request; the submit is disabled in flight; sign-up offers no role
selector; a client gets client navigation.

**Protected access** — a signed-out visit renders no private data; an expired
token is discarded (token *and* user cache); a server outage keeps the
session; the server's role beats a tampered cache; sign-out clears the session
and back-navigation cannot restore it.

**Compliance workflow** — empty list says so; a failed list shows an error
with retry; "no matches" differs from "no videos"; a completed audit with
findings reports and lists them; **only** a completed audit with zero
recorded findings is called clean; running, failed, partially-fetched and
unrecognised-state audits are never clean; a malformed violations payload does
not crash the view; a client sees their videos without the agent dashboard.

**Live audit (dashboard)** — poll only once queued; stop on terminal, failure,
unmount; never overlap requests; show the stage and real counts; load results
only after `completed`; show the attempt number on retries; offer retry only
for `failed` with attempts left; 401/403/404 stop polling without claiming a
result; 429 slows down.

**Remediation** — see the control and wording rules in §3; also: a stale
proposal shows as superseded with no actions; a rejected proposal offers no
path forward; a proposal with `proposal: null` still renders (this blanked the
whole view once, found by Playwright); every non-`proposed` state is marked as
not a compliance sign-off; an automatically restarted run (`recovered_count`)
is reported, not hidden.

**Fabrication regressions** — the removed views had once shown invented data
(agent clusters and latency metrics, physical-security "incidents", an
unconditional "AUDIT PASSED" card, "VERIFIED" badges keyed to non-existent
statuses, a fake account profile, a sample MDN video as the user's footage,
security-theatre footers, a role selector). None of these may return in any
form. Capabilities that do not exist (brand rules / custom instructions,
account management, per-worker telemetry, image generation, reconstruction
without FFmpeg) are stated as unavailable, not simulated.

---

## 5. Integration requirements for the replacement

- **CORS:** the backend allows `CORS_ALLOWED_ORIGINS` (default
  `http://localhost:3000`; `*` rejected) and exposes `Retry-After`. Set the new
  frontend's origin there.
- **Public build-time config:** the old client read `NEXT_PUBLIC_API_URL`
  (default `http://localhost:8000`), `NEXT_PUBLIC_MAX_UPLOAD_BYTES`, and
  `NEXT_PUBLIC_ALLOWED_VIDEO_EXTENSIONS`. These were removed from
  `.env.example` with the frontend; re-add whichever the new client actually
  reads. Anything compiled into a browser bundle is public — never a secret.
- **Deployment:** `frontend/amplify.yml` was the only deployment definition in
  the repository (AWS Amplify, frontend only). The backend still has none
  (CLAUDE.md §9 q9).
- **Known gaps the old UI had and the new one should close:** views were not
  URL-addressable, the audit detail view did not poll, search was client-side
  over ≤100 records, and the compliance log showed no per-row verdict (the
  `/submissions` payload lacks the detection count — a backend change if
  wanted).
