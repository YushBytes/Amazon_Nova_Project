"""MongoDB persistence for projects (upgrade Phase 2, ADR 0006/0008).

Projects are private to their owner. A project migrated from the retired
DynamoDB marketplace keeps `legacy.agent_id`, and that agent may READ it -
never write it, and never a project created after the migration (new projects
have no `legacy` field at all).

Every query carries the authorization predicate itself (`owner`, or
`legacy.agent_id` for reads), so a record is never fetched first and checked
afterwards. Every mutation is one conditional `find_one_and_update` on
`{project_id, owner, lifecycle, revision}`: of two concurrent changes made from
the same revision exactly one matches, and the other learns why it lost.

Pagination is keyset (cursor) based on (sort key, project_id), which is stable
under inserts and costs the same on page 50 as on page 1.
"""

from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import datetime, timezone

from pymongo import ASCENDING, DESCENDING, ReturnDocument

from db import get_database

COLLECTION = "projects"
SCHEMA_VERSION = 1

ACTIVE = "active"
ARCHIVED = "archived"
LIFECYCLES = (ACTIVE, ARCHIVED)

SORT_UPDATED = "updated"
SORT_NAME = "name"
SORTS = (SORT_UPDATED, SORT_NAME)

SCOPE_OWNED = "owned"
SCOPE_ASSIGNED = "assigned"
SCOPES = (SCOPE_OWNED, SCOPE_ASSIGNED)

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 50
MAX_CURSOR_LENGTH = 512
MAX_QUERY_LENGTH = 100

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class InvalidCursor(ValueError):
    pass


def is_project_id(value: object) -> bool:
    return isinstance(value, str) and bool(_UUID_RE.fullmatch(value))


def _now() -> datetime:
    # Millisecond precision: MongoDB stores dates in milliseconds, and a cursor
    # must carry exactly the value the database will compare against.
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)


