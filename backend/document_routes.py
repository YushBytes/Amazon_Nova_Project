"""Guideline documents and grounded retrieval (upgrade Phase 5, ADR 0011).

Owner-only, project-scoped. A project or document the caller does not own is
404, identical to a missing one. Mutations need an active project.

    GET    /projects/{p}/documents                   the project's documents
    POST   /projects/{p}/documents                   upload (multipart, <= 10 MB)
    GET    /projects/{p}/documents/{d}               status, pages, suggestions
    GET    /projects/{p}/documents/{d}/passages      indexed text, by page (reader)
    POST   /projects/{p}/documents/{d}/reindex       queue a fresh index
    DELETE /projects/{p}/documents/{d}               remove document and its index
    GET    /projects/{p}/knowledge/search?q=         cited passages, or none
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError, PyMongoError

import document_ingest
import document_repo
import documents
import embeddings
import projects
import video_routes
from api_errors import ApiError
from auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["documents"])


class SuggestionView(BaseModel):
    kind: Literal["prohibited_visual", "required_visual"]
    text: str
    page: int


class DocumentView(BaseModel):
    document_id: str
    project_id: str
    filename: str
    size_bytes: int
    state: Literal["queued", "parsing", "indexed", "failed"]
    version: int
    error: str | None = None
    pages: int | None = None
    pages_without_text: int | None = None
    chunk_count: int | None = None
    # The embedding model its chunks were indexed with; None means
    # keyword-searchable only (reindex once semantic retrieval is available).
    embedding_model: str | None = None
    suggestions: list[SuggestionView] = []
    created_at: datetime
    updated_at: datetime
    indexed_at: datetime | None = None


class DocumentList(BaseModel):
    items: list[DocumentView]
    max_documents: int


class PassageView(BaseModel):
    document_id: str
    filename: str
    version: int
    page: int
    start: int
    end: int
    text: str
    score: float | None = None
    # The supporting sentence, for search results and citations.
    excerpt: str | None = None
    # Cosine similarity with the query (ADR 0019); None when not compared.
    # Not a probability: never shown as a percentage.
    similarity: float | None = None
    match: Literal["keyword", "semantic", "both"] | None = None


class PassagePage(BaseModel):
    document_id: str
    version: int
    items: list[PassageView]


class SearchResult(BaseModel):
    query: str
    # True when nothing cleared the relevance threshold: there is no
    # supporting passage, and none is invented.
    abstained: bool
    items: list[PassageView]
    min_score: float
    # "hybrid": keyword ranking fused with local embedding similarity.
    # "keyword": BM25 only (semantic retrieval off or unavailable, or no
    # document embedded by the current model).
    retrieval: Literal["hybrid", "keyword"]
    min_similarity: float | None = None


def _view(doc: dict) -> DocumentView:
    return DocumentView(
        document_id=doc["document_id"], project_id=doc["project_id"],
        filename=doc["filename"], size_bytes=doc["size_bytes"], state=doc["state"],
        version=int(doc.get("version") or 0), error=doc.get("error"), pages=doc.get("pages"),
        pages_without_text=doc.get("pages_without_text"), chunk_count=doc.get("chunk_count"),
        embedding_model=doc.get("embedding_model"),
        suggestions=[SuggestionView(**s) for s in doc.get("suggestions") or []],
        created_at=projects._utc(doc["created_at"]), updated_at=projects._utc(doc["updated_at"]),
        indexed_at=projects._utc(doc.get("indexed_at")),
    )


def _not_found() -> ApiError:
    return ApiError(404, "document_not_found", "Document not found")


def _unavailable() -> ApiError:
    return ApiError(503, "store_unavailable", "Documents are temporarily unavailable. Try again shortly.")


_ERRORS = {401: {"description": "Not signed in"}, 404: {"description": "Not found"},
           503: {"description": "Store unavailable"}}


async def _document(project_id: str, document_id: str, user: dict) -> dict:
    await video_routes._owned_project(project_id, user, require_active=False)
    if not document_repo.is_document_id(document_id):
        raise _not_found()
    try:
        doc = await document_repo.get_owned(document_id, user["sub"], project_id)
    except PyMongoError:
        logger.exception("Document read failed")
        raise _unavailable()
    if doc is None:
        raise _not_found()
    return doc


def _dispatch_inline() -> None:
    """Development `inline` mode: index on a thread. Worker mode: the worker does it."""
    import asyncio
    import threading

    import config

    if config.get_settings().job_execution_mode == config.INLINE_MODE:
        threading.Thread(target=lambda: asyncio.run(document_ingest.ingest_one()),
                         daemon=True, name="novaflow-inline-document").start()


@router.get("/projects/{project_id}/documents", response_model=DocumentList, responses=_ERRORS)
async def list_documents(project_id: str, user: dict = Depends(get_current_user)):
    await video_routes._owned_project(project_id, user, require_active=False)
    try:
        docs = await document_repo.list_in_project(user["sub"], project_id)
    except PyMongoError:
        logger.exception("Document list failed")
        raise _unavailable()
    return DocumentList(items=[_view(d) for d in docs],
                        max_documents=document_repo.MAX_DOCUMENTS_PER_PROJECT)


@router.post("/projects/{project_id}/documents", response_model=DocumentView, status_code=201,
             responses={**_ERRORS, 409: {"description": "Duplicate, limit or archived"},
                        413: {"description": "Too large"}, 415: {"description": "Unsupported"}})
async def upload_document(project_id: str, file: UploadFile = File(...),
                          user: dict = Depends(get_current_user)):
    """Store the original privately and queue it for indexing.

    Nothing here parses the file: the worker does, so a malformed document
    cannot tie up the API.
    """
    import aws_resources
    import source_store

    await video_routes._owned_project(project_id, user, require_active=True)
    try:
        ext = documents.extension_of(file.filename or "")
    except documents.DocumentError as exc:
        raise ApiError(415, "unsupported_document", str(exc))
    data = await _read_bounded(file)
    if not data:
        raise ApiError(422, "empty_document", "The document is empty.")
    sha = hashlib.sha256(data).hexdigest()
    owner = user["sub"]
    try:
        if await document_repo.count_in_project(owner, project_id) >= document_repo.MAX_DOCUMENTS_PER_PROJECT:
            raise ApiError(409, "document_limit",
                           f"A project can hold at most {document_repo.MAX_DOCUMENTS_PER_PROJECT} documents.")
        if await document_repo.find_duplicate(owner, project_id, sha) is not None:
            raise ApiError(409, "duplicate_document", "This document is already in the project.")
    except PyMongoError:
        logger.exception("Document check failed")
        raise _unavailable()
    document_id = document_repo.new_document_id()
    bucket = aws_resources.media_bucket()
    key = document_ingest.document_key(project_id, document_id, ext)
    try:
        source_store.s3_client().put_object(
            Bucket=bucket, Key=key, Body=data, ContentType=documents.ALLOWED_EXTENSIONS[ext],
            ServerSideEncryption="AES256")
    except Exception:
        logger.exception("Document storage failed")
        raise ApiError(502, "storage_unavailable", "The document could not be stored. Try again.")
    display = (file.filename or f"document.{ext}").replace("\\", "/").rsplit("/", 1)[-1][:200]
    try:
        doc = await document_repo.create(
            owner=owner, project_id=project_id, filename=display, ext=ext, size=len(data),
            sha256=sha, s3_bucket=bucket, s3_key=key, document_id=document_id)
    except DuplicateKeyError:
        source_store.delete_key(bucket, key)
        raise ApiError(409, "duplicate_document", "This document is already in the project.")
    except PyMongoError:
        source_store.delete_key(bucket, key)
        logger.exception("Document record failed")
        raise _unavailable()
    _dispatch_inline()
    return _view(doc)


async def _read_bounded(file: UploadFile) -> bytes:
    chunks, total = [], 0
    while chunk := await file.read(256 * 1024):
        total += len(chunk)
        if total > documents.MAX_DOCUMENT_BYTES:
            raise ApiError(413, "document_too_large", "The document is larger than 10 MB.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/projects/{project_id}/documents/{document_id}", response_model=DocumentView,
            responses=_ERRORS)
async def get_document(project_id: str, document_id: str, user: dict = Depends(get_current_user)):
    return _view(await _document(project_id, document_id, user))


@router.get("/projects/{project_id}/documents/{document_id}/passages", response_model=PassagePage,
            responses=_ERRORS)
async def document_passages(project_id: str, document_id: str,
                            page: int | None = Query(default=None, ge=1, le=documents.MAX_PAGES),
                            user: dict = Depends(get_current_user)):
    """The indexed text of the current version, optionally one page."""
    doc = await _document(project_id, document_id, user)
    version = int(doc.get("version") or 0)
    try:
        rows = await document_repo.chunks_of(document_id, user["sub"], version) if version else []
    except PyMongoError:
        logger.exception("Passage read failed")
        raise _unavailable()
    if page is not None:
        rows = [r for r in rows if r.get("page") == page]
    return PassagePage(document_id=document_id, version=version, items=[
        PassageView(document_id=document_id, filename=doc["filename"], version=version,
                    page=r["page"], start=r["start"], end=r["end"], text=r["text"])
        for r in rows[:200]])


@router.post("/projects/{project_id}/documents/{document_id}/reindex", response_model=DocumentView,
             responses={**_ERRORS, 409: {"description": "Already indexing"}})
async def reindex_document(project_id: str, document_id: str,
                           user: dict = Depends(get_current_user)):
    await video_routes._owned_project(project_id, user, require_active=True)
    await _document(project_id, document_id, user)
    try:
        doc = await document_repo.requeue(document_id, user["sub"])
    except PyMongoError:
        logger.exception("Reindex failed")
        raise _unavailable()
    if doc is None:
        raise ApiError(409, "document_busy", "This document is already queued or being indexed.")
    _dispatch_inline()
    return _view(doc)


@router.delete("/projects/{project_id}/documents/{document_id}", status_code=204,
               responses=_ERRORS)
async def delete_document(project_id: str, document_id: str,
                          user: dict = Depends(get_current_user)):
    import source_store

    await video_routes._owned_project(project_id, user, require_active=True)
    await _document(project_id, document_id, user)
    try:
        doc = await document_repo.delete(document_id, user["sub"])
    except PyMongoError:
        logger.exception("Document delete failed")
        raise _unavailable()
    if doc is not None:
        source_store.delete_key(doc.get("s3_bucket"), doc.get("s3_key"))


MAX_EXCERPT_SENTENCES = 40


def _semantic_scores(query: str, candidates: list[dict]) -> dict[int, float]:
    """Cosine similarity of the query with every chunk embedded by this model."""
    positions = [i for i, c in enumerate(candidates)
                 if c.get("embedding") and c.get("embedding_model") == embeddings.MODEL_ID]
    if not positions:
        return {}
    q = embeddings.embed_query(query)
    sims = embeddings.similarities(q, [candidates[i]["embedding"] for i in positions])
    return dict(zip(positions, sims))


def _semantic_excerpts(query: str, hits: list[dict]) -> None:
    """For a passage matched by meaning alone, cite its closest SENTENCE.

    The keyword excerpt picks the sentence sharing the most query words, and a
    semantic match by definition may share none, so it would cite an arbitrary
    sentence. Bounded: top_k passages x MAX_EXCERPT_SENTENCES.
    """
    q = None
    for hit in hits:
        if hit.get("match") != "semantic":
            continue
        parts = documents.sentences(hit.get("text") or "")[:MAX_EXCERPT_SENTENCES]
        if len(parts) < 2:
            continue
        q = q or embeddings.embed_query(query)
        sims = embeddings.similarities(q, embeddings.embed_passages(parts))
        hit["excerpt"] = documents.clip(parts[max(range(len(parts)), key=sims.__getitem__)])


async def search_with_mode(owner: str, project_id: str, query: str,
                           top_k: int = 5) -> tuple[list[dict], str]:
    """Ranked passages and the retrieval actually used: "hybrid" or "keyword".

    "hybrid" only when the query was embedded AND at least one candidate chunk
    carries a vector from the same model. A model failure degrades to keyword
    ranking rather than failing the search.
    """
    candidates = await document_repo.candidate_chunks(owner, project_id)
    similarity: dict[int, float] = {}
    if candidates and embeddings.enabled():
        try:
            similarity = await asyncio.to_thread(_semantic_scores, query, candidates)
        except embeddings.EmbeddingUnavailable:
            similarity = {}
    hits = documents.rank(query, candidates, top_k=top_k, similarity=similarity)
    if similarity:
        try:
            await asyncio.to_thread(_semantic_excerpts, query, hits)
        except embeddings.EmbeddingUnavailable:
            pass
    return hits, ("hybrid" if similarity else "keyword")


async def search(owner: str, project_id: str, query: str, top_k: int = 5) -> list[dict]:
    """Ranked passages for a query within one project (shared with the pipeline)."""
    return (await search_with_mode(owner, project_id, query, top_k))[0]


def passage(row: dict) -> PassageView:
    return PassageView(document_id=row["document_id"], filename=row.get("filename") or "",
                       version=int(row.get("version") or 0), page=row["page"],
                       start=row["start"], end=row["end"], text=row["text"],
                       score=row.get("score"), excerpt=row.get("excerpt"),
                       similarity=row.get("similarity"), match=row.get("match"))


@router.get("/projects/{project_id}/knowledge/search", response_model=SearchResult,
            responses=_ERRORS)
async def search_knowledge(project_id: str,
                           q: str = Query(min_length=2, max_length=300),
                           k: int = Query(default=5, ge=1, le=documents.MAX_TOP_K),
                           user: dict = Depends(get_current_user)):
    await video_routes._owned_project(project_id, user, require_active=False)
    try:
        rows, mode = await search_with_mode(user["sub"], project_id, q, k)
    except PyMongoError:
        logger.exception("Knowledge search failed")
        raise _unavailable()
    return SearchResult(query=q, abstained=not rows, items=[passage(r) for r in rows],
                        min_score=documents.MIN_SCORE, retrieval=mode,
                        min_similarity=documents.MIN_SIMILARITY if mode == "hybrid" else None)
