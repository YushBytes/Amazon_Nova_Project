"""Semantic retrieval with the REAL local model (ADR 0019).

The pinned bge-small-en-v1.5 files are downloaded once (about 65 MB) into the
Hugging Face cache and verified against their SHA-256 pins. Locally a failed
download skips; with NOVAFLOW_REQUIRE_INTEGRATION=1 (CI) it FAILS, so a skip
can never stand in for a pass.

The labelled set is tiny and synthetic. Its numbers show that semantic
retrieval recovers paraphrases keyword retrieval cannot, on this fixture -
they are not a claim about real-world retrieval accuracy.
"""

from __future__ import annotations

import os

import anyio
import pytest
from fastapi.testclient import TestClient

import app as app_module
import config
import document_ingest
import documents
import embeddings
from conftest import session_headers
from pdfs import GUIDELINES, make_pdf

pytestmark = pytest.mark.requires_embedding_model
REQUIRED = os.getenv("NOVAFLOW_REQUIRE_INTEGRATION") == "1"

# (query, page that should rank first). The first seven are the keyword
# cases from test_documents.py; the last six share no content word with the
# page they should find.
KEYWORD_CASES = [
    ("competitor cans in the shot", 2),
    ("show the wordmark at the end", 1),
    ("logo on a busy background", 1),
    ("alcohol near the product", 2),
    ("seat belts while driving", 4),
    ("red wordmark in the final seconds", 1),
    ("vending machines in the background", 2),
]
PARAPHRASE_CASES = [
    ("rival beverage brands visible", 2),
    ("beer or wine near our drink", 2),
    ("passengers buckled up in the car", 4),
    ("company emblem against a cluttered photo", 1),
    ("closing shot must carry the trademark", 1),
    ("other soda makers' packaging on screen", 2),
]
OFF_TOPIC = ["quarterly revenue forecast", "office holiday party schedule",
             "how to bake sourdough bread", "employee parking permits"]


@pytest.fixture(scope="module")
def model():
    previous = os.environ.get("EMBEDDING_PROVIDER")
    os.environ["EMBEDDING_PROVIDER"] = "local"
    embeddings.reset()
    try:
        embeddings.embed_query("warm up")
    except embeddings.EmbeddingUnavailable as exc:
        if REQUIRED:
            pytest.fail(f"The embedding model is required but unavailable: {exc}")
        pytest.skip(f"Embedding model unavailable: {exc}")
    yield
    embeddings.reset()
    if previous is None:
        os.environ.pop("EMBEDDING_PROVIDER", None)
    else:
        os.environ["EMBEDDING_PROVIDER"] = previous


