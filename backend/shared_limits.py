"""Rate limits shared by every API process (upgrade Phase 11, ADR 0017).

The per-process `limits` MemoryStorage multiplied every limit by the number
of API processes. This keeps the counters in MongoDB instead:

* FIXED windows of the limit's length. One document per (bucket, window),
  incremented atomically with `$inc` and upsert, so concurrent requests on
  any process count exactly once each (tested on real MongoDB).
* Keys are SHA-256 hashes: no IP address or login identifier is stored.
* A TTL index removes a window's document after it ends.

Trade-off, stated: a fixed window allows up to 2x the limit across a window
boundary (the moving window it replaces did not). The per-account throttle
and the per-address limits remain small, so the burst bound is small too.

If MongoDB is unreachable the caller falls back to the in-process limiter
for that request (logged): degraded, never unlimited.
"""

from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime, timedelta, timezone

from limits import RateLimitItem
from pymongo import ReturnDocument

from db import get_database

logger = logging.getLogger(__name__)

COLLECTION = "rate_limits"


async def ensure_indexes(database=None) -> None:
    if database is None:
        database = await get_database()
    await database[COLLECTION].create_index("expires_at", expireAfterSeconds=0, name="ttl")


def _key(item: RateLimitItem, parts: tuple[str, ...], window_start: int) -> str:
    raw = "|".join((*parts, str(item), str(window_start)))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _window(item: RateLimitItem, now: float) -> tuple[int, int]:
    length = int(item.get_expiry())
    start = int(now // length) * length
    return start, start + length


async def hit(item: RateLimitItem, *parts: str) -> tuple[bool, int]:
    """Count one request. Returns (allowed, epoch second the window resets)."""
    now = time.time()
    start, end = _window(item, now)
    database = await get_database()
    doc = await database[COLLECTION].find_one_and_update(
        {"_id": _key(item, parts, start)},
        {"$inc": {"n": 1},
         "$setOnInsert": {"expires_at": datetime.fromtimestamp(end, timezone.utc) + timedelta(seconds=5)}},
        upsert=True, return_document=ReturnDocument.AFTER,
    )
    return int(doc["n"]) <= item.amount, end


async def test(item: RateLimitItem, *parts: str) -> bool:
    """True if another request would be allowed (does not count it)."""
    start, _ = _window(item, time.time())
    database = await get_database()
    doc = await database[COLLECTION].find_one({"_id": _key(item, parts, start)})
    return doc is None or int(doc.get("n") or 0) < item.amount


__all__ = ("COLLECTION", "ensure_indexes", "hit", "test")
