# ADR 0008 — Retire the project marketplace; projects are private workspaces

- Status: **Accepted** (owner, Phase 2 Checkpoint A decision D1, 2026-12-14).
- Related: ADR 0006 (projects move to MongoDB), `docs/architecture/PROJECT_PERSISTENCE.md`.

## Context

`backend/projects.py` implemented a human marketplace: a client submitted a
project, any agent could accept it, the agent requested an upload URL, the
client reviewed. Audited at Checkpoint A, it did not work and was unsafe:

- `GET /projects/marketplace` returned every submitted project - title,
  requirements and the client's username - to **any** signed-in user.
- `POST /{id}/upload-init` set `status = AI_AUDITING` when it had only issued
  a presigned URL: a fabricated processing transition.
- Nothing ever wrote `CLIENT_REVIEW`, so `POST /{id}/review` could only
  answer 400; its check-then-write race existed but could not run.
- `POST /{id}/chat` answered 501.

The product (Phase 2 master prompt §2) has no human marketplace. Specialised
**AI** agents arrive in Phase 6 and are a different concept.

## Decision

- Projects are **private to their owner**, stored in MongoDB.
- `/projects/marketplace`, `/{id}/accept`, `/{id}/upload-init`, `/{id}/review`
  and `/{id}/chat` answer **410 Gone** with code `endpoint_retired` and a
  pointer to this ADR. They read nothing and redirect nowhere.
- The `agent` role is kept for compatibility and grants nothing new.
- An agent assigned to a project before the migration keeps **read-only**
  access to that migrated project (`legacy.agent_id`). New projects have no
  `legacy` field, so this can never extend to them.
- Reel upload belongs to the Phase 3 video pipeline, not to projects.

## Consequences

- The marketplace leak, the fabricated status and the unreachable review race
  are gone with the routes; the security tests they carried were replaced by
  private-by-default tests (`backend/tests/test_projects_routes.py` header).
- The S3 `raw/` prefix and its IAM statement are now unused; they stay in the
  templates until the DynamoDB project table is retired (see ADR 0006).
- The 410 routes can be deleted in Phase 11 once no client could still call them.
