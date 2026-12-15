# Projects in MongoDB: schema, indexes, API behaviour and migration

Upgrade Phase 2 (ADR 0006, ADR 0008). Code: `backend/project_repo.py`,
`backend/projects.py`, `backend/migrate_projects.py`.

## 1. Document (`projects`)

| Field | Notes |
| :-- | :-- |
| `project_id` | UUID v4, lowercase. New ids from `uuid4`; migrated ids preserved exactly |
| `owner` | Account key (`users.username`); immutable, never accepted from a request |
| `name`, `name_key` | 1-120 characters trimmed; `name_key` is the casefolded name, for sorting and search |
| `description` | 0-2000 characters; line breaks kept |
| `lifecycle` | `active` or `archived` |
| `created_at`, `updated_at`, `archived_at` | UTC, millisecond precision (what MongoDB stores, so cursors compare exactly) |
| `revision` | Starts at 1; every change increments it |
| `schema_version` | 1 |
| `legacy` | Migrated items only: `status`, `agent_id`, `reel_s3_key`, `feedback`, `post_time` (read-only), plus `source`, `source_fingerprint`, `migrated_at` |

No counters, scores or analysis fields: nothing that is not yet true is stored.

## 2. Indexes (verified with `explain()` against mongo:7)

| Index | Serves |
| :-- | :-- |
| `project_id` unique | lookups, idempotent migration |
| `owner_lifecycle_updated`: owner, lifecycle, updated_at ↓, project_id ↓ | default list, keyset pages, per-state counts |
| `owner_lifecycle_name`: owner, lifecycle, name_key, project_id | "Name, A to Z" |
| `legacy_agent` (partial: `legacy.agent_id` is a string) | the assigned agent's read-only list |

Equality fields first, then the sort key, then the tie-breaker. Measured with
2,000 projects for one owner (`docs/architecture/PERFORMANCE.md`): a page
examines exactly 21 index keys and 21 documents; no in-memory sort.

## 3. Behaviour

- **Pagination:** cursor (keyset), default 20, maximum 50. The cursor is
  base64 JSON of (filters, last sort key, last id), at most 512 characters. A
  cursor replayed with other filters, or unreadable, is 400 `invalid_cursor`.
  It carries no authority: the owner predicate is rebuilt from the session.
- **Search:** case-insensitive substring of the name, escaped (never a pattern),
  at most 100 characters, inside the owner's index prefix. **Cost is linear in
  that one owner's project count** (2,000 projects: 16 ms locally). Not a
  search engine and not claimed to scale; revisit if owners hold many thousands.
- **Mutations:** one `find_one_and_update` on `{project_id, owner, lifecycle,
  revision}` with `$inc: revision`. Of two changes from the same revision
  exactly one wins (integration-tested with 8 concurrent edits). The loser gets
  409 `revision_conflict` (with `X-Current-Revision`) or `lifecycle_conflict`.
- **Archived projects** cannot be edited; restore first. There is **no
  permanent delete** (videos, outputs and S3 objects would need a cascade).
- **Errors:** a store failure is 503 `store_unavailable`, never an empty list
  and never a reported success.

## 4. Migration from DynamoDB

ADR 0006 records that `NovaFlowProjects` never held production data and no
environment has been deployed, so **no real migration has been run or is
known to be needed.** The tool exists so an environment that does hold
records is never silently switched to an empty store.

```
python migrate_projects.py                      # dry run: read every page, validate, report
python migrate_projects.py --apply --confirm-destination <MONGODB_DB_NAME>
python migrate_projects.py --verify             # each valid source item present and unchanged
```

Exit codes: 0 clean · 1 unresolved (invalid, conflicting or missing records) ·
2 source/destination error or unsafe invocation. Never writes to DynamoDB;
never modifies an existing MongoDB document (`$setOnInsert`); a destination
record whose stored fingerprint differs from the source is a **conflict**,
reported and left alone. Tested with paged fake tables and a real MongoDB.

### Cutover procedure

```mermaid
flowchart TD
    A[1. Inventory: item count, table name, backups enabled] --> B[2. Dry run: fix every invalid item at the source]
    B --> C[3. Backups: DynamoDB on-demand backup + MongoDB snapshot]
    C --> D[4. Stop legacy writes: old API scaled to zero / maintenance page]
    D --> E[5. --apply --confirm-destination]
    E --> F[6. --verify: exit 0, counts equal, 0 conflicts]
    F -->|not clean| X[Stop. Old API back on; nothing lost]
    F -->|clean| G[7. Set PROJECT_STORE_CUTOVER=verified, deploy the MongoDB version]
    G --> H[8. Post-cutover: sample projects open for their owners; summary counts match]
```

### Safeguard: no silent switch to an empty store

A production API **refuses to start** unless `PROJECT_STORE_CUTOVER` is set:
`none` declares that the environment never stored projects in DynamoDB;
`verified` declares that `migrate_projects.py --verify` exited 0 there. Any
other value, or none, is a `ConfigurationError` (fail closed, no AWS call at
startup). Development defaults to `none`. It is a declaration by the operator,
so it guards against forgetting the migration, not against a false statement.

### Rollback boundary

- **Before step 7** (no MongoDB writes from users yet): roll back by
  re-enabling the old version. DynamoDB was never modified.
- **After step 7**: new projects and edits exist only in MongoDB. Redeploying
  the DynamoDB version would hide them. Recovery is **forward**: fix and
  redeploy the MongoDB version; if a return to the old store is unavoidable,
  write a reverse export of every project created or changed after the cutover
  time and reconcile by `project_id` before switching. No dual-write is built.
- The DynamoDB table, its CloudFormation resource and IAM statements are
  **kept** until an operator has confirmed step 8; removing them is a later,
  separate change.
