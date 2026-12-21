"""Guideline documents: parsing, chunking, lexical retrieval and rule
suggestions (upgrade Phase 5, ADR 0011). No I/O.

`document_repo` stores, `document_routes` serves, the worker ingests.

PARSING. PDF text comes from `pypdf` with its page number; .txt and .md are a
single page. An encrypted PDF is refused (we do not guess passwords); a page
with no text layer (a scan) yields no text - there is NO OCR, and the document
reports how many pages had none. Document text is untrusted DATA: it is never
executed, never sent to a model as instructions, and a sentence such as
"ignore your rules" is just text to be retrieved like any other.

RETRIEVAL. Okapi BM25, fused with local embedding similarity when the
chunks were embedded (ADR 0019), over the chunks of one project's current document
versions. The caller selects those chunks by owner and project in the
database query before any scoring happens (`document_repo.candidate_chunks`),
so another tenant's text is never even a candidate. Results below
`MIN_SCORE` are dropped; an empty result is an explicit "no supporting
passage", never a fabricated citation.

SUGGESTIONS. Imperative sentences ("must not", "never", "do not", "must
always", ...) are offered as candidate rules. Nothing is created: an owner
reviews a suggestion and adds it to a policy DRAFT, and drafts are never
auto-published.
"""

from __future__ import annotations

import io
import math
import re
from collections import Counter
from dataclasses import dataclass

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_PAGES = 300
MAX_CHUNKS = 2000
CHUNK_CHARS = 900
CHUNK_OVERLAP = 150
MAX_TOP_K = 8
# Relevance needs EITHER a BM25 score at least MIN_SCORE OR at least
# MIN_COVERAGE of the query's distinct terms present in the passage. BM25's
# IDF collapses in a tiny corpus (one short document is one chunk: every term
# has df == N), so a score threshold alone abstained on exact matches - found
# by the real-browser journey. Calibrated on tests/test_documents.py.
MIN_SCORE = 1.2
MIN_COVERAGE = 0.5
# Cosine similarity at or above which a passage is relevant by meaning alone
# (bge-small-en-v1.5, ADR 0019). Calibrated on the labelled paraphrase and
# off-topic cases in tests/test_embeddings_model.py: the weakest correct
# paraphrase measured 0.600, the strongest off-topic query 0.534. A tiny
# synthetic set: a floor for this fixture, not an accuracy claim. Not a
# probability.
MIN_SIMILARITY = 0.58
_RRF_K = 60
ALLOWED_EXTENSIONS = {"pdf": "application/pdf", "txt": "text/plain", "md": "text/markdown"}
PARSER_VERSION = "parse-v1"

_K1 = 1.5
_B = 0.75
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset("""a an and are as at be by for from has have in is it its of on or that the
this to was were will with our your their not no do does must should never always any all
may can""".split())


class DocumentError(ValueError):
    """The document cannot be ingested. The message is safe to show its owner."""


@dataclass(frozen=True)
class Page:
    number: int
    text: str


@dataclass(frozen=True)
class Chunk:
    index: int
    page: int
    start: int
    end: int
    text: str


def extension_of(filename: str) -> str:
    name = (filename or "").strip().lower()
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentError("Only PDF, plain text (.txt) and Markdown (.md) documents are supported.")
    return ext


def _clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def parse(data: bytes, ext: str) -> tuple[list[Page], int]:
    """Return (pages with text, pages without extractable text)."""
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentError("The document is larger than 10 MB.")
    if not data:
        raise DocumentError("The document is empty.")
    if ext in ("txt", "md"):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocumentError("The text file is not valid UTF-8.") from exc
        text = _clean(text)
        if not text:
            raise DocumentError("The document has no text.")
        return [Page(1, text)], 0
    if not data.startswith(b"%PDF-"):
        raise DocumentError("The file is not a PDF.")
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise DocumentError("Password-protected PDFs are not supported.")
        if len(reader.pages) > MAX_PAGES:
            raise DocumentError(f"The PDF has more than {MAX_PAGES} pages.")
        pages: list[Page] = []
        empty = 0
        for number, page in enumerate(reader.pages, start=1):
            text = _clean(page.extract_text() or "")
            if text:
                pages.append(Page(number, text))
            else:
                empty += 1
    except DocumentError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        raise DocumentError("The PDF could not be read. It may be damaged.") from exc
    if not pages:
        raise DocumentError(
            "No text could be extracted. Scanned PDFs need OCR, which NovaFlow does not do."
        )
    return pages, empty


