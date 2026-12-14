# Data architecture

Status: **Phase 1 audit, 2026-12-13**, at `bb4d48a`. **No data was migrated
and no store was changed in Phase 1.** Resource names resolve in exactly one
place, `backend/aws_resources.py` (bucket via `config.load_s3_bucket()`).

## 1. Store responsibilities

| Store | Holds | Never holds | Written by | Evidence |
| :-- | :-- | :-- | :-- | :-- |
| **MongoDB** `novaflow.users` | Accounts: username, Argon2id hash, role | Tokens, plaintext passwords | `auth.py` | Integration-tested |
| **MongoDB** `novaflow.videos` | Ownership (`owner`), S3 key, **job state** — this collection *is* the durable queue (claim id, lease expiry, attempt, `not_before`) | Video or frame bytes | `video_repo.py` only | Integration-tested |
| **MongoDB** `novaflow.remediations` | Remediation lifecycle records, finding snapshot + fingerprint, lease/claim, verification facts | Image or video bytes | `remediation_repo.py` only | Integration-tested |
| **DynamoDB** `NovaFlowFrames` | One row per frame: PK `video_id`, SK `frame_number`; detections, status (`audited`/`audit_failed`), timestamp, model id. Bounding boxes stored as `Decimal` | Image bytes | `analyzer.py` | Mock-tested |
| **DynamoDB** `NovaFlowProjects` | Project records: PK `project_id`, SK `sk` (`metadata`) | — | `projects.py` | Mock-tested |
| **S3** one bucket (`S3_BUCKET_NAME`) | `sources/{id}/` uploads · `frames/{id}/` JPEGs · `raw/` presigned agent uploads · `remediation-assets/` replacement images · `remediated/` reconstructed outputs | Secrets | `source_store`, `extractor`, `projects`, `remediation_assets`, `remediation_executor` | Mock-tested |
| **Local temp** | Source video downloaded per job (`tempfile.mkdtemp(prefix="novaflow-{id}-")`); reconstruction working dir | Anything durable | `source_store`, `reconstruction` | Integration-tested (FFmpeg) |
| `backend/uploads/` | Pre-Phase-4.1 legacy files, read-only | New uploads | nothing | — |
| **Vector index** | *Planned (Phase 5).* Not chosen. | — | — | — |

```mermaid
flowchart LR
    up[Upload] --> s3src[(S3 sources/)]
    up --> mv[(Mongo videos<br/>owner + state)]
    s3src --> tmp[local temp dir]
    tmp --> ff[FFmpeg 1 fps]
    ff --> s3f[(S3 frames/)]
    s3f --> br[[Bedrock Nova Pro]]
    br --> ddb[(DynamoDB NovaFlowFrames)]
    ddb --> viol[GET /violations]
    ddb --> rem[(Mongo remediations)]
    rem --> asset[(S3 remediation-assets/)]
    asset --> rec[FFmpeg overlay]
    s3src --> rec
    rec --> out[(S3 remediated/ +<br/>new Mongo video record)]
    out --> ff
```

A reconstructed output is a **new video record** with its own id, owner and
`remediated/` key; it re-enters the same pipeline. The source object is never
overwritten (enforced in `reconstruction.reconstruct` and tested).

## 2. Ownership boundaries

- **Identity** lives only in `users`; roles come from stored data, never the
  request.
- **Authorisation of a video** is one check, `ownership.require_video_owner`,
  reading `videos.owner`. A missing record is a denial.
- **Frame results** in DynamoDB carry no owner; they are reachable only
  through a route that first passed the video ownership check.
- **Projects** carry `client_id` / `agent_id` in DynamoDB and use a separate
  check, `projects._require_participant`.

## 3. Duplication and consistency risks

| Risk | Detail | Impact today |
| :-- | :-- | :-- |
| **Two databases for one domain** | A video's state is in MongoDB, its per-frame results in DynamoDB, its projects in DynamoDB. There is no cross-store transaction. | `pipeline` sets `completed` only after DynamoDB writes succeed, so a crash leaves a non-completed job (safe), never a completed one with missing rows. A re-run overwrites frame rows. |
| **Projects ↔ videos have no link** | `NovaFlowProjects` and `novaflow.videos` do not reference each other. | The project workspace (Phase 2) must define this relation before building on either. |
| **Re-analysis overwrites frame rows** | A finding is addressed by position `(video_id, frame_number, detection_index)`. | Handled: remediation fingerprints the finding and moves stale proposals to `superseded`. |
| **Decimal vs float** | DynamoDB returns `Decimal`; the model-output parser accepts only `int`/`float`. | Fixed in Phase 8 (`remediation._normalised_box`); any new reader must convert. |
| **Marketplace scan** | `Scan` with a filter on a non-key attribute. | Cost grows with table size; acceptable until Phase 2 decides the project model. |
| ~~Unpinned transitive deps~~ | Not data, but the same class of drift. | **Fixed:** hashed universal locks (ADR 0004). |

## 4. Recommendation: MongoDB vs DynamoDB (before Phase 2)

**Accepted by the owner on 2026-12-13 — see [ADR 0006](decisions/0006-data-store-responsibilities.md).** Scheduled, not implemented: nothing has been migrated.

**The fact that makes this cheap now:** no code path has ever run against real
AWS, so neither DynamoDB table holds production data. Moving an entity today
costs code and tests, not a data migration. That stops being true after
Phase 3.

| Entity | Today | Recommended | Reasoning |
| :-- | :-- | :-- | :-- |
| Users, video ownership + job queue, remediations | MongoDB | **Stay in MongoDB** | Conditional updates, leases and fencing tokens are built and integration-tested on it |
| **Projects** | DynamoDB `NovaFlowProjects` | **Move to MongoDB in Phase 2** | Phase 2 rebuilds the project workspace anyway; projects relate to videos and users (both in MongoDB), need listing and filtering by status (today a full `Scan`), and their routes need rewriting (§6 #3, #8 of the system doc). One store per relationship removes the cross-store consistency gap |
| Brand policies (Phase 4), documents metadata (Phase 5) | — | **MongoDB** | Owned, versioned, relational documents |
| **Per-frame analysis results** | DynamoDB `NovaFlowFrames` | **Keep in DynamoDB for now; revisit after Phase 3 measures real volumes** | Append-heavy, keyed exactly by `(video_id, frame_number)`, already Query-based and tested; moving it buys nothing until real load is observed |
| Vector embeddings (Phase 5) | — | Decide in Phase 5 | MongoDB Atlas Vector Search would favour this plan; a self-hosted `mongo:7` (what CI uses) does not provide it, so it is not a free choice |

**Consequence if accepted:** `NovaFlowProjects`, its IAM statements and its
CloudFormation resource are removed in Phase 2; `NovaFlowFrames` remains, so
DynamoDB stays in the stack with one table. CLAUDE.md §9 q2 then closes as
"MongoDB is the system of record; DynamoDB holds frame results only".
