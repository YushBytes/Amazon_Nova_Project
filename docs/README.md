# Documentation index

Start with the root [README](../README.md). For the current, evidence-based
state of the product, read
[quality/PRODUCT_QUALITY_REPORT.md](quality/PRODUCT_QUALITY_REPORT.md)
(2026-12-24) and [quality/DEPLOYMENT_READINESS.md](quality/DEPLOYMENT_READINESS.md).

## Current: describes the system as it is

| Topic | Documents |
| :-- | :-- |
| State and status | [DEVELOPMENT_STATE.md](DEVELOPMENT_STATE.md) (working checkpoint), [COMPLETION_MATRIX.md](COMPLETION_MATRIX.md), [PHASE_LEDGER.md](PHASE_LEDGER.md), [RELEASE_AUDIT.md](RELEASE_AUDIT.md) |
| Quality | [PRODUCT_QUALITY_REPORT](quality/PRODUCT_QUALITY_REPORT.md) (latest), [CAPACITY](quality/CAPACITY.md) (speed, memory, limits); the 2026-12-22 audit in [quality/](quality/README.md): coverage, defects, AI evaluation, security, performance, cleanup, deployment readiness |
| Architecture | [SYSTEM_ARCHITECTURE](architecture/SYSTEM_ARCHITECTURE.md), [API_CONTRACTS](architecture/API_CONTRACTS.md), [DATA_ARCHITECTURE](architecture/DATA_ARCHITECTURE.md), [VIDEO_PIPELINE](architecture/VIDEO_PIPELINE.md), [VIDEO_UPLOADS](architecture/VIDEO_UPLOADS.md), [PROJECT_PERSISTENCE](architecture/PROJECT_PERSISTENCE.md), [PERFORMANCE](architecture/PERFORMANCE.md) |
| Decisions | [architecture/decisions/](architecture/decisions/), ADRs 0001-0033. The AI design is in ADRs 0019-0028, 0030, 0032 and 0033; the remote demo profile is ADR 0029 |
| Pipeline and remediation | [PIPELINE_ARCHITECTURE.md](PIPELINE_ARCHITECTURE.md), [PIPELINE_OPERATIONS.md](PIPELINE_OPERATIONS.md), [REMEDIATION.md](REMEDIATION.md) |
| Security | [security/](security/) (authentication, threat model, dependencies, frontend), [SECURITY_OPERATIONS.md](SECURITY_OPERATIONS.md) |
| Operations | **[DEPLOYMENT_RUNBOOK](operations/DEPLOYMENT_RUNBOOK.md)** (start here), **[OPERATIONS](operations/OPERATIONS.md)** (checks, backup, restore, rollback), [DEVELOPMENT_SETUP](operations/DEVELOPMENT_SETUP.md) (parts by hand), [DEMO_SESSIONS](operations/DEMO_SESSIONS.md) (remote demo + portfolio), [FINAL_DEPLOYMENT_ARCHITECTURE](operations/FINAL_DEPLOYMENT_ARCHITECTURE.md), [ZERO_COST_DEPLOYMENT_FEASIBILITY](operations/ZERO_COST_DEPLOYMENT_FEASIBILITY.md), [LOCAL_DEPLOYMENT](operations/LOCAL_DEPLOYMENT.md), [DEPLOYMENT](operations/DEPLOYMENT.md), [DEPLOYMENT_OPTIONS](operations/DEPLOYMENT_OPTIONS.md), [CLOUD_VALIDATION_PLAN](operations/CLOUD_VALIDATION_PLAN.md), [OWNER_CREDENTIAL_ACTIONS](operations/OWNER_CREDENTIAL_ACTIONS.md) |
| Evaluation data | [evaluation/](evaluation/): raw outputs of every real-model run, kept byte-exact |
| Design and accessibility | [../DESIGN.md](../DESIGN.md), [design/](design/), [ACCESSIBILITY_CHECKS.md](ACCESSIBILITY_CHECKS.md) |
| Release (owner-gated) | [RELEASE_NOTES.md](RELEASE_NOTES.md) (draft), [LICENSING_AND_VERSIONING.md](LICENSING_AND_VERSIONING.md), [proposed/](proposed/) (licence text, not adopted), [DEMO_WALKTHROUGH.md](DEMO_WALKTHROUGH.md), [PORTFOLIO_NOTES.md](PORTFOLIO_NOTES.md) (résumé and interview) |

## Historical: dated records, kept as evidence, not current

| Document | What it records |
| :-- | :-- |
| [PROJECT_AUDIT.md](PROJECT_AUDIT.md) | the original 2026-10-18 audit; many files it cites no longer exist |
| [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md), [planning.md](planning.md) | the original roadmap and an unimplemented design target |
| [SECURITY_AUDIT.md](SECURITY_AUDIT.md), [SECURITY_IMPLEMENTATION_PLAN.md](SECURITY_IMPLEMENTATION_PLAN.md) | Phase 3 security work |
| [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) | the Phase 10.4 readiness assessment |
| [FRONTEND_MIGRATION.md](FRONTEND_MIGRATION.md) | what the removed frontend knew (its rules still bind) |
| [architecture/AI_ARCHITECTURE.md](architecture/AI_ARCHITECTURE.md) | the Phase-1 AI design, superseded by ADRs 0019-0028 |