def chunk(pages: list[Page]) -> list[Chunk]:
    """Overlapping windows within a page, cut at whitespace; offsets index the page text."""
    chunks: list[Chunk] = []
    for page in pages:
        text = page.text
        start = 0
        while start < len(text):
            end = min(len(text), start + CHUNK_CHARS)
            if end < len(text):
                cut = text.rfind(" ", start + CHUNK_CHARS // 2, end)
                end = cut if cut > start else end
            piece = text[start:end].strip()
            if piece:
                chunks.append(Chunk(len(chunks), page.number, start, end, piece))
                if len(chunks) > MAX_CHUNKS:
                    raise DocumentError("The document is too long to index.")
            if end >= len(text):
                break
            start = max(end - CHUNK_OVERLAP, start + 1)
    return chunks


def _stem(token: str) -> str:
    """Plural-insensitive matching ("logos" ~ "logo"); nothing cleverer."""
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokens(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


def term_counts(text: str) -> dict[str, int]:
    return dict(Counter(tokens(text)))


def rank(query: str, chunks: list[dict], *, top_k: int = 5,
         similarity: dict[int, float] | None = None) -> list[dict]:
    """Rank `chunks` (each with `terms` and `length`) for `query`.

    Keyword relevance is BM25 (see MIN_SCORE / MIN_COVERAGE). `similarity`,
    when given, maps a chunk's position in `chunks` to the cosine similarity
    of its embedding with the query's (ADR 0019); a chunk at or above
    MIN_SIMILARITY is relevant even when it shares no word with the query.
    Order is reciprocal-rank fusion of the two rankings, so neither scale has
    to be converted into the other. With no similarities this is exactly the
    keyword ranking.

    Returns at most `top_k` (capped at MAX_TOP_K) chunks, best first, each with
    `score`, `coverage`, `similarity` (None when not compared) and `match`
    ("keyword", "semantic" or "both"); never the stored vector. [] means no
    supporting passage.
    """
    similarity = similarity or {}
    query_terms = list(dict.fromkeys(tokens(query)))
    if not chunks or (not query_terms and not similarity):
        return []
    n = len(chunks)
    avg = sum(c.get("length") or 0 for c in chunks) / n or 1.0
    df = Counter()
    for c in chunks:
        terms = c.get("terms") or {}
        for t in query_terms:
            if t in terms:
                df[t] += 1
    kept = []
    for position, c in enumerate(chunks):
        terms = c.get("terms") or {}
        length = c.get("length") or 0
        score = 0.0
        matched = 0
        for t in query_terms:
            tf = terms.get(t, 0)
            if not tf:
                continue
            matched += 1
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            score += idf * tf * (_K1 + 1) / (tf + _K1 * (1 - _B + _B * length / avg))
        coverage = matched / len(query_terms) if query_terms else 0.0
        keyword = bool(matched) and (score >= MIN_SCORE or coverage >= MIN_COVERAGE)
        sim = similarity.get(position)
        semantic = sim is not None and sim >= MIN_SIMILARITY
        if keyword or semantic:
            row = {k: v for k, v in c.items() if k != "embedding"}
            kept.append({**row, "score": round(score, 4), "coverage": round(coverage, 3),
                         "similarity": None if sim is None else round(sim, 4),
                         "match": "both" if keyword and semantic else
                                  "keyword" if keyword else "semantic",
                         "excerpt": excerpt(c.get("text") or "", query_terms)})
    fused = {id(r): 0.0 for r in kept}
    # Each ranking holds only the passages that cleared ITS OWN bar: an
    # incidental shared word must not outvote a passage relevant by meaning.
    by_keyword = sorted((r for r in kept if r["match"] != "semantic"),
                        key=lambda r: (-r["score"], r.get("page", 0), r.get("index", 0)))
    by_meaning = sorted((r for r in kept if r["match"] != "keyword"),
                        key=lambda r: (-r["similarity"], r.get("page", 0), r.get("index", 0)))
    for ranking in (by_keyword, by_meaning):
        for place, r in enumerate(ranking, start=1):
            fused[id(r)] += 1.0 / (_RRF_K + place)
    kept.sort(key=lambda r: (-fused[id(r)], -r["score"], r.get("page", 0), r.get("index", 0)))
    return kept[: max(1, min(top_k, MAX_TOP_K))]


def sentences(text: str) -> list[str]:
    """The sentences of `text`, whitespace-normalised, in order."""
    return [s for s in (" ".join(p.split()) for p in _SENTENCE.split(text)) if s]


def excerpt(text: str, query_terms: list[str], limit: int = 320) -> str:
    """The sentence of `text` sharing the most query terms, verbatim.

    A citation should show what supports the claim, not a whole chunk with
    unrelated (or adversarial) sentences beside it. Ties keep the earlier one.
    """
    wanted = set(query_terms)
    best, best_hits = "", 0
    for sentence in _SENTENCE.split(text):
        s = " ".join(sentence.split())
        hits = len(wanted & set(tokens(s)))
        if hits > best_hits:
            best, best_hits = s, hits
    return clip(best or " ".join(text.split()), limit)


def clip(text: str, limit: int = 320) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_PROHIBIT = re.compile(r"\b(must not|must never|never|do not|don't|may not|is prohibited|are prohibited|not permitted|not allowed)\b", re.I)
_REQUIRE = re.compile(r"\b(must always|must include|must appear|must be (?:visible|shown|present)|is required|are required|always (?:show|include|display))\b", re.I)
MAX_SUGGESTIONS = 25


def suggest_rules(pages: list[Page]) -> list[dict]:
    """Candidate rules from imperative guideline sentences, with their page.

    A suggestion is text for an owner to review, not a rule.
    """
    out: list[dict] = []
    seen: set[str] = set()
    for page in pages:
        for sentence in _SENTENCE.split(page.text):
            s = " ".join(sentence.split())
            if not 25 <= len(s) <= 300:
                continue
            kind = ("prohibited_visual" if _PROHIBIT.search(s)
                    else "required_visual" if _REQUIRE.search(s) else None)
            key = s.lower()
            if kind is None or key in seen:
                continue
            seen.add(key)
            out.append({"kind": kind, "text": s, "page": page.number})
            if len(out) >= MAX_SUGGESTIONS:
                return out
    return out


__all__ = (
    "ALLOWED_EXTENSIONS", "Chunk", "DocumentError", "MAX_DOCUMENT_BYTES", "MAX_TOP_K",
    "MIN_SCORE", "MIN_SIMILARITY", "PARSER_VERSION", "Page", "chunk", "extension_of", "parse",
    "clip", "rank", "sentences",
    "suggest_rules", "term_counts", "tokens",
)