@pytest.fixture
def indexed(model, monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    rows, fields = document_ingest.build(make_pdf(GUIDELINES), "pdf")
    return rows, fields


def _hybrid(query, rows, top_k=3):
    q = embeddings.embed_query(query)
    sims = embeddings.similarities(q, [r["embedding"] for r in rows])
    return documents.rank(query, rows, top_k=top_k, similarity=dict(enumerate(sims)))


def _recall_at_1(cases, search):
    return sum(bool(r := search(q)) and r[0]["page"] == page for q, page in cases)


def test_every_chunk_carries_a_unit_vector_from_the_pinned_model(indexed):
    import numpy as np

    rows, fields = indexed
    assert fields["embedding_model"] == embeddings.MODEL_ID
    for r in rows:
        v = np.frombuffer(r["embedding"], dtype="<f4")
        assert v.shape == (embeddings.DIMENSIONS,)
        assert abs(float(np.linalg.norm(v)) - 1.0) < 1e-3


def test_semantic_retrieval_recovers_paraphrases_keyword_retrieval_misses(indexed):
    rows, _ = indexed
    keyword = lambda q: documents.rank(q, rows, top_k=3)        # noqa: E731
    hybrid = lambda q: _hybrid(q, rows)                         # noqa: E731
    # Measured 2026-12-21; a change in any figure must be explained.
    assert _recall_at_1(PARAPHRASE_CASES, keyword) == 0
    assert _recall_at_1(PARAPHRASE_CASES, hybrid) == 6
    # Fusion must not cost the keyword cases anything (the known miss stays).
    assert _recall_at_1(KEYWORD_CASES, keyword) == 6
    assert _recall_at_1(KEYWORD_CASES, hybrid) == 6
    for q, page in KEYWORD_CASES + PARAPHRASE_CASES:          # recall@3 is perfect
        assert page in [h["page"] for h in hybrid(q)], q


@pytest.mark.parametrize("query", OFF_TOPIC)
def test_off_topic_queries_still_abstain(indexed, query):
    rows, _ = indexed
    assert _hybrid(query, rows) == []


def test_the_threshold_separates_the_labelled_sets(indexed):
    rows, _ = indexed
    vectors = [r["embedding"] for r in rows]
    best = lambda q: max(embeddings.similarities(embeddings.embed_query(q), vectors))  # noqa: E731
    assert min(best(q) for q, _ in PARAPHRASE_CASES) >= documents.MIN_SIMILARITY
    assert max(best(q) for q in OFF_TOPIC) < documents.MIN_SIMILARITY


# --- through the API, with durable ingestion ----------------------------------

@pytest.fixture
def client(model, fake_db, fake_s3, monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    monkeypatch.setenv("JOB_EXECUTION_MODE", "worker")
    config.reset_settings_cache()
    yield TestClient(app_module.app, raise_server_exceptions=False)
    config.reset_settings_cache()


def test_search_is_hybrid_and_cites_the_closest_sentence(client, fake_db):
    alice = session_headers(fake_db, "alice")
    pid = client.post("/projects", json={"name": "Launch"}, headers=alice).json()["project_id"]
    response = client.post(f"/projects/{pid}/documents", headers=alice,
                           files={"file": ("guide.pdf", make_pdf(GUIDELINES), "application/pdf")})
    assert response.status_code == 201, response.text
    while anyio.run(document_ingest.ingest_one):
        pass
    doc = client.get(f"/projects/{pid}/documents/{response.json()['document_id']}",
                     headers=alice).json()
    assert doc["state"] == "indexed" and doc["embedding_model"] == embeddings.MODEL_ID

    result = client.get(f"/projects/{pid}/knowledge/search",
                        params={"q": "beer or wine near our drink"}, headers=alice).json()
    assert result["retrieval"] == "hybrid" and not result["abstained"]
    assert result["min_similarity"] == documents.MIN_SIMILARITY
    top = result["items"][0]
    assert top["page"] == 2 and top["match"] == "semantic"
    assert top["similarity"] >= documents.MIN_SIMILARITY
    # The page has three sentences; the citation is the one about alcohol.
    assert top["excerpt"] == "Do not show alcohol in any scene featuring the product."

    nothing = client.get(f"/projects/{pid}/knowledge/search",
                         params={"q": "quarterly revenue forecast"}, headers=alice).json()
    assert nothing["abstained"] and nothing["items"] == [] and nothing["retrieval"] == "hybrid"


def test_another_tenant_cannot_reach_embedded_passages(client, fake_db):
    alice = session_headers(fake_db, "alice")
    mallory = session_headers(fake_db, "mallory")
    pid = client.post("/projects", json={"name": "Mine"}, headers=alice).json()["project_id"]
    client.post(f"/projects/{pid}/documents", headers=alice,
                files={"file": ("guide.pdf", make_pdf(GUIDELINES), "application/pdf")})
    while anyio.run(document_ingest.ingest_one):
        pass
    other = client.post("/projects", json={"name": "Theirs"}, headers=mallory).json()["project_id"]
    own = client.get(f"/projects/{other}/knowledge/search",
                     params={"q": "beer or wine near our drink"}, headers=mallory).json()
    assert own["abstained"] and own["retrieval"] == "keyword"   # nothing of theirs is embedded
    assert client.get(f"/projects/{pid}/knowledge/search", params={"q": "beer"},
                      headers=mallory).status_code == 404
