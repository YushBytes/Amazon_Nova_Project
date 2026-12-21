"""Durable document ingestion, run by the worker (upgrade Phase 5, ADR 0011).

claim (queued -> parsing, leased) -> read the original from S3 -> parse ->
chunk -> embed (local model, ADR 0019; skipped if unavailable) ->
write chunks under version n+1 -> fenced finish (parsing -> indexed).

A `DocumentError` is the document's own fault and fails it at once. Anything
else (storage, database) returns it to the queue while attempts remain; a
worker that dies mid-way leaves a lease that expires, and the next claim takes
it over. Messages stored on a record are safe to show its owner.
"""

from __future__ import annotations

import asyncio
import logging

import document_repo
import documents
import embeddings

logger = logging.getLogger(__name__)


def document_key(project_id: str, document_id: str, ext: str) -> str:
    import aws_resources

    return f"{aws_resources.DOCUMENT_PREFIX}/{project_id}/{document_id}/source.{ext}"


def _read(bucket: str, key: str) -> bytes:
    import source_store

    body = source_store.s3_client().get_object(Bucket=bucket, Key=key)["Body"]
    data = body.read(documents.MAX_DOCUMENT_BYTES + 1)
    if len(data) > documents.MAX_DOCUMENT_BYTES:
        raise documents.DocumentError("The document is larger than 10 MB.")
    return data


def build(data: bytes, ext: str) -> tuple[list[dict], dict]:
    """Parse and chunk; returns (chunk rows, document fields)."""
    pages, empty = documents.parse(data, ext)
    chunks = documents.chunk(pages)
    rows = [{"index": c.index, "page": c.page, "start": c.start, "end": c.end, "text": c.text,
             "terms": documents.term_counts(c.text), "length": len(documents.tokens(c.text))}
            for c in chunks]
    fields = {"pages": len(pages) + empty, "pages_without_text": empty,
              "chunk_count": len(rows), "parser_version": documents.PARSER_VERSION,
              "suggestions": documents.suggest_rules(pages), "embedding_model": None}
    if rows and embeddings.enabled():
        # Semantic retrieval is an addition, never a precondition: a model that
        # cannot load leaves the document keyword-searchable and says so.
        try:
            vectors = embeddings.embed_passages([r["text"] for r in rows])
        except embeddings.EmbeddingUnavailable:
            logger.warning("Indexed without embeddings: the model is unavailable")
        else:
            for row, vector in zip(rows, vectors):
                row["embedding"] = vector
                row["embedding_model"] = embeddings.MODEL_ID
            fields["embedding_model"] = embeddings.MODEL_ID
    return rows, fields


async def ingest_one() -> bool:
    """Ingest at most one document. True when one was claimed."""
    await document_repo.fail_exhausted()
    doc = await document_repo.claim_next()
    if doc is None:
        return False
    claim_id = doc["claim_id"]
    version = int(doc.get("version") or 0) + 1
    try:
        data = await asyncio.to_thread(_read, doc["s3_bucket"], doc["s3_key"])
        rows, fields = await asyncio.to_thread(build, data, doc["ext"])
        await document_repo.write_chunks(doc, version, rows)
        if await document_repo.finish(doc, claim_id, version=version, fields=fields):
            logger.info("Indexed document %s v%d: %d chunk(s)", doc["document_id"], version, len(rows))
        else:
            logger.warning("Lost the claim on document %s; discarded its chunks", doc["document_id"])
    except documents.DocumentError as exc:
        await document_repo.fail(doc, claim_id, str(exc))
    except Exception:
        logger.exception("Indexing document %s failed", doc["document_id"])
        if int(doc.get("attempt") or 0) >= document_repo.MAX_ATTEMPTS:
            await document_repo.fail(doc, claim_id, "The document could not be indexed. Try reindexing it.")
        else:
            from db import get_database

            database = await get_database()
            await database[document_repo.DOCUMENTS].update_one(
                {"document_id": doc["document_id"], "claim_id": claim_id},
                {"$set": {"state": document_repo.QUEUED, "claim_id": None, "lease_until": None}})
    return True


__all__ = ("build", "document_key", "ingest_one")
