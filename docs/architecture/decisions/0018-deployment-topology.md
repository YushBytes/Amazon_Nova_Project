# ADR 0018 — Deployment: local Compose stack, proposed ECS Fargate topology

- Status: **Proposed** (upgrade Phase 12). The local artifacts are built and
  verified (DEPLOYMENT.md §1). Production is **not authorized**: the owner must approve the
  plan and a spend ceiling, and confirm credential rotation and revocation.

## Decision

- Local: `compose.yaml` runs mongo, Moto, the API, the worker and the
  frontend from the two Dockerfiles. Its substitutes (Moto and the fixture
  provider) are refused in production by the backend's own configuration
  checks.
- Images run as non-root, install from hashed locks, and carry no secrets.
  The frontend's `NEXT_PUBLIC_*` values are public build arguments.
- Production proposal: ECS Fargate (API, worker, frontend), an ALB with TLS,
  MongoDB Atlas, S3 from the existing CloudFormation template, Bedrock, and
  Secrets Manager. Details, rollback and cost lines are in
  `docs/operations/DEPLOYMENT.md`.

## Consequences

- No new runtime service is introduced locally beyond those already used by
  the tests.
- §9 q9 has a recommendation, not a decision; the owner decides.
- Pricing is listed as formula lines only, with no figures, until it is
  verified.
