"""Per-frame analysis results, in MongoDB (upgrade Phase 3, ADR 0009).

THE ONLY READER AND WRITER OF FRAME RESULTS
-------------------------------------------
Until Phase 3 frame rows lived in the DynamoDB `NovaFlowFrames` table, keyed
`(video_id, frame_number)`. That key had no room for an analysis attempt, so a
re-run overwrote the rows behind a result that was still being shown, and a
failed retry left the previous good result half-destroyed (Checkpoint A
defect D-2). Rows now live in `novaflow.analysis_frames`, keyed

    (video_id, attempt, frame_number)        unique

and a video's published result is whichever attempt its video record names in
`published_attempt`. That pointer is written by the same fenced transition
that marks the job `completed`, so publication is one conditional write in one
store - a failed, cancelled or stale attempt can write as many rows as it
likes and none of them is ever read as the result.

Every read takes the owner and puts it in the query, so a frame cannot be read
through an id alone (CLAUDE.md section 5, "check ownership").

ROW SHAPE
---------
    video_id, owner, attempt, frame_number
    timestamp            sampling time in seconds (float)
    s3_bucket, s3_key    the frame JPEG actually sent to the model
    width, height        that JPEG's pixel size
    status               pending_audit | audited | audit_failed
    detections           validated findings; empty unless audited
    scene_description, recommendation, discarded_entries
    failure_code         why a frame failed (safe, short); absent when audited
    stop_reason          the provider's stop reason, when reported
    usage                {"input_tokens", "output_tokens"} when reported
    provider_calls       inference requests made for this frame (billed or not)
    provider             "bedrock" | "fixture"
    model_id, prompt_version, schema_version, policy_version
    fingerprint          the reuse-compatibility identity (see pipeline)
    reused_from_attempt  set when the result was carried over, not re-billed

Detections keep the established keys (`category`, `description`,
`risk_level`, `confidence`, `bounding_box`) so remediation and verification
read them exactly as they read DynamoDB rows. `confidence` is the MODEL'S
OWN, uncalibrated figure.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from db import get_database

logger = logging.getLogger(__name__)

COLLECTION = "analysis_frames"

STATUS_PENDING = "pending_audit"
STATUS_AUDITED = "audited"
STATUS_FAILED = "audit_failed"

# A page of frame rows. Videos are capped at MAX_FRAMES_PER_VIDEO (120 by
# default), so one page normally holds a whole result; callers still page.
MAX_PAGE = 200


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _collection():
    database = await get_database()
    return database[COLLECTION]


async def ensure_indexes() -> None:
    col = await _collection()
    await col.create_index(
        [("video_id", 1), ("attempt", 1), ("frame_number", 1)],
        unique=True,
        name="video_attempt_frame",
    )
    # Owner-scoped reads of one attempt, in frame order.
    await col.create_index(
        [("owner", 1), ("video_id", 1), ("attempt", 1), ("frame_number", 1)],
        name="owner_video_attempt_frame",
    )
    # Recovery reuse lookup.
    await col.create_index(
        [("video_id", 1), ("fingerprint", 1), ("status", 1)],
        name="video_fingerprint_status",
    )


# ---------------------------------------------------------------------------
# Writes (worker only)
# ---------------------------------------------------------------------------

async def register_frame(
    *,
    video_id: str,
    owner: str,
    attempt: int,
    frame_number: int,
    timestamp: float,
    s3_bucket: str,
    s3_key: str,
    width: int | None,
    height: int | None,
    fingerprint: str,
    sample_reason: str = "fixed",
) -> None:
    """Record an extracted frame as pending. Idempotent per (video, attempt, frame)."""
    col = await _collection()
    now = _now()
    await col.update_one(
        {"video_id": video_id, "attempt": int(attempt), "frame_number": int(frame_number)},
        {
            "$set": {
                "owner": owner,
                "timestamp": float(timestamp),
                "s3_bucket": s3_bucket,
                "s3_key": s3_key,
                "width": width,
                "height": height,
                "fingerprint": fingerprint,
                "sample_reason": sample_reason,
                "updated_at": now,
            },
            "$setOnInsert": {
                "status": STATUS_PENDING,
                "detections": [],
                "created_at": now,
            },
        },
        upsert=True,
    )


async def record_result(
    video_id: str, attempt: int, frame_number: int, fields: dict[str, Any]
) -> bool:
    """Move one pending frame to its terminal state.

    Conditional on the frame still being pending, so a frame is written once:
    a duplicate writer (two tasks, or a stale worker of the same attempt) gets
    False and must not count the frame twice.
    """
    status = fields.get("status")
    if status not in (STATUS_AUDITED, STATUS_FAILED):
        raise ValueError("a frame result must be audited or audit_failed")
    if status == STATUS_FAILED:
        # A failure can never carry findings (it must not read as "clean").
        fields = {**fields, "detections": []}
    col = await _collection()
    result = await col.update_one(
        {
            "video_id": video_id,
            "attempt": int(attempt),
            "frame_number": int(frame_number),
            "status": STATUS_PENDING,
        },
        {"$set": {**fields, "updated_at": _now()}},
    )
    return getattr(result, "modified_count", 0) == 1


# ---------------------------------------------------------------------------
# Worker reads
# ---------------------------------------------------------------------------

async def attempt_frames(video_id: str, attempt: int) -> list[dict]:
    """Every row of one attempt, in frame order. Unbounded by design.

    Not paged with a stop-after-N-pages guard: the pre-Phase-3 reader stopped
    after 50 pages and carried on, so a long batch could reach `completed`
    with frames never read (defect D-9). The row count is bounded upstream by
    MAX_FRAMES_PER_VIDEO.
    """
    col = await _collection()
    cursor = col.find({"video_id": video_id, "attempt": int(attempt)}).sort(
        "frame_number", 1
    )
    return [doc async for doc in cursor]


async def attempt_counts(video_id: str, attempt: int) -> dict[str, int]:
    col = await _collection()
    base = {"video_id": video_id, "attempt": int(attempt)}
    counts = {
        "total": await col.count_documents(base),
        "audited": await col.count_documents({**base, "status": STATUS_AUDITED}),
        "failed": await col.count_documents({**base, "status": STATUS_FAILED}),
    }
    counts["pending"] = counts["total"] - counts["audited"] - counts["failed"]
    return counts


async def find_reusable(
    video_id: str, fingerprint: str, before_attempt: int, after_attempt: int = 0
) -> dict | None:
    """A validated result from an earlier, UNPUBLISHED attempt with an
    identical input identity.

    Reuse exists to avoid re-billing work an interrupted or failed attempt
    already did; it is not a cache. So only attempts newer than the published
    one (`after_attempt`) qualify - an explicit retry of a finished analysis
    re-analyses every frame. Only `audited` rows qualify: a failed, truncated
    or malformed response is stored as `audit_failed` and is never reused.
    """
    col = await _collection()
    cursor = col.find(
        {
            "video_id": video_id,
            "fingerprint": fingerprint,
            "status": STATUS_AUDITED,
            "$and": [
                {"attempt": {"$lt": int(before_attempt)}},
                {"attempt": {"$gt": int(after_attempt)}},
            ],
        }
    ).sort("attempt", -1).limit(1)
    async for doc in cursor:
        return doc
    return None


async def delete_attempts_except(video_id: str, keep: set[int]) -> list[dict]:
    """Delete rows of every attempt not in `keep`; return the deleted rows' keys.

    Called after a new attempt is published, so superseded attempts do not
    accumulate. The caller removes the returned frame objects from S3.
    """
    col = await _collection()
    query = {"video_id": video_id, "attempt": {"$nin": sorted(int(a) for a in keep)}}
    victims = [
        {"s3_bucket": d.get("s3_bucket"), "s3_key": d.get("s3_key")}
        async for d in col.find(query)
    ]
    await col.delete_many(query)
    return victims


async def delete_attempts_before(video_id: str, attempt: int) -> list[dict]:
    """Delete rows of attempts strictly older than `attempt`; return their keys."""
    col = await _collection()
    query = {"video_id": video_id, "attempt": {"$lt": int(attempt)}}
    victims = [{"s3_bucket": d.get("s3_bucket"), "s3_key": d.get("s3_key")}
               async for d in col.find(query)]
    await col.delete_many(query)
    return victims


# ---------------------------------------------------------------------------
# Owner-scoped reads (API, remediation, verification)
# ---------------------------------------------------------------------------

async def get_frame(video_id: str, owner: str, attempt: int, frame_number: int) -> dict | None:
    col = await _collection()
    return await col.find_one(
        {
            "video_id": video_id,
            "owner": owner,
            "attempt": int(attempt),
            "frame_number": int(frame_number),
        }
    )


async def list_frames(
    video_id: str,
    owner: str,
    attempt: int,
    *,
    after_frame: int | None = None,
    limit: int = MAX_PAGE,
) -> tuple[list[dict], int | None]:
    """One page of an attempt's rows in frame order, plus the next cursor.

    The cursor is the last frame number returned; `None` means there is no
    further page. A page is fetched with limit+1 so "more exists" is known
    exactly rather than guessed from a short page.
    """
    limit = max(1, min(int(limit), MAX_PAGE))
    query: dict[str, Any] = {
        "video_id": video_id,
        "owner": owner,
        "attempt": int(attempt),
    }
    if after_frame is not None:
        query["frame_number"] = {"$gt": int(after_frame)}
    col = await _collection()
    cursor = col.find(query).sort("frame_number", 1).limit(limit + 1)
    rows = [doc async for doc in cursor]
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = int(rows[-1]["frame_number"]) if more and rows else None
    return rows, next_cursor


async def all_frames(video_id: str, owner: str, attempt: int) -> list[dict]:
    """Every row of an owner's attempt, following the cursor to the end."""
    rows: list[dict] = []
    cursor = None
    while True:
        page, cursor = await list_frames(video_id, owner, attempt, after_frame=cursor)
        rows.extend(page)
        if cursor is None:
            return rows


