# ADR 0023: Persistent local object storage (SeaweedFS)

- Status: **Accepted** (agent, owner directive 2026-12-21: "persistent local
  storage that requires no AWS account; do not use Moto").
- Spend: **$0.**

## Context

The local Compose stack used Moto, an in-memory S3 emulator. Every restart of
`s3` lost all uploaded media, and Moto enforces neither presigned-POST
policies nor conditional copies, so it was never evidence of storage
behaviour. The application is written against S3 semantics end to end:

- browser uploads by presigned POST with a size and content-type policy;
- finalize as HEAD plus `CopySourceIfMatch`, then a read-back;
- version-pinned reads (`VersionId`, `IfMatch`), and range GET for playback;
- SSE-S3 on every write.

## Options considered

| Option | Verdict |
| :-- | :-- |
| Filesystem adapter in `source_store` and five other modules | Rejected. It would reimplement presigned POST, policy enforcement, conditional copy, versioning and range reads in this codebase. That is a second, untested storage system, and every S3 call site would grow a branch. |
| MinIO | Rejected. Its community edition moved to source-only distribution in 2025 (no maintained official images), and it is AGPL. |
| LocalStack | Rejected. Persistence is a paid feature. |
| Garage | AGPL, and no SSE-S3 support. |
| **SeaweedFS 4.59** (Apache-2.0), `weed server -s3` | **Chosen.** One container and one volume. The S3 API is unchanged for the application: only the endpoint and credentials differ. |

## Measured: the exact operations NovaFlow uses (2026-12-21)

`scripts/s3_conformance.py` ran with SigV4 credentials
and SSE configured:

| Behaviour | SeaweedFS | Moto (previous) |
| :-- | :-- | :-- |
| Presigned POST within policy | 204 | 204 |
| POST over `content-length-range` | **400, rejected** | not enforced (Phase 3 measurement) |
| POST with a different Content-Type | **403** | not enforced (Phase 3 measurement) |
| POST to a key other than the signed one | **403** | not enforced (Phase 3 measurement) |
| Expired POST policy | **403** | not enforced (Phase 3 measurement) |
| `CopySourceIfMatch` correct / wrong | copied / **412 PreconditionFailed** | not enforced (Phase 3 measurement) |
| GET `IfMatch` wrong ETag | **412** | |
| Versioning, GET by `VersionId` | yes | yes |
| SSE-S3 (`ServerSideEncryption=AES256`) | stored encrypted; HEAD reports AES256 | flag only |
| Anonymous GET / wrong secret | **403 / 403** | n/a |
| Range GET | `bytes 0-9/500` | yes |
| Data after a container restart | **present** | **lost** |

SSE-S3 needs a key-encryption key. Without one, CopyObject with SSE fails
(measured: `InternalError`, "SSE-S3 encryption is not configured"), so the
key is required, not optional.

## Decision

1. `compose.yaml` runs `chrislusf/seaweedfs:4.59`, pinned by digest, with a
   persistent `s3-data` volume. Credentials are written to a mode-600 file
   inside the container at start from `NOVAFLOW_S3_ACCESS_KEY` and
   `NOVAFLOW_S3_SECRET_KEY`. The SSE key comes from `NOVAFLOW_S3_SSE_KEY`.
2. `scripts/init_local_env.py` generates those three values and
   `NOVAFLOW_JWT_SECRET_KEY` into the git-ignored `.env`, only when missing.
   It never prints them. Compose refuses to start without them
   (`${VAR:?run python scripts/init_local_env.py}`).
3. `s3-init` creates the bucket and enables **versioning**, so sources are
   read pinned to a `VersionId`, as on AWS.
4. The Amazon S3 adapter is unchanged. `S3_ENDPOINT_URL` stays refused in
   production; the local stack runs as `development`.

## Consequences

- Local media now survives restarts. Back up the `s3-data` volume together
  with MongoDB (docs/operations/LOCAL_DEPLOYMENT.md).
- **Losing `NOVAFLOW_S3_SSE_KEY` makes stored media unreadable.** The script
  never rotates it.
- SeaweedFS is a different implementation from AWS S3. Passing here is not
  evidence of AWS behaviour, and the cloud validation plan still applies to
  the AWS mode.
