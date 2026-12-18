"""Guideline document storage and durable ingestion (upgrade Phase 5, ADR 0011).

MongoDB `documents`: one record per uploaded document in a project -
owner, project, filename, sha256 (dedup per project), the S3 key of the
original bytes, `state` (queued -> parsing -> indexed | failed), `version`
(bumped by a reindex), a claim/lease for the worker, attempt count, page
counts and the reviewed suggestions.

MongoDB `document_chunks`: the indexed text of the CURRENT version only,
with owner and project on every row so retrieval can filter by tenant in the
query itself. A reindex writes the new version's chunks, flips the document's
`version`, then deletes older chunks; readers always join on the document's
current version, so a half-written reindex is never visible.

The only reader and writer of both collections.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from pymongo import ASCENDING, DESCENDING, ReturnDocument

from db import get_database

logger = logging.getLogger(__name__)

DOCUMENTS = "documents"
CHUNKS = "document_chunks"
QUEUED, PARSING, INDEXED, FAILED = "queued", "parsing", "indexed", "failed"
LEASE = timedelta(minutes=5)
MAX_ATTEMPTS = 3
MAX_DOCUMENTS_PER_PROJECT = 50


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_document_id(value: object) -> bool:
    return isinstance(value, str) and value.startswith("doc_") and len(value) == 20 and all(
        c in "0123456789abcdef" for c in value[4:])


async def ensure_indexes(database=None) -> None:
    if database is None:
        database = await get_database()
    await database[DOCUMENTS].create_index([("document_id", ASCENDING)], unique=True,
                                           name="document_id")
    await database[DOCUMENTS].create_index(
        [("owner", ASCENDING), ("project_id", ASCENDING), ("created_at", DESCENDING)],
        name="owner_project_created")
    await database[DOCUMENTS].create_index(
        [("owner", ASCENDING), ("project_id", ASCENDING), ("sha256", ASCENDING)],
        unique=True, name="dedup_per_project")
    await database[DOCUMENTS].create_index([("state", ASCENDING), ("lease_until", ASCENDING)],
                                           name="queue")
    await database[CHUNKS].create_index(
        [("owner", ASCENDING), ("project_id", ASCENDING), ("document_id", ASCENDING),
         ("version", ASCENDING), ("index", ASCENDING)], name="tenant_scope")


async def create(*, owner: str, project_id: str, filename: str, ext: str, size: int,
                 sha256: str, s3_bucket: str, s3_key: str, document_id: str) -> dict:
    now = _now()
    doc = {
        "document_id": document_id, "owner": owner, "project_id": project_id,
        "filename": filename, "ext": ext, "size_bytes": size, "sha256": sha256,
        "s3_bucket": s3_bucket, "s3_key": s3_key, "state": QUEUED, "version": 0,
        "attempt": 0, "claim_id": None, "lease_until": None, "error": None,
        "pages": None, "pages_without_text": None, "chunk_count": None,
        "suggestions": [], "created_at": now, "updated_at": now, "indexed_at": None,
    }
    database = await get_database()
    await database[DOCUMENTS].insert_one(dict(doc))
    return doc


def new_document_id() -> str:
    return "doc_" + uuid.uuid4().hex[:16]


async def get_owned(document_id: str, owner: str, project_id: str | None = None) -> dict | None:
    database = await get_database()
    query: dict = {"document_id": document_id, "owner": owner}
    if project_id is not None:
        query["project_id"] = project_id
    return await database[DOCUMENTS].find_one(query)


async def find_duplicate(owner: str, project_id: str, sha256: str) -> dict | None:
    database = await get_database()
    return await database[DOCUMENTS].find_one(
        {"owner": owner, "project_id": project_id, "sha256": sha256})


async def count_in_project(owner: str, project_id: str) -> int:
    database = await get_database()
    return await database[DOCUMENTS].count_documents({"owner": owner, "project_id": project_id})


async def list_in_project(owner: str, project_id: str) -> list[dict]:
    database = await get_database()
    cursor = database[DOCUMENTS].find({"owner": owner, "project_id": project_id}).sort(
        [("created_at", DESCENDING), ("document_id", DESCENDING)]).limit(MAX_DOCUMENTS_PER_PROJECT)
    return [d async for d in cursor]


async def claim_next() -> dict | None:
    """Claim one queued (or lease-expired parsing) document, or None."""
    database = await get_database()
    now = _now()
    claim_id = uuid.uuid4().hex
    return await database[DOCUMENTS].find_one_and_update(
        {"$or": [{"state": QUEUED},
                 {"state": PARSING, "lease_until": {"$lt": now}}],
         "attempt": {"$lt": MAX_ATTEMPTS}},
        {"$set": {"state": PARSING, "claim_id": claim_id, "lease_until": now + LEASE,
                  "updated_at": now},
         "$inc": {"attempt": 1}},
        return_document=ReturnDocument.AFTER,
    )


async def fail_exhausted() -> int:
    """Documents whose lease expired on their last attempt become failed."""
    database = await get_database()
    result = await database[DOCUMENTS].update_many(
        {"state": PARSING, "lease_until": {"$lt": _now()}, "attempt": {"$gte": MAX_ATTEMPTS}},
        {"$set": {"state": FAILED, "error": "Indexing was interrupted too many times.",
                  "claim_id": None, "lease_until": None, "updated_at": _now()}})
    return int(getattr(result, "modified_count", 0) or 0)


async def write_chunks(doc: dict, version: int, chunks: list[dict]) -> None:
    database = await get_database()
    rows = [{**c, "owner": doc["owner"], "project_id": doc["project_id"],
             "document_id": doc["document_id"], "version": version} for c in chunks]
    if rows:
        await database[CHUNKS].insert_many(rows)


async def finish(doc: dict, claim_id: str, *, version: int, fields: dict) -> bool:
    """Fenced completion: only the current claim may publish its version."""
    database = await get_database()
    result = await database[DOCUMENTS].update_one(
        {"document_id": doc["document_id"], "claim_id": claim_id, "state": PARSING},
        {"$set": {**fields, "state": INDEXED, "version": version, "claim_id": None,
                  "lease_until": None, "error": None, "updated_at": _now(),
                  "indexed_at": _now()}})
    if getattr(result, "matched_count", 0) != 1:
        await database[CHUNKS].delete_many({"document_id": doc["document_id"], "version": version})
        return False
    await database[CHUNKS].delete_many(
        {"document_id": doc["document_id"], "version": {"$ne": version}})
    return True


async def fail(doc: dict, claim_id: str, message: str) -> None:
    database = await get_database()
    await database[DOCUMENTS].update_one(
        {"document_id": doc["document_id"], "claim_id": claim_id},
        {"$set": {"state": FAILED, "error": message, "claim_id": None, "lease_until": None,
                  "updated_at": _now()}})


async def requeue(document_id: str, owner: str) -> dict | None:
    """Reindex: queue again (fresh attempts). The old chunks stay readable until done."""
    database = await get_database()
    return await database[DOCUMENTS].find_one_and_update(
        {"document_id": document_id, "owner": owner, "state": {"$in": [INDEXED, FAILED]}},
        {"$set": {"state": QUEUED, "attempt": 0, "error": None, "updated_at": _now()}},
        return_document=ReturnDocument.AFTER)


async def delete(document_id: str, owner: str) -> dict | None:
    database = await get_database()
    doc = await database[DOCUMENTS].find_one_and_delete(
        {"document_id": document_id, "owner": owner})
    if doc is not None:
        await database[CHUNKS].delete_many({"document_id": document_id})
    return doc


async def candidate_chunks(owner: str, project_id: str) -> list[dict]:
    """Every chunk of the project's INDEXED documents at their current version.

    The tenant filter is part of the query: no other account's or project's
    text is read, let alone scored.
    """
    database = await get_database()
    current = {d["document_id"]: d async for d in database[DOCUMENTS].find(
        {"owner": owner, "project_id": project_id, "state": INDEXED})}
    if not current:
        return []
    rows = []
    async for row in database[CHUNKS].find(
            {"owner": owner, "project_id": project_id,
             "document_id": {"$in": list(current)}}):
        doc = current.get(row["document_id"])
        if doc is not None and row.get("version") == doc.get("version"):
            rows.append({**row, "filename": doc.get("filename")})
    return rows


async def chunks_of(document_id: str, owner: str, version: int) -> list[dict]:
    database = await get_database()
    cursor = database[CHUNKS].find(
        {"document_id": document_id, "owner": owner, "version": version}).sort("index", ASCENDING)
    return [r async for r in cursor]


__all__ = (
    "FAILED", "INDEXED", "MAX_ATTEMPTS", "MAX_DOCUMENTS_PER_PROJECT", "PARSING", "QUEUED",
    "candidate_chunks", "chunks_of", "claim_next", "count_in_project", "create", "delete",
    "ensure_indexes", "fail", "fail_exhausted", "find_duplicate", "finish", "get_owned",
    "is_document_id", "list_in_project", "new_document_id", "requeue", "write_chunks",
)