async def first_frame(video_id: str, owner: str, attempt: int) -> dict | None:
    page, _ = await list_frames(video_id, owner, attempt, limit=1)
    return page[0] if page else None


async def published_item(video_id: str, owner: str, frame_number: int) -> dict | None:
    """One frame of the video's PUBLISHED attempt, in the legacy item shape.

    The single way remediation and verification address a finding, so every
    consumer reads the same attempt the findings page shows. None when the
    video has no published result or no such frame.
    """
    import video_repo

    try:
        record = await video_repo.get_video(video_id)
    except video_repo.OwnershipUnknown:
        return None
    if record.get("owner") != owner or record.get("published_attempt") is None:
        return None
    doc = await get_frame(video_id, owner, int(record["published_attempt"]), frame_number)
    return as_item(doc) if doc is not None else None


async def published_items(video_id: str, owner: str) -> tuple[dict | None, list[dict]]:
    """(video record, every frame of its published attempt). ([], when none)."""
    import video_repo

    try:
        record = await video_repo.get_video(video_id)
    except video_repo.OwnershipUnknown:
        return None, []
    if record.get("owner") != owner or record.get("published_attempt") is None:
        return record, []
    rows = await all_frames(video_id, owner, int(record["published_attempt"]))
    return record, [as_item(r) for r in rows]


def as_item(doc: dict) -> dict:
    """A row in the shape remediation and verification were written against."""
    return {
        "video_id": doc.get("video_id"),
        "frame_number": doc.get("frame_number"),
        "timestamp": doc.get("timestamp"),
        "status": doc.get("status"),
        "detections": list(doc.get("detections") or []),
        "attempt": doc.get("attempt"),
    }


__all__ = (
    "COLLECTION",
    "STATUS_AUDITED",
    "STATUS_FAILED",
    "STATUS_PENDING",
    "all_frames",
    "as_item",
    "attempt_counts",
    "attempt_frames",
    "delete_attempts_except",
    "ensure_indexes",
    "find_reusable",
    "first_frame",
    "get_frame",
    "list_frames",
    "record_result",
    "register_frame",
)
