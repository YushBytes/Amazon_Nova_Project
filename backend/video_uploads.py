"""Direct-to-S3 video uploads: start, finalize, cancel, sweep (upgrade Phase 3).

THE UPLOAD STATE MACHINE (on the video record, field `upload.state`)
--------------------------------------------------------------------
    pending ──finalize──► finalizing ──► complete
       │                      │
       ├─cancel─► cancelled   ├─(rejected)──► failed
       └─(deadline)─► expired └─(stuck)─────► failed      (sweep)

Every arrow is ONE conditional write (`video_repo.conditional_set`) naming
the state it leaves, so two requests - or a request and the sweep - can never
both move one upload.

WHY A SECOND KEY (the finalized-object identity)
------------------------------------------------
The browser POSTs to `incoming/{video_id}/{upload_id}` under a presigned policy
that stays usable until it expires. If the worker read that key, a client
could replay the grant after finalization and replace the accepted bytes. So:

1. finalization HEADs the staging object and checks its size against what the
   client declared and the service limit;
2. it copies that exact object (`CopySourceIfMatch` = the checked ETag) to
   `sources/{video_id}/source.{ext}`, a key NO upload policy ever names;
3. it reads the destination back and requires the same ETag and size (an S3
   emulator may ignore the copy condition - Moto 5.2.7 does, measured);
4. it records bucket, key, ETag and VersionId on the video, and the worker
   and the playback route read with `IfMatch` (+ `VersionId`) - so a replaced
   object is refused, never processed or played.

Replay after completion can only overwrite the staging object, which nothing
reads and the sweep deletes. Cancellation and expiry act only on `pending`
uploads and only ever delete the staging key - never `sources/`.

PROVIDER LIMITATIONS
--------------------
AWS enforces the signed policy (exact key, content type, size range). Moto does
not: against Moto a client holding a grant could write to another key. That is
why steps 1-4 do not trust the policy, and why `S3_ENDPOINT_URL` is refused in
production. Moto behaviour is never evidence of AWS behaviour.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

import aws_resources
import ownership
import source_store
import video_repo

logger = logging.getLogger(__name__)

# A finalize request holds the upload for this long; after it, another request
# (a client retry) may take over. The copy is idempotent, so a takeover is safe.
FINALIZE_LEASE = timedelta(seconds=120)
# Finalization may start this long after the grant expires (an upload that
# completed just before expiry must still be finalizable).
FINALIZE_GRACE = timedelta(minutes=10)
# A finalization stuck this long is failed by the sweep and its objects removed.
STUCK_FINALIZING = timedelta(minutes=30)

ORIGINAL_NAME_MAX = 255


class UploadError(RuntimeError):
    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value):
    if value is not None and getattr(value, "tzinfo", None) is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def display_name(filename: str) -> str:
    """The client filename reduced to display metadata (never a path)."""
    name = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    return name[:ORIGINAL_NAME_MAX] or "video"


async def start(
    *, owner: str, project_id: str, filename: str, size_bytes: int, extension: str
) -> tuple[dict, dict]:
    """Create a pending upload and its presigned grant.

    The caller has already proven `owner` owns `project_id` and that it is
    active. Returns (video record, {"url", "fields", "expires_at", "max_bytes"}).
    """
    from config import get_settings
    from pymongo.errors import DuplicateKeyError

    settings = get_settings()
    content_type = source_store.content_type_for(extension)
    expires_at = _now() + timedelta(seconds=settings.upload_url_ttl_seconds)
    upload_id = uuid.uuid4().hex

    # Server-minted 64-bit id; the unique index still rejects a collision and
    # a fresh id is drawn (defect D-10).
    for _ in range(5):
        video_id = ownership.new_video_id()
        staging_key = aws_resources.incoming_key(video_id, upload_id)
        try:
            record = await video_repo.record_video(
                video_id=video_id,
                owner=owner,
                stored_filename=f"{video_id}.{extension}",
                original_filename=display_name(filename),
                extension=extension,
                size_bytes=None,
                project_id=project_id,
                extra={
                    "content_type": content_type,
                    "upload": {
                        "state": "pending",
                        "upload_id": upload_id,
                        "staging_bucket": aws_resources.media_bucket(),
                        "staging_key": staging_key,
                        "declared_size": int(size_bytes),
                        "expires_at": expires_at,
                        "staging_purged": False,
                    },
                },
            )
            break
        except DuplicateKeyError:
            continue
    else:  # pragma: no cover - five collisions in a row
        raise UploadError(503, "store_unavailable", "Could not start the upload. Try again.")

    try:
        grant = await asyncio.to_thread(
            source_store.presign_upload,
            key=staging_key,
            content_type=content_type,
            # Sign the DECLARED size, not the global limit: storage refuses a
            # larger body up front (finalize still checks the exact size), so
            # a grant cannot be used to park up to the limit in staging.
            max_bytes=int(size_bytes),
            ttl_seconds=settings.upload_url_ttl_seconds,
        )
    except source_store.SourceStoreError:
        await video_repo.conditional_set(
            video_id, {"upload.state": "pending"},
            {"upload.state": "failed", "upload.reason": "grant_failed"},
        )
        raise UploadError(503, "storage_unavailable",
                          "Uploads are temporarily unavailable. Try again shortly.")
    return record, {
        **grant,
        "expires_at": expires_at,
        "max_bytes": settings.max_upload_bytes,
    }


async def finalize(record: dict, *, project_active: bool) -> dict:
    """Accept a staged upload as this video's source. Idempotent.

    Raises UploadError with a stable code on every refusal.
    """
    from config import get_settings

    video_id = record["video_id"]
    upload = record.get("upload") or {}
    state = upload.get("state")
    now = _now()

    if state == "complete":
        return record
    if state == "finalizing" and _aware(upload.get("finalize_started_at")) and \
            _aware(upload["finalize_started_at"]) > now - FINALIZE_LEASE:
        raise UploadError(409, "upload_finalizing", "The upload is already being finalized.")
    if state not in ("pending", "finalizing"):
        raise UploadError(409, "upload_not_pending",
                          "This upload can no longer be finalized. Start a new upload.")
    if _aware(upload.get("expires_at")) and _aware(upload["expires_at"]) + FINALIZE_GRACE < now:
        raise UploadError(409, "upload_expired", "This upload expired. Start a new upload.")

    if not project_active:
        await cancel(record, reason="project_archived")
        raise UploadError(409, "project_archived",
                          "This project is archived. Restore it before uploading videos.")

    token = uuid.uuid4().hex
    claimed = await video_repo.conditional_set(
        video_id,
        {"upload.state": state, "upload.finalize_token": upload.get("finalize_token")},
        {"upload.state": "finalizing", "upload.finalize_token": token,
         "upload.finalize_started_at": now},
    )
    if claimed is None:
        raise UploadError(409, "upload_finalizing", "The upload is already being finalized.")

    bucket = upload["staging_bucket"]
    staging_key = upload["staging_key"]
    declared = int(upload.get("declared_size") or 0)
    limit = get_settings().max_upload_bytes

    async def reject(code: str, detail: str, status: int = 422) -> UploadError:
        await video_repo.conditional_set(
            video_id, {"upload.finalize_token": token},
            {"upload.state": "failed", "upload.reason": code},
        )
        await asyncio.to_thread(source_store.delete_key, bucket, staging_key)
        return UploadError(status, code, detail)

    async def release_for_retry() -> None:
        await video_repo.conditional_set(
            video_id, {"upload.finalize_token": token},
            {"upload.state": "pending", "upload.finalize_token": None},
        )

    try:
        meta = await asyncio.to_thread(source_store.head, bucket, staging_key)
    except source_store.SourceStoreError:
        await release_for_retry()
        raise UploadError(503, "storage_unavailable",
                          "The upload could not be checked. Try again shortly.")
    if meta is None:
        await release_for_retry()
        raise UploadError(409, "upload_missing",
                          "The file has not arrived in storage yet. Finish the upload, then retry.")
    size = int(meta.get("ContentLength") or 0)
    if size <= 0:
        raise await reject("upload_empty", "The uploaded file is empty.")
    if size > limit:
        raise await reject("upload_too_large",
                           f"The file exceeds the maximum upload size of {limit} bytes.", 413)
    if size != declared:
        raise await reject("upload_size_mismatch",
                           "The stored file is not the size that was declared. Upload it again.")

    dest_key = aws_resources.source_key(video_id, record["extension"])
    try:
        final = await asyncio.to_thread(
            source_store.finalize_copy,
            bucket=bucket, staging_key=staging_key, dest_key=dest_key,
            etag=str(meta["ETag"]), size_bytes=size,
            content_type=record.get("content_type") or "application/octet-stream",
        )
    except source_store.UploadRejected as exc:
        raise await reject("upload_changed", str(exc), 409)
    except source_store.SourceStoreError:
        await release_for_retry()
        raise UploadError(503, "storage_unavailable",
                          "The upload could not be finalized. Try again shortly.")

    completed = await video_repo.conditional_set(
        video_id,
        {"upload.finalize_token": token, "upload.state": "finalizing"},
        {
            "upload.state": "complete",
            "upload.completed_at": _now(),
            "s3_bucket": final.bucket,
            "s3_key": final.key,
            "s3_etag": final.etag,
            "s3_version_id": final.version_id,
            "size_bytes": final.size_bytes,
        },
    )
    if completed is None:
        # Taken over (a slow request past its lease). The other finalization
        # writes the same destination; leave the objects for it.
        raise UploadError(409, "upload_finalizing", "The upload is already being finalized.")

    if await asyncio.to_thread(source_store.delete_key, bucket, staging_key):
        await video_repo.conditional_set(video_id, {}, {"upload.staging_purged": True})
    logger.info("Finalized upload for %s (%d bytes)", video_id, final.size_bytes)
    return await video_repo.get_video(video_id)


async def cancel(record: dict, *, reason: str = "cancelled") -> dict | None:
    """Abandon a PENDING upload. Never touches a finalized source."""
    upload = record.get("upload") or {}
    updated = await video_repo.conditional_set(
        record["video_id"], {"upload.state": "pending"},
        {"upload.state": "cancelled", "upload.reason": reason},
    )
    if updated is not None:
        # A POST may still land until the grant expires; the sweep deletes the
        # staging key again after expiry, and a lifecycle rule backs that up.
        await asyncio.to_thread(
            source_store.delete_key, upload.get("staging_bucket"), upload.get("staging_key")
        )
    return updated


async def sweep(now: datetime | None = None, limit: int = 100) -> dict:
    """Expire pending uploads, fail stuck finalizations, purge staging leftovers."""
    now = now or _now()
    counts = {"expired": 0, "stuck_failed": 0, "purged": 0}
    col = await video_repo._collection()  # noqa: SLF001 - same package

    cursor = col.find({"upload.state": "pending",
                       "upload.expires_at": {"$lt": now - FINALIZE_GRACE}}).limit(limit)
    async for record in cursor:
        if await video_repo.conditional_set(
            record["video_id"], {"upload.state": "pending"},
            {"upload.state": "expired", "upload.reason": "expired"},
        ):
            counts["expired"] += 1

    cursor = col.find({"upload.state": "finalizing",
                       "upload.finalize_started_at": {"$lt": now - STUCK_FINALIZING}}).limit(limit)
    async for record in cursor:
        upload = record.get("upload") or {}
        failed = await video_repo.conditional_set(
            record["video_id"],
            {"upload.state": "finalizing", "upload.finalize_token": upload.get("finalize_token")},
            {"upload.state": "failed", "upload.reason": "finalize_stuck"},
        )
        if failed:
            # The record never reached `complete`, so the copy (if any) is an
            # orphan no route can reach. Removing it bounds the leak.
            await asyncio.to_thread(
                source_store.delete_key, upload.get("staging_bucket"),
                aws_resources.source_key(record["video_id"], record.get("extension") or "mp4"),
            )
            counts["stuck_failed"] += 1

    # Staging keys of settled uploads, once their grant can no longer be used.
    cursor = col.find({
        "upload.state": {"$in": ["complete", "cancelled", "expired", "failed"]},
        "upload.staging_purged": False,
        "upload.expires_at": {"$lt": now - FINALIZE_GRACE},
    }).limit(limit)
    async for record in cursor:
        upload = record.get("upload") or {}
        if await asyncio.to_thread(
            source_store.delete_key, upload.get("staging_bucket"), upload.get("staging_key")
        ):
            await video_repo.conditional_set(
                record["video_id"], {"upload.staging_purged": False},
                {"upload.staging_purged": True},
            )
            counts["purged"] += 1
    return counts


__all__ = ("UploadError", "cancel", "display_name", "finalize", "start", "sweep")
