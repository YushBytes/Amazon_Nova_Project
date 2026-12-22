# Deployment readiness (quality audit, 2026-12-22)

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
| 1 | Rotate `JWT_SECRET_KEY` anywhere it was ever the historical literal, and record the date | public production | `docs/operations/OWNER_CREDENTIAL_ACTIONS.md` |
| 2 | Revoke the exposed 21st.dev API key and confirm | public production | same |
| 3 | Decide the licence (Apache-2.0 is prepared in `docs/proposed/`; until then the repository is all-rights-reserved) | public release | `docs/LICENSING_AND_VERSIONING.md` |
| 4 | Approve a cloud plan and spend ceiling (currently $0) before any Bedrock or AWS call | Nova evaluation, cloud deploy | `docs/operations/CLOUD_VALIDATION_PLAN.md` |
| 5 | Choose the default Bedrock model id (§9 q6) | Nova path | CLAUDE.md §9 |
| 6 | Choose a deployment target for the API and worker (§9 q9) | production | `docs/operations/DEPLOYMENT.md` §2 |
| 7 | Manual screen-reader (NVDA/Narrator) and genuine Windows High Contrast checks | accessibility claim | `docs/ACCESSIBILITY_CHECKS.md` |
| 8 | Review the UI walkthrough and screenshots | release | `docs/DEMO_WALKTHROUGH.md`, `docs/quality/screenshots/` |
| 9 | Approve any version tag or GitHub release | release | `docs/RELEASE_NOTES.md` (draft) |