def _aware(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def name_key(name: str) -> str:
    return name.casefold()


async def ensure_indexes(database=None) -> None:
    database = database if database is not None else await get_database()
    c = database[COLLECTION]
    await c.create_index("project_id", unique=True)
    # Equality fields first (owner, lifecycle), then the sort key, then the
    # tie-breaker: listing, keyset paging and per-state counts all use a prefix.
    await c.create_index(
        [("owner", ASCENDING), ("lifecycle", ASCENDING),
         ("updated_at", DESCENDING), ("project_id", DESCENDING)],
        name="owner_lifecycle_updated",
    )
    await c.create_index(
        [("owner", ASCENDING), ("lifecycle", ASCENDING),
         ("name_key", ASCENDING), ("project_id", ASCENDING)],
        name="owner_lifecycle_name",
    )
    # Only migrated projects carry legacy.agent_id; partial keeps it tiny.
    await c.create_index(
        [("legacy.agent_id", ASCENDING), ("lifecycle", ASCENDING),
         ("updated_at", DESCENDING), ("project_id", DESCENDING)],
        name="legacy_agent",
        partialFilterExpression={"legacy.agent_id": {"$type": "string"}},
    )


def readable_by(username: str) -> dict:
    return {"$or": [{"owner": username}, {"legacy.agent_id": username}]}


def access_of(doc: dict, username: str) -> str:
    return "owner" if doc.get("owner") == username else "assigned"


async def create(owner: str, name: str, description: str, brand_names: list[str] | None = None) -> dict:
    now = _now()
    document = {
        "project_id": str(uuid.uuid4()),
        "owner": owner,
        "name": name,
        "name_key": name_key(name),
        "description": description,
        "brand_names": list(brand_names or []),
        "lifecycle": ACTIVE,
        "created_at": now,
        "updated_at": now,
        "archived_at": None,
        "revision": 1,
        "schema_version": SCHEMA_VERSION,
    }
    database = await get_database()
    await database[COLLECTION].insert_one(dict(document))
    return document


async def get_readable(project_id: str, username: str) -> dict | None:
    database = await get_database()
    return await database[COLLECTION].find_one(
        {"$and": [{"project_id": project_id}, readable_by(username)]}
    )


# --- cursors ----------------------------------------------------------------

def _encode_cursor(payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> dict:
    if len(cursor) > MAX_CURSOR_LENGTH:
        raise InvalidCursor("cursor too long")
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, UnicodeError):
        raise InvalidCursor("cursor is not readable")
    if not isinstance(payload, dict):
        raise InvalidCursor("cursor is not readable")
    return payload


def _query_fingerprint(q: str) -> str:
    return q.casefold()


async def list_page(
    username: str,
    *,
    scope: str,
    lifecycle: str,
    sort: str,
    q: str,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict], str | None]:
    """One page of the caller's projects, plus the cursor for the next page.

    The cursor records the filters it was issued for; a cursor replayed with
    different filters is refused rather than silently producing a page of a
    different list. It carries no authority: the owner predicate is always
    rebuilt from the session, so editing a cursor can only move within the
    caller's own projects.
    """
    base: dict = (
        {"owner": username, "lifecycle": lifecycle}
        if scope == SCOPE_OWNED
        else {"legacy.agent_id": username, "lifecycle": lifecycle}
    )
    clauses: list[dict] = [base]
    if q:
        # Escaped: the client can never supply a pattern or an operator.
        # Substring match on the casefolded name, inside the owner's index
        # prefix. Cost is linear in that one owner's project count.
        clauses.append({"name_key": {"$regex": re.escape(_query_fingerprint(q))}})

    filters = {"scope": scope, "lifecycle": lifecycle, "sort": sort,
               "q": _query_fingerprint(q)}
    if cursor:
        payload = _decode_cursor(cursor)
        if payload.get("f") != filters:
            raise InvalidCursor("cursor does not match these filters")
        last_id = payload.get("id")
        if not is_project_id(last_id):
            raise InvalidCursor("cursor is not readable")
        if sort == SORT_UPDATED:
            try:
                last = datetime.fromtimestamp(int(payload.get("k")) / 1000, tz=timezone.utc)
            except (TypeError, ValueError, OverflowError, OSError):
                raise InvalidCursor("cursor is not readable")
            clauses.append({"$or": [
                {"updated_at": {"$lt": last}},
                {"updated_at": last, "project_id": {"$lt": last_id}},
            ]})
        else:
            last = payload.get("k")
            if not isinstance(last, str) or len(last) > 512:
                raise InvalidCursor("cursor is not readable")
            clauses.append({"$or": [
                {"name_key": {"$gt": last}},
                {"name_key": last, "project_id": {"$gt": last_id}},
            ]})

    order = (
        [("updated_at", DESCENDING), ("project_id", DESCENDING)]
        if sort == SORT_UPDATED
        else [("name_key", ASCENDING), ("project_id", ASCENDING)]
    )
    database = await get_database()
    query = clauses[0] if len(clauses) == 1 else {"$and": clauses}
    # One extra row tells us whether another page exists.
    docs = [d async for d in database[COLLECTION].find(query).sort(order).limit(limit + 1)]
    next_cursor = None
    if len(docs) > limit:
        docs = docs[:limit]
        last_doc = docs[-1]
        key = (
            int(_aware(last_doc["updated_at"]).timestamp() * 1000)
            if sort == SORT_UPDATED
            else last_doc["name_key"]
        )
        next_cursor = _encode_cursor({"f": filters, "k": key, "id": last_doc["project_id"]})
    return docs, next_cursor


async def summary(username: str) -> dict[str, int]:
    database = await get_database()
    c = database[COLLECTION]
    return {
        ACTIVE: await c.count_documents({"owner": username, "lifecycle": ACTIVE}),
        ARCHIVED: await c.count_documents({"owner": username, "lifecycle": ARCHIVED}),
        SCOPE_ASSIGNED: await c.count_documents({"legacy.agent_id": username}),
    }


async def conditional_update(
    project_id: str, owner: str, *, revision: int, lifecycle: str, changes: dict
) -> dict | None:
    """Apply `changes` only if the project is the owner's, in `lifecycle`, at
    `revision`. Returns the updated document, or None if any predicate failed.
    """
    now = _now()
    database = await get_database()
    return await database[COLLECTION].find_one_and_update(
        {"project_id": project_id, "owner": owner, "lifecycle": lifecycle,
         "revision": revision},
        {"$set": {**changes, "updated_at": now}, "$inc": {"revision": 1}},
        return_document=ReturnDocument.AFTER,
    )
