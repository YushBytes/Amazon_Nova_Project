# Upgrade phase ledger

The verified status of each upgrade phase (`PROMPTS.md`, phases 0-13). A phase
is **accepted** only when the owner says so; this file never anticipates that.
Evidence labels follow CLAUDE.md §11.6.

| Phase | Status | Accepted commit | Evidence |
| :-- | :-- | :-- | :-- |
| 0 Repository cleanup | Accepted | `9b99f6a` (recovery ref) | CLAUDE.md §11.0 |
| 1 Frontend foundation | Accepted | - | CLAUDE.md §11, CI on GitHub |
| 2 Accounts, sessions, projects | Accepted | `2a4712f` | All nine hosted jobs green: CI run 50290027995, Security run 50290027994 |
| 3 Core video pipeline | **In progress** - Checkpoint A approved (M1-M9 + safeguards, 2026-12-18); implementation complete locally; Checkpoint B pending; not committed | - | Local evidence below |
| 4-13 | Not started | - | `PROMPTS.md` |

## Phase 3 - current evidence (local, 2026-12-19, after the Checkpoint B review)

Review items and their resolutions: `docs/DEVELOPMENT_STATE.md`.

- Backend: 1426 passed, 0 skipped, 1 known warning, with a disposable mongo:7,
  real FFmpeg and `NOVAFLOW_REQUIRE_INTEGRATION=1`; 93% statement+branch
  coverage (1338 on 2026-12-18 before the review added coverage and fixes). Includes real worker
  processes killed and recovered, and the account cap raced across separate
  processes.
- Frontend: 205 unit tests (86.26% statements, 80.47% branches); lint, format, typecheck and build on Node 22
  (Linux) and 24 (Windows); mocked browser 56 passed + 2 documented skips;
  real-backend browser 32 passed (24 Phase 2 + 8 Phase 3 journeys).
- Audits: pip-audit (runtime and dev locks) and npm audit (all and
  production) report no known vulnerabilities; gitleaks clean (working tree
  and 37 commits); actionlint clean.
- Labels: integration-tested locally (MongoDB, FFmpeg, worker processes, Moto
  S3 stand-in); inference **mock-tested only** (fixture provider, SDK-validated
  request shape). **Not live-service verified**: no AWS or Bedrock call has been
  made. Cloud plan: `docs/operations/CLOUD_VALIDATION_PLAN.md` (not authorized).

## Outstanding blockers (all phases)

- Owner: rotate any environment's historical `JWT_SECRET_KEY`; revoke the
  exposed 21st.dev key (blocks production deployment).
- Phase 3 full cloud-operational acceptance needs an authorized real S3 +
  Bedrock run.
- Manual screen-reader, Windows High Contrast, real zoom and text-spacing
  checks remain undone.
