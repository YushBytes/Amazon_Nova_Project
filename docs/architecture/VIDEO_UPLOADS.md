# Video uploads: direct to S3, finalized by identity (upgrade Phase 3)

Implemented in `backend/video_uploads.py` (service), `backend/source_store.py`
(S3 operations) and `backend/video_routes.py` (routes). Decision M2.

## 1. Flow

```
browser                       API                                  S3
  │ POST /projects/{p}/videos ─►│ owner + active project? ext? size?
  │                             │ record video: upload.state=pending
  │◄── grant (presigned POST) ──│ (key incoming/{vid}/{upload_id}, 15 min)
  │ POST file (XHR, progress) ─────────────────────────────────────►│ incoming/...
  │ POST /videos/{v}/upload/complete {start_analysis}
  │                             │ claim: pending -> finalizing (token)
  │                             │ HEAD incoming: size == declared, <= limit
  │                             │ COPY -> sources/{vid}/source.ext  (CopySourceIfMatch=ETag, IfNoneMatch=*)
  │                             │ HEAD sources: same ETag + size, else delete + refuse
  │                             │ finalizing -> complete: key, ETag, VersionId
  │                             │ delete incoming copy; optionally queue analysis
```

The worker and the playback route read the source with `IfMatch=<ETag>` (and
`VersionId` on a versioned bucket). A replaced object is refused with
PreconditionFailed - it is never processed or played under the video's identity.

## 2. Guarantees, and what provides each

| Guarantee | Mechanism | Test |
| :-- | :-- | :-- |
| Replaying the grant after completion cannot change accepted bytes | Accepted bytes live under `sources/`, which no grant names; reads are pinned to the finalized ETag/VersionId | `test_replaying_the_grant_after_completion_cannot_change_the_source`, `test_a_replaced_source_object_is_refused_on_read`, `test_a_source_replaced_after_finalization_is_refused` |
| Concurrent finalization is safe and idempotent | One conditional `pending -> finalizing` write with a token; completion is fenced on the token; repeat calls return the stored result | `test_concurrent_finalization_copies_once_...`, `test_dotted_conditional_upload_writes_are_exclusive` (real MongoDB) |
| Cancellation and expiry never delete a finalized source | Both act only on `pending` and only delete the staging key | `test_cancellation_can_never_delete_a_finalized_source`, `test_the_sweep_never_touches_a_completed_upload` |
| Late uploads after cancel/expiry are cleaned | The worker's sweep deletes staging keys once their grant can no longer be used; a 1-day `incoming/` lifecycle rule backs it up | `test_an_upload_arriving_after_cancellation_is_purged_by_the_sweep` |
| A failed finalization does not leak unboundedly | Rejection deletes the staging object; a finalization stuck 30 min is failed and its copy deleted | `test_a_stuck_finalization_is_failed_and_its_copy_removed` |
| Integrity and ownership are server-side | Owner from the session; keys server-minted; size checked against the stored object, never the client's claim; content validated by ffprobe before analysis | `test_video_uploads.py`, `test_extractor.py` |

## 3. Provider limitations (measured, not assumed)

Moto 5.2.7, the development and CI stand-in, was probed directly:

| Behaviour | AWS S3 (official contract, below) | Moto 5.2.7 |
| :-- | :-- | :-- |
| Presigned POST `content-length-range` | enforced (AWS docs; **page text not retrievable here - unverified**) | **not enforced** |
| Presigned POST exact `key` | enforced (same caveat) | **not enforced** |
| `CopySourceIfMatch` | "Copies the object if its entity tag (ETag) matches" | **ignored** |
| `CopyObject IfNoneMatch: *` (destination) | 412 if the key exists; 409 `ConditionalRequestConflict` on a concurrent write | not probed |
| `GetObject IfMatch` | 412 Precondition Failed on mismatch | enforced |
| `GetObject VersionId` | returns that version; 405 if it is a delete marker | supported |
| `PutObject IfNoneMatch: *` | 412 if the object exists (SigV4 required) | enforced |

**Official AWS contract (verified 2026-12-19 from docs.aws.amazon.com
`API_CopyObject`, `API_GetObject`, `API_Object`, `userguide/conditional-writes`,
`userguide/versioning-workflows`; botocore confirms `IfNoneMatch` on
`CopyObject` and `PutObject`):**

- **ETag identity.** Objects created by PUT, POST or Copy and encrypted with
  SSE-S3 or plaintext have an ETag that is the MD5 of their data; with SSE-KMS
  or SSE-C, or from a multipart upload, it is not. Uploads are single-request
  POSTs and the copy requests SSE-S3, so the read-back comparison
  (destination ETag == staging ETag, sizes equal) is valid. **If a bucket
  default forces SSE-KMS the ETags differ and finalize fails closed**
  (`upload_changed`) - safe, but it would block every upload; the CloudFormation
  template sets SSE-S3. AWS does not *state* that a copy's ETag equals its
  source's; it follows from both being the MD5 of identical bytes, and the
  cloud validation plan checks it on the real service.
- **Write-once final key.** The copy sends `IfNoneMatch: *`. A retried
  finalization whose earlier copy landed finds an identical object (same ETag
  and size) and completes; a different object at that key is refused.
- **Versioning.** On a versioned bucket the copy returns a `VersionId` that is
  stored and pinned on every read; with versioning never enabled or suspended
  AWS returns `null`, and reads are pinned by `IfMatch` only.
- **What Moto cannot prove:** POST policy enforcement (size, exact key),
  `CopySourceIfMatch`, KMS ETag behaviour, real versioning semantics, IAM
  denial of `sources/` to the browser, CORS on the bucket. Each is a line in the
  cloud validation plan.

The design therefore does not rely on the policy or the copy condition: size is
re-checked from the stored object, the copied object is read back and compared,
and every later read is pinned. **Against Moto a client holding a grant could
write to another user's staging key**; on AWS the signed policy prevents it.
That is why `S3_ENDPOINT_URL` is refused in production. Moto results are never
evidence of AWS behaviour; the cloud validation plan
(`docs/operations/CLOUD_VALIDATION_PLAN.md`) covers the real service.

## 4. Not supported (stated in the UI)

- **Resume.** A single-request POST cannot resume; an interrupted upload starts
  again. The abandoned pending record expires through the sweep.
- **Multipart.** Not needed under the 100 MiB default limit.
- **Client-side checksum.** The worker records the SHA-256 of exactly the bytes
  it processed (`source_sha256`), which is the identity recovery reuse depends on.

## 5. Configuration

`UPLOAD_URL_TTL_SECONDS` (900, max 3600), `MAX_UPLOAD_BYTES`,
`ALLOWED_VIDEO_EXTENSIONS`, `S3_ENDPOINT_URL` (development only). The frontend's
`NEXT_PUBLIC_UPLOAD_ORIGIN` adds exactly one origin to the CSP `connect-src`; the
bucket's CORS rule (`UploadAllowedOrigins` in `infra/cloudformation/storage.yaml`)
must list the frontend origin, never a wildcard.
