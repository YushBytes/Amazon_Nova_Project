"""Per-account cap on active analyses, enforced atomically (upgrade Phase 3).

A count-then-insert ("how many jobs does this account have? fewer than 3?
then queue") is a race: two API processes can both count 2 and both queue.
Instead each active job holds one of N numbered SLOTS, and a slot is a
document under a UNIQUE index on (owner, slot). Taking a slot is an insert; the
database rejects the second insert of the same (owner, slot) whichever process
sends it, so at most N slots exist per account - no transaction and no replica
set required (CI's mongo:7 is a standalone server).

FENCING A SLOT TO ITS JOB (time-independent)
--------------------------------------------
A slot is taken BEFORE its job is written `queued`, and a release can be
missed (a crash between a terminal write and the delete), so acquisition also
RECONCILES slots whose holder is not running. Deciding "not running" by the
holder's state alone is unsafe: a submission that took its slot but has not
yet written `queued` - however long it stalls - looks idle, and freeing its
slot would let it queue anyway, over the cap.

So each slot carries a random `token`, and both sides finish with a
conditional write on the HOLDER'S VIDEO RECORD:

* the submission writes `queued` + `slot_token=<token>` only if
  `slot_revoked != <token>` (`pipeline.submit`);
* reconciliation first writes `slot_revoked=<token>` only if
  `slot_token != <token>`, and deletes the slot only if that succeeded.

MongoDB applies the two to one document in some order; whichever lands first
makes the other match nothing. Either the job is queued and keeps its slot,
or the slot is revoked and the stalled submission is refused - never both.
Terminal transitions clear `slot_token`, so a slot left behind after a job
ended stays revocable. `RECONCILE_GRACE` only avoids revoking a slot that is
seconds old and about to be used; correctness no longer depends on it.

GLOBAL POOL (upgrade Phase 12)
------------------------------
`MAX_QUEUED_JOBS` is the same mechanism under the reserved owner
`GLOBAL_OWNER`: a submission takes an account slot AND a global slot with the
SAME token, so one `slot_token` on the video fences both, and `release` frees
both. Acquisition reads a pool once (occupied slots, then stale holders and
their videos in one query each), so a full pool of hundreds of slots costs a
few queries, not one per slot.
"""

from __future__ import annotations

import logging
import random
import uuid
from datetime import datetime, timedelta, timezone

from pymongo.errors import DuplicateKeyError

from db import get_database

logger = logging.getLogger(__name__)

COLLECTION = "job_slots"
# Reserved owner for the global pool. Account keys never contain a NUL byte.
GLOBAL_OWNER = "\x00global"

# Optimisation only (see the module docstring): fresher slots are left alone
# so an in-flight submission is not needlessly refused.
RECONCILE_GRACE = timedelta(seconds=60)


class QuotaExceeded(RuntimeError):
    def __init__(self, limit: int):
        super().__init__(
            f"You already have {limit} analyses queued or running. Wait for one "
            f"to finish, or cancel one, before starting another."
        )
        self.limit = limit


async def _collection():
    database = await get_database()
    return database[COLLECTION]


async def ensure_indexes() -> None:
    col = await _collection()
    await col.create_index([("owner", 1), ("slot", 1)], unique=True, name="owner_slot")
    await col.create_index([("video_id", 1)], name="slot_video")


async def _require_index(col) -> None:
    """Fail closed: without the unique index the cap is not atomic.

    Startup initialization normally creates it, but that step is best effort
    (it must not stop the API booting while MongoDB is briefly away). So every
    acquisition re-asserts it - `createIndexes` on an existing identical index
    is a cheap no-op, and submissions are rare - and if it cannot be created
    the acquisition fails rather than admitting unbounded work.
    """
    await col.create_index([("owner", 1), ("slot", 1)], unique=True, name="owner_slot")


def _aware(value):
    if value is not None and getattr(value, "tzinfo", None) is None:
        return value.replace(tzinfo=timezone.utc)
    return value


async def _revoke(holder: dict) -> bool:
    """Free one slot, fenced against its job ever being queued with it."""
    database = await get_database()
    token = holder.get("token")
    video_id = holder.get("video_id")
    if token and video_id:
        result = await database["videos"].update_one(
            {"video_id": video_id, "slot_token": {"$ne": token}},
            {"$set": {"slot_revoked": token}},
        )
        if getattr(result, "matched_count", 0) != 1:
            # Either the job holds this slot (slot_token == token: it is
            # running, keep it) or the video record no longer exists.
            if await database["videos"].find_one({"video_id": video_id}) is not None:
                return False
    col = await _collection()
    # The video is now fenced against this token, so its twin in the other
    # pool (account <-> global) is just as dead: free both.
    query = {"video_id": video_id, "token": token} if token and video_id else {"_id": holder["_id"]}
    deleted = await col.delete_many(query)
    if getattr(deleted, "deleted_count", 0) >= 1:
        logger.info("Freed a stale analysis slot")
        return True
    return False


async def _reclaim(col, owner: str) -> list[int]:
    """Revoke stale holders in `owner`'s pool; return the slots freed.

    A holder whose job still carries its token is running and is skipped,
    decided from ONE batched read of the holders' video records.
    """
    cutoff = datetime.now(timezone.utc) - RECONCILE_GRACE
    holders = []
    async for holder in col.find({"owner": owner}):
        acquired = _aware(holder.get("acquired_at"))
        if acquired is None or acquired <= cutoff:
            holders.append(holder)
    if not holders:
        return []
    database = await get_database()
    held = set()
    async for video in database["videos"].find(
            {"video_id": {"$in": [h.get("video_id") for h in holders]}}):
        held.add((video.get("video_id"), video.get("slot_token")))
    freed = []
    for holder in holders:
        if (holder.get("video_id"), holder.get("token")) in held:
            continue
        if await _revoke(holder):
            freed.append(int(holder["slot"]))
    return freed


async def acquire(owner: str, video_id: str, limit: int, token: str | None = None) -> str:
    """Take a free slot for `video_id`; return its token. Idempotent per video.

    `token` lets a second pool (the global one) share the account slot's
    token, so the job's single `slot_token` fences both.

    Raises:
        QuotaExceeded: every slot is held by a job that may still use it.
    """
    col = await _collection()
    await _require_index(col)
    existing = await col.find_one({"owner": owner, "video_id": video_id})
    if existing is not None and existing.get("token"):
        return str(existing["token"])

    token = token or uuid.uuid4().hex
    occupied = set()
    async for doc in col.find({"owner": owner}):
        occupied.add(int(doc["slot"]))
    free = [s for s in range(limit) if s not in occupied]
    random.shuffle(free)  # concurrent submitters rarely race for one slot
    for reclaim in (False, True):
        candidates = [s for s in await _reclaim(col, owner) if s < limit] if reclaim else free
        for slot in candidates:
            try:
                await col.insert_one(
                    {"owner": owner, "slot": slot, "video_id": video_id, "token": token,
                     "acquired_at": datetime.now(timezone.utc)}
                )
                return token
            except DuplicateKeyError:
                continue  # another submission took it first
    raise QuotaExceeded(limit)


async def release(owner: str | None, video_id: str, token: str | None = None) -> None:
    """Free whatever slot this video holds (or exactly `token`). Idempotent."""
    col = await _collection()
    query: dict = {"video_id": video_id}
    if owner:
        query["owner"] = {"$in": [owner, GLOBAL_OWNER]}
    if token:
        query["token"] = token
    await col.delete_many(query)


__all__ = ("COLLECTION", "GLOBAL_OWNER", "QuotaExceeded", "RECONCILE_GRACE", "acquire", "ensure_indexes", "release")
