# ADR 0006 — Data-store responsibilities: MongoDB as system of record

- Status: **Accepted** (owner decision), 2026-12-13, upgrade Phase 1.
  **Implementation is scheduled, not done** — nothing has been migrated.
- Resolves the direction of CLAUDE.md §9 question 2 (MongoDB vs DynamoDB).

## Context

MongoDB holds users, video ownership, the durable job queue and remediation
records — all integration-tested against a real `mongo:7`. DynamoDB holds
per-frame analysis results (`NovaFlowFrames`) and projects
(`NovaFlowProjects`). Projects relate to users and videos, which live in
MongoDB, so the two stores split one domain with no cross-store transaction.
No code path has ever run against real AWS, so neither DynamoDB table holds
production data: moving an entity now costs code, not a data migration.
Full analysis: `docs/architecture/DATA_ARCHITECTURE.md` §4.

## Decision

| Entity | Store | When |
| :-- | :-- | :-- |
| Users, ownership + job queue, remediations | MongoDB (unchanged) | — |
| **Projects** | **Move to MongoDB** | **Upgrade Phase 2**, with the project-workspace rebuild |
| Brand policies, document metadata | MongoDB | Phases 4–5, when built |
| **Per-frame analysis results** | **DynamoDB, retained** | Revisit after **Phase 3** measures real volumes and access patterns |
| Vector embeddings | Undecided | Phase 5 |

Also scheduled for Phase 2, because they live in the same routes:

- the project routes' **synchronous boto3 calls inside `async def`
  handlers** (they block the event loop for the length of each DynamoDB call)
  — resolved by the move itself, or by `run_in_threadpool` for anything that
  stays on AWS;
- **marketplace pagination** — `GET /projects/marketplace` reads only the
  first `Scan` page (≤ 1 MB) and ignores `LastEvaluatedKey`;
- the review route's **check-then-write race**: it checks
  `status == CLIENT_REVIEW` and then updates without a condition, so two
  concurrent reviews can both succeed.

## Consequences

- When Phase 2 lands: `NovaFlowProjects`, its IAM statements and its
  CloudFormation resource are removed; DynamoDB remains with one table.
- CLAUDE.md §9 q2 closes as "MongoDB is the system of record; DynamoDB holds
  frame results" once Phase 2 is accepted.
- Phase 5's vector-store choice is influenced: MongoDB Atlas Vector Search
  would fit this direction, but a self-hosted `mongo:7` (what CI uses) does not
  provide it.

## Amendment - upgrade Phase 2 (2026-12-14)

Projects now live in MongoDB (`novaflow.projects`); the marketplace routes were
retired (ADR 0008), which removed the synchronous boto3 calls, the unpaginated
marketplace scan and the unreachable review race. `migrate_projects.py`
copies any DynamoDB records (dry run by default). Because no environment has
been cut over, **the DynamoDB table, its CloudFormation resource and its IAM
statements are kept** rather than removed "when Phase 2 lands" as first
written: removing them is safe only after an operator confirms a cutover
(`docs/architecture/PROJECT_PERSISTENCE.md` §4). Frame results stay in
DynamoDB until Phase 3 measures them.
