# NovaFlow quality audit and pre-deployment certification (2026-12-22)

| | |
| :-- | :-- |
| Baseline | `6e791c1` |
| Audited head | the commit that adds this file (see `git log`) |
| Spend | $0. No AWS or Bedrock call was made |
| Data | every test used fresh, isolated accounts; existing data was verified intact afterwards |

**Latest: [PRODUCT_QUALITY_REPORT.md](PRODUCT_QUALITY_REPORT.md) (2026-12-24)**
holds the current AI, correction, performance and test results. The reports
below are the 2026-12-22 audit, with dated updates where a finding changed.

## Reports in this folder

| Report | Contents |
| :-- | :-- |
| [FEATURE_COVERAGE.md](FEATURE_COVERAGE.md) | feature inventory and requirement-to-test traceability |
| [DEFECTS.md](DEFECTS.md) | defect register, D-001 to D-016 |
| [AI_EVALUATION.md](AI_EVALUATION.md) | real-model measurements, brand confusion, the new second look |
| [SECURITY_ASSESSMENT.md](SECURITY_ASSESSMENT.md) | OWASP-mapped probe results and residual risks |
| [PERFORMANCE_AND_RELIABILITY.md](PERFORMANCE_AND_RELIABILITY.md) | API and page latency, AI latency, kill/restart recovery |
| [REPOSITORY_CLEANUP.md](REPOSITORY_CLEANUP.md) | before/after tree, removals with evidence |
| [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md) | clean-install evidence, current verdicts and **owner checklist**, then the 2026-12-22 audit |

## Reusable audit tools (added in this audit)

- `scripts/audit_api.py`: 52 functional and security checks against a
  running stack; exit 1 on any failure.
- `frontend/scripts/ui-crawl.mjs`: every route at four viewports in Edge,
  with console, page, request and HTTP errors, plus desktop navigation
  timing.
- `scripts/compose_smoke.py` (existing): kill/recover and restart
  persistence.

## What this audit changed

| Commit | Change | Defect |
| :-- | :-- | :-- |
| `8e4f47e`, `0af3e0d` | removed dead modules, the root prototype and an unused dependency | D-001, D-009, D-010 |
| `18811c2` | uploads signed for the declared size | D-002 |
| `945e9dc` | false "not built yet", stale phase and "open source" claims removed | D-003, D-004, D-005 |
| `cfffa40` | agent test fails at its real cause | D-007 |
| `6cc1136` | close-up second look: brand text read on a crop, shown as evidence | D-006 (mitigated) |
| `646e1d3` | worker heartbeat stays fresh during long jobs | D-011 |
| `1427616` | LF checkout on every platform | D-012 |

**Post-audit closure (2026-12-22):** see [CLOSURE.md](CLOSURE.md).
- D-008 is closed: the slow recovery happened while the host was asleep;
  the Windows power log proves it.
- D-013 (Compose switch) and D-014 (CloudFormation deploy blockers) were
  found and fixed.

## Final regression

Every exit code was checked; every skip is accounted for.

| Suite | Result |
| :-- | :-- |
| Backend, clean clone, Python 3.11, `NOVAFLOW_REQUIRE_INTEGRATION=1` + MongoDB | **1,780 passed, 0 skipped**, exit 0 (8 real-model tests deselected, run below) |
| Backend, development venv, Python 3.14, no MongoDB | 1,718 passed; 61 skipped, all needing `MONGODB_TEST_URL` (covered by the row above) |
| Real-model tests (`requires_local_model`) | **8/8 passed**: vision 3, planner 3, image generation 2. The first image run errored because the host's Hugging Face cache was incomplete; pointed at the verified model directory, both passed |
| Frontend lint, format, typecheck | exit 0, in this tree and in the clean clone |
| Vitest | 274 passed |
| Playwright (mocked backend) | 56 passed, 2 skipped (device-specific by design), exit 0 |
| `npm run build` (clean clone) | exit 0 |
| `audit_api.py` | 52/52 on the main stack and on the clean-clone stack |
| `ui-crawl.mjs` | 60 visits, 0 problems |
| `compose_smoke.py` | PASS x4 since the fix (30 s lease, 300 s lease, post-fix with health polling, clean clone); 1 earlier FAIL while the host slept (D-008, environmental) |
| real-v1 evaluation, shipped code | P 0.80 / R 0.92 / F1 0.86; second-look readings correct on 3/3 spurious findings |
| CI and Security (GitHub Actions) | green on `c3979b2` and `0af3e0d`; the final head is reported in DEVELOPMENT_STATE.md |

Not run:
- the real-backend Playwright integration suite (`test:e2e:integration`,
  which needs a dedicated API pair). It passed in earlier rounds and is run
  by CI.
- Amazon Nova, AWS, manual screen-reader and genuine High Contrast checks.

## Verdicts

| Area | Verdict | Basis |
| :-- | :-- | :-- |
| Functional | **PASS** | every feature exercised through the running stack or real local dependencies (FEATURE_COVERAGE.md) |
| Frontend | **PASS** | 274 unit + 56 browser tests, 0 crawl problems at 4 viewports, axe 0 violations (earlier round). Manual assistive-technology checks are not done; they are tracked as an owner item |
| Backend | **PASS** | 1,780 tests with real MongoDB and FFmpeg; 0 server errors under load; D-002 and D-011 fixed |
| AI | **CONDITIONAL PASS** | real local models verified and measured. Brand confusion is mitigated, not fixed; the sets are small; Nova is unmeasured |
| Security | **CONDITIONAL PASS** | 52/52 probe checks; owner credential rotation and revocation are unconfirmed |
| Reliability | **CONDITIONAL PASS** | recovery and persistence pass repeatedly; D-008 proven environmental (host sleep). Conditional only because nothing has run on real infrastructure |
| Maintainability | **PASS** | dead code removed, locks hashed, typed API contract, documented ADRs. No Python linter is configured (not claimed) |
| Repository professionalism | **CONDITIONAL PASS** | clean tree, conventional history, CI and security scans. No licence has been adopted (owner decision) |
| Local deployment readiness | **PASS** | clean clone builds, tests and runs (DEPLOYMENT_READINESS.md) |
| Public deployment readiness | **FAIL (blocked)** | credentials, licence, cloud authorization, deployment target and live Nova all depend on the owner |

Passing tests are not production readiness. NovaFlow is a verified
**local** product. It is not certified for public production.
