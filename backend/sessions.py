"""Server-side browser sessions (upgrade Phase 2, ADR 0007).

A session is a random 256-bit value held by the browser in an HttpOnly cookie.
MongoDB stores only its SHA-256 digest, so a copy of the `sessions` collection
cannot be replayed as a cookie. Every authenticated request looks the session
up and checks, in code, that it is:

* not revoked (logout),
* inside its absolute lifetime (never extended by activity),
* inside its idle lifetime, and
* issued under the account's CURRENT `auth_epoch`.

`auth_epoch` is the security epoch on the user record. A password change or
"sign out other sessions" increments it with a conditional write, which
invalidates every session issued before - including one a concurrent login
created from the old password after the change had read the record (that
login records the epoch it read, which is now stale). Revoking session
documents alone could not close that race.

The TTL index on `expires_at` only deletes old records; it is never what makes
an expired session invalid, because TTL deletion runs about once a minute.

Idle tracking: `last_seen_at` is written at most once per
`ACTIVITY_WRITE_INTERVAL`, so the recorded activity can lag real activity by up
to that interval. A session therefore expires between `idle - interval` and
`idle` after the user's real last request (23 h 50 min to 24 h by default),
never later.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo.errors import PyMongoError

from config import get_settings
from db import get_database

logger = logging.getLogger(__name__)

COLLECTION = "sessions"
ACTIVITY_WRITE_INTERVAL = timedelta(minutes=10)

# 32 random bytes, base64url without padding: 43 characters.
_TOKEN_BYTES = 32
_TOKEN_MAX_LENGTH = 64


class SessionStoreUnavailable(Exception):
    """MongoDB could not answer. Never a reason to treat the caller as signed
    out: the route layer answers 503, not 401."""


@dataclass(frozen=True)
class Session:
    id: str
    username: str
    csrf_token: str
    expires_at: datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    # The driver returns naive datetimes that are UTC (see video_repo._aware).
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _plausible_token(token: object) -> bool:
    # Bounded before hashing or querying: a cookie is attacker-controlled.
    return (
        isinstance(token, str)
        and 0 < len(token) <= _TOKEN_MAX_LENGTH
        and token.isascii()
    )


async def ensure_indexes(database=None) -> None:
    database = database if database is not None else await get_database()
    collection = database[COLLECTION]
    await collection.create_index("token_hash", unique=True)
    await collection.create_index("username")
    # Cleanup only; validity is always checked in code.
    await collection.create_index("expires_at", expireAfterSeconds=0)


async def create(username: str, auth_epoch: int) -> tuple[str, Session]:
    """Store a new session and return (raw token for the cookie, session).

    Always a NEW random value: a session id is never accepted from the client,
    which is what prevents session fixation.
    """
    settings = get_settings()
    now = _now()
    token = secrets.token_urlsafe(_TOKEN_BYTES)
    csrf_token = secrets.token_urlsafe(_TOKEN_BYTES)
    expires_at = now + timedelta(minutes=settings.session_absolute_minutes)
    document = {
        "_id": ObjectId(),
        "token_hash": token_digest(token),
        "username": username,
        "auth_epoch": auth_epoch,
        "csrf_token": csrf_token,
        "created_at": now,
        "last_seen_at": now,
        "expires_at": expires_at,
        "revoked_at": None,
    }
    try:
        database = await get_database()
        result = await database[COLLECTION].insert_one(document)
    except PyMongoError as exc:
        raise SessionStoreUnavailable() from exc
    return token, Session(str(result.inserted_id), username, csrf_token, expires_at)


def _active_document(document: dict | None, user: dict | None) -> bool:
    if document is None or user is None:
        return False
    settings = get_settings()
    now = _now()
    if document.get("revoked_at") is not None:
        return False
    expires_at = _aware(document.get("expires_at"))
    if expires_at is None or now >= expires_at:
        return False
    last_seen = _aware(document.get("last_seen_at"))
    if last_seen is None or now >= last_seen + timedelta(
        minutes=settings.session_idle_minutes
    ):
        return False
    return document.get("auth_epoch") == user.get("auth_epoch", 0)


async def resolve(token: object) -> tuple[Session, dict] | None:
    """Return (session, user record) for a valid token, or None.

    Raises SessionStoreUnavailable when MongoDB cannot answer.
    """
    if not _plausible_token(token):
        return None
    try:
        database = await get_database()
        document = await database[COLLECTION].find_one(
            {"token_hash": token_digest(token)}  # type: ignore[arg-type]
        )
        user = None
        if document is not None:
            user = await database["users"].find_one({"username": document["username"]})
        if not _active_document(document, user):
            return None
        now = _now()
        last_seen = _aware(document["last_seen_at"])
        if now - last_seen >= ACTIVITY_WRITE_INTERVAL:
            # Conditional on the value we read, so concurrent requests write
            # once. A lost race is harmless: someone else recorded activity.
            await database[COLLECTION].update_one(
                {"_id": document["_id"], "last_seen_at": document["last_seen_at"]},
                {"$set": {"last_seen_at": now}},
            )
    except PyMongoError as exc:
        raise SessionStoreUnavailable() from exc
    session = Session(
        str(document["_id"]),
        document["username"],
        document["csrf_token"],
        _aware(document["expires_at"]),
    )
    return session, user


async def is_active(session_id: str) -> bool:
    """True while the session that minted a media token is still valid."""
    try:
        object_id = ObjectId(session_id)
    except (InvalidId, TypeError):
        return False
    try:
        database = await get_database()
        document = await database[COLLECTION].find_one({"_id": object_id})
        user = None
        if document is not None:
            user = await database["users"].find_one({"username": document["username"]})
        return _active_document(document, user)
    except PyMongoError as exc:
        raise SessionStoreUnavailable() from exc


async def revoke(session_id: str) -> None:
    """Mark one session revoked. Idempotent."""
    try:
        object_id = ObjectId(session_id)
    except (InvalidId, TypeError):
        return
    try:
        database = await get_database()
        await database[COLLECTION].update_one(
            {"_id": object_id, "revoked_at": None}, {"$set": {"revoked_at": _now()}}
        )
    except PyMongoError as exc:
        raise SessionStoreUnavailable() from exc


async def revoke_all(username: str) -> None:
    """Mark every session of an account revoked.

    Housekeeping only: the epoch increment that precedes it is what actually
    invalidates them, so a failure here is logged, not raised.
    """
    try:
        database = await get_database()
        await database[COLLECTION].update_many(
            {"username": username, "revoked_at": None}, {"$set": {"revoked_at": _now()}}
        )
    except PyMongoError:
        logger.warning("Could not mark old sessions revoked; the epoch already invalidates them")


async def count_active(username: str, auth_epoch: int) -> int:
    now = _now()
    settings = get_settings()
    try:
        database = await get_database()
        return await database[COLLECTION].count_documents(
            {
                "username": username,
                "auth_epoch": auth_epoch,
                "revoked_at": None,
                "expires_at": {"$gt": now},
                "last_seen_at": {"$gt": now - timedelta(minutes=settings.session_idle_minutes)},
            }
        )
    except PyMongoError as exc:
        raise SessionStoreUnavailable() from exc
