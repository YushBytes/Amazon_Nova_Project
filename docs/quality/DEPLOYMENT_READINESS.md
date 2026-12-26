# Deployment readiness

## Where things stand (2026-12-26, after the final acceptance check)

| Level | Verdict | Evidence, or what is missing |
| :-- | :-- | :-- |
| Engineering complete | **Yes**, for the local product | No known defect blocks normal use. Limits are listed in the [README](../../README.md#limitations) |
| Locally verified | **Yes** | Test suites, a real-model journey and the recording ([report](PRODUCT_QUALITY_REPORT.md)) |
| Docker deployment verified | **Yes**, on this laptop | Production-mode stack: 79 settings checked, none refused; API audit 52/52; proxy probe 28/28; a killed worker recovered; backup and restore of data and media |
| Static portfolio | **Published 2026-12-26**: <https://yushbytes.github.io/Amazon_Nova_Project/> | GitHub Pages, HTTPS, no backend. Checked live at three sizes: files match the commit, both videos and captions play, "Try me" works, no axe violation |
| Controlled remote demo ready to authorize | **Yes**, invited people only | Invitations, time limit and automatic stop work locally; `cloudflared` 2026.12.2 is installed. The tunnel itself has never been opened, so its access check is unproven |
| Unrestricted public production ready | **No** | No always-on host (no permanent free one has been verified), no verified email, no abuse controls, no account deletion, no independent security review |
| Application publicly deployed | **No** | Only the static page is online. The API, worker, database, storage and AI model run nowhere but on the owner's computer |

Next step and commands: [DEPLOYMENT_RUNBOOK.md](../operations/DEPLOYMENT_RUNBOOK.md).

A demo runs on one laptop with one worker: one video at a time, minutes per
video, and it is offline whenever the laptop sleeps. **The owner's own data has
never been backed up**; do that first ([how](../operations/OPERATIONS.md#back-up)).

## Owner checklist

Only the owner can do these. Credentials are answered and the page is approved; nothing else is confirmed.

| Before | Do |
| :-- | :-- |
| Anything public | Credentials answered 2026-12-26: signing key replaced; 21st.dev key still active by owner decision, an open risk to that account; revoking it is recommended ([record](../security/AUTHENTICATION.md)) |
| ~~Publishing the page~~ | Approved and published 2026-12-26 |
| Relying on data in the app | Make a first backup; none exists yet. It holds personal data, so use an encrypted disk ([how](../operations/OPERATIONS.md)) |
| The v1.0.0 release | Approve the licence, the new name and the tag ([steps](../LICENSING_AND_VERSIONING.md#release-steps-after-approval)) |
| A live demo | Choose who is invited; authorize that one session |
| Saying "accessible" | The 15-minute screen reader and High Contrast check ([list](../ACCESSIBILITY_CHECKS.md#owner-checklist-15-minutes)) |
| Calling it open source | Adopt a licence. Apache-2.0 is recommended and drafted ([why](../LICENSING_AND_VERSIONING.md)) |
| Any AWS or Amazon Nova use | Approve a plan and a spending limit, now $0 ([plan](../operations/CLOUD_VALIDATION_PLAN.md)) |

---

# Quality audit, 2026-12-22 (history)

## Clean-install evidence

Fresh `git clone` from GitHub at `646e1d3` into an isolated folder, with
a new virtual environment, a new `node_modules` and new secrets:

| Step | Result |
| :-- | :-- |
| `uv pip sync backend/requirements-dev.lock` (hash-locked), Python 3.11 | exit 0 |
| Backend suite, `NOVAFLOW_REQUIRE_INTEGRATION=1` + disposable MongoDB | **1,780 passed, 0 skipped**, 8 deselected (real-model tests, run separately) |
| `npm ci`, lint, typecheck | exit 0 |
| `format:check` | **failed: 171 files**, CRLF on a default Windows clone. Fixed by D-012, then exit 0 |
| Vitest | 274 passed |
| `npm run build` | exit 0 |
| `init_local_env.py` + `docker compose -p novaflowclean up --build` | all six services healthy |
| `scripts/compose_smoke.py` on that stack | PASS (kill and recover, persistence across a full restart, media reads, real local model) |
| `scripts/audit_api.py` on that stack | 52/52 |

The clone stack's own volumes were removed afterwards. The main stack's
volumes were untouched, and its existing account, project and result were
verified intact.

**Honest caveat:** the image build reused Docker's layer cache. Layers are
keyed by file content, so any missing tracked file would still have failed
the build; but a cold, network-only build was not timed.

## Verdicts

| Target | Verdict | Why |
| :-- | :-- | :-- |
| **Locally runnable** | **PASS** | Clean clone -> tests, build and stack all pass, documented in README and `docs/operations/DEPLOYMENT.md` §1 |
| **Docker reproducible** | **PASS** (local Compose) | Fresh clone, fresh secrets, own volumes -> smoke and probe pass. Images are not published, and the Dockerfile has never run on a server |
| **Controlled remote demo** | **CONDITIONAL** | Feasible as a screen-shared or recorded walkthrough of the local stack today. Exposing the stack itself is not supported: it runs `NOVAFLOW_ENV=development` with local-only defaults (SeaweedFS, loopback ports), and any exposure needs production configuration plus TLS. Owner approval required |
| **Public production** | **FAIL (blocked)** | Credential rotation/revocation unconfirmed; no deployment target chosen (§9 q9); Amazon Nova never run live; no IAM, bucket policy or TLS tested; no licence adopted; manual assistive-technology checks not done |
| **Continuous zero-cost hosting** | **FAIL (not viable)** | The product's AI needs a 4B vision model (about 3.4 GB, CPU minutes per video) plus MongoDB, object storage, FFmpeg and a long-running worker. No free tier runs that continuously. The UI alone could be hosted free, but without the backend it would be a fabricated demo, which project rules forbid |

**Exact, ordered public-deployment blockers** (updated after the closure,
including D-014 and `scripts/preflight.py`): [CLOSURE.md §6](CLOSURE.md).

## Owner-action checklist

None of these can be done or verified by the agent.

| # | Action | Blocks | Reference |
| :-- | :-- | :-- | :-- |
| 1 | ~~Replace `JWT_SECRET_KEY`~~ Done 2026-12-26 | - | `docs/operations/OWNER_CREDENTIAL_ACTIONS.md` |
| 2 | ~~Revoke the exposed 21st.dev API key~~ Declined 2026-12-26; risk accepted by the owner | - | same |
| 3 | Decide the licence (Apache-2.0 is prepared in `docs/proposed/`; until then the repository is all-rights-reserved) | public release | `docs/LICENSING_AND_VERSIONING.md` |
| 4 | Approve a cloud plan and spend ceiling (currently $0) before any Bedrock or AWS call | Nova evaluation, cloud deploy | `docs/operations/CLOUD_VALIDATION_PLAN.md` |
| 5 | Choose the default Bedrock model id (§9 q6) | Nova path | CLAUDE.md §9 |
| 6 | Choose a deployment target for the API and worker (§9 q9) | production | `docs/operations/DEPLOYMENT.md` §2 |
| 7 | Manual screen-reader (NVDA/Narrator) and genuine Windows High Contrast checks | accessibility claim | `docs/ACCESSIBILITY_CHECKS.md` |
| 8 | Review the UI walkthrough and screenshots | release | `docs/DEMO_WALKTHROUGH.md`, `docs/quality/screenshots/` |
| 9 | Approve any version tag or GitHub release | release | `docs/RELEASE_NOTES.md` (draft) |
