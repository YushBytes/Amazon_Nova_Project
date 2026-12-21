# ADR 0011 — Guideline documents and grounded retrieval without a paid provider

- Status: **Accepted** (agent, under the owner's delegated authority of
  2026-12-19), upgrade Phase 5.
- Provider and spend: **no embedding provider is used.** PROMPTS.md asks the
  owner to approve an embedding provider, vector store and cost; authorized
  spend is $0, so this phase ships the free local path and leaves a paid
  provider as an explicit owner decision (below).

## Context

Owners need their brand guidelines to inform the product: searchable, cited
beside analysis results, and a source of candidate policy rules - with
citations that point at a real page, explicit "no evidence" behaviour, strict
tenant isolation, and no automatic policy changes.

## Decision

1. **Parsing.** `pypdf` 7.4.1 (BSD-3, pure Python, no transitive
   dependencies; hash-locked) extracts PDF text per page; `.txt`/`.md` are one
   page. Encrypted PDFs are refused; pages without a text layer are counted and
   reported (no OCR). Bounds: 10 MB, 300 pages, 2,000 chunks.
2. **Storage.** Originals under S3 `documents/{project}/{document}/` (SSE-S3,
   IAM template updated). MongoDB `documents` (state `queued -> parsing ->
   indexed | failed`, version, sha256 unique per owner+project) and
   `document_chunks` (owner, project, document, version, page, offsets, text,
   term counts). `document_repo.py` is the only reader/writer.
3. **Durable ingestion.** The API stores bytes and a queued record; the worker
   claims with a lease, parses, writes the new version's chunks, and publishes
   with a fenced update; a lost claim discards its chunks; storage faults
   requeue up to 3 attempts; a document's own fault fails it at once with a
   safe message. Reindex builds version n+1 while n stays readable.
4. **Retrieval: lexical BM25**, pure Python, over chunks selected by
   `{owner, project_id}` and the document's current version IN THE QUERY -
   another tenant's text is never a candidate. A passage is relevant when its
   BM25 score is at least 1.2 OR it contains at least half of the query's
   distinct terms (the score alone abstained on exact matches in one-chunk
   corpora - found by the browser journey). Matching is plural-insensitive.
   top-k is capped at 8. Below the bar: an explicit abstention, never a weak
   citation. Citations carry document, version, page, offsets and the single
   supporting sentence (`excerpt`), so unrelated or adversarial neighbouring
   text is not quoted.
5. **Untrusted text.** Document text is data: it is retrieved and displayed,
   never sent to a model as instructions, never executed. Suggestions are
   found by pattern (imperative sentences), not by a model, and are only
   ever added to a policy DRAFT by the owner; drafts are never auto-published.
6. **Analysis integration.** At publish, each rule of the pinned policy is
   used as a query against the project's guidelines; up to 2 citations per
   rule are stored in the published result. Retrieval failure never fails an
   analysis (`guidance_unavailable`).

## Measured quality (tests/test_documents.py)

Labelled set of 7 queries over a 4-page fixture guideline (one page a scan):
**recall@1 = 6/7**. The miss: "show the wordmark at the end" ranks the page
that says "show" twice above the page with "wordmark" - lexical retrieval has
no synonyms or semantics. Irrelevant queries abstain. These are small
synthetic fixtures; they demonstrate behaviour, not real-world accuracy.

## Owner decision left open

> **Resolved by ADR 0019 (2026-12-21):** a local, free embedding model now
> fuses semantic similarity with BM25. The text below is kept as the record
> of what was open.

Semantic retrieval (embeddings) would fix synonym misses. Candidates: Amazon
Titan Text Embeddings V2 on Bedrock (paid per token), or a local model (no
spend, ~100 MB+ download and a native runtime). Either needs a vector index;
MongoDB Atlas Vector Search is not available on the self-hosted mongo:7 used
here, so brute-force cosine over a project's chunks (bounded at 50 documents x
2,000 chunks) would be the first step. Not built: it needs the owner's choice
of provider and spend.
