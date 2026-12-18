"""Brand policy storage (upgrade Phase 4, ADR 0010).

Two MongoDB collections:

`policies`          one document per policy: owner, name, description,
                    lifecycle (active/archived), a mutable DRAFT rule list,
                    an optimistic `revision`, and `latest_version`.
`policy_versions`   one IMMUTABLE document per published version, unique on
                    (policy_id, version). Nothing ever updates or deletes one;
                    analyses pin them, so a published version must outlive
                    every result that cites it.

Publishing is two writes. First a conditional update on the policy (owner,
active, exact revision, exact latest_version) claims version n+1 and bumps the
revision - only one publisher can win it. Then the snapshot of the draft READ
AT THAT REVISION is inserted. A crash between the two leaves a skipped version
number and nothing else: readers list versions from `policy_versions`, never
from the counter.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from pymongo import ASCENDING, DESCENDING, ReturnDocument

import brand_policy
from db import get_database

POLICIES = "policies"
VERSIONS = "policy_versions"
ACTIVE = "active"
ARCHIVED = "archived"
MAX_POLICIES_PER_ACCOUNT = 100


def is_policy_id(value: object) -> bool:
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def ensure_indexes(database=None) -> None:
    if database is None:
        database = await get_database()
    await database[POLICIES].create_index([("policy_id", ASCENDING)], unique=True,
                                          name="policy_id")
    await database[POLICIES].create_index(
        [("owner", ASCENDING), ("lifecycle", ASCENDING), ("updated_at", DESCENDING)],
        name="owner_lifecycle_updated")
    await database[VERSIONS].create_index(
        [("policy_id", ASCENDING), ("version", ASCENDING)], unique=True, name="policy_version")


async def count_owned(owner: str) -> int:
    database = await get_database()
    return await database[POLICIES].count_documents({"owner": owner})


async def create(owner: str, name: str, description: str) -> dict:
    now = _now()
    doc = {
        "policy_id": str(uuid.uuid4()), "owner": owner, "name": name,
        "description": description, "lifecycle": ACTIVE, "draft_rules": [],
        "revision": 1, "latest_version": 0, "created_at": now, "updated_at": now,
        "archived_at": None,
    }
    database = await get_database()
    await database[POLICIES].insert_one(dict(doc))
    return doc


async def get_owned(policy_id: str, owner: str) -> dict | None:
    database = await get_database()
    return await database[POLICIES].find_one({"policy_id": policy_id, "owner": owner})


async def list_owned(owner: str, lifecycle: str) -> list[dict]:
    """Every policy of one lifecycle. Bounded by MAX_POLICIES_PER_ACCOUNT."""
    database = await get_database()
    cursor = database[POLICIES].find({"owner": owner, "lifecycle": lifecycle}).sort(
        [("updated_at", DESCENDING), ("policy_id", DESCENDING)]).limit(MAX_POLICIES_PER_ACCOUNT)
    return [doc async for doc in cursor]


async def conditional_update(policy_id: str, owner: str, *, revision: int, lifecycle: str,
                             changes: dict, extra: dict | None = None) -> dict | None:
    database = await get_database()
    return await database[POLICIES].find_one_and_update(
        {"policy_id": policy_id, "owner": owner, "lifecycle": lifecycle,
         "revision": revision, **(extra or {})},
        {"$set": {**changes, "updated_at": _now()}, "$inc": {"revision": 1}},
        return_document=ReturnDocument.AFTER,
    )


async def publish(policy: dict, owner: str) -> tuple[dict, dict] | None:
    """Publish the draft of `policy` (as read) as the next version.

    Returns (updated policy, version document), or None if the policy changed
    since it was read (another edit or publish won).
    """
    number = int(policy.get("latest_version") or 0) + 1
    rules = policy.get("draft_rules") or []
    now = _now()
    updated = await conditional_update(
        policy["policy_id"], owner, revision=int(policy["revision"]), lifecycle=ACTIVE,
        changes={"latest_version": number, "published_at": now},
        extra={"latest_version": int(policy.get("latest_version") or 0)},
    )
    if updated is None:
        return None
    version = {
        "policy_id": policy["policy_id"], "version": number, "owner": owner,
        "name": policy["name"], "description": policy.get("description") or "",
        "rules": rules, "template_version": brand_policy.TEMPLATE_VERSION,
        "content_sha256": brand_policy.content_sha256(
            rules, policy["name"], policy.get("description") or ""),
        "published_at": now,
    }
    database = await get_database()
    await database[VERSIONS].insert_one(dict(version))
    return updated, version


async def get_version(policy_id: str, version: int, owner: str | None = None) -> dict | None:
    database = await get_database()
    query: dict = {"policy_id": policy_id, "version": int(version)}
    if owner is not None:
        query["owner"] = owner
    return await database[VERSIONS].find_one(query)


async def list_versions(policy_id: str, owner: str) -> list[dict]:
    database = await get_database()
    cursor = database[VERSIONS].find({"policy_id": policy_id, "owner": owner}).sort(
        "version", DESCENDING)
    return [doc async for doc in cursor]


async def projects_using(policy_id: str, owner: str) -> int:
    database = await get_database()
    return await database["projects"].count_documents(
        {"owner": owner, "policy.policy_id": policy_id})


__all__ = (
    "ACTIVE", "ARCHIVED", "MAX_POLICIES_PER_ACCOUNT", "conditional_update", "count_owned",
    "create", "ensure_indexes", "get_owned", "get_version", "is_policy_id", "list_owned",
    "list_versions", "projects_using", "publish",
)
