"""Semantic retrieval without the model (ADR 0019): fusion, fail-closed model
verification, configuration and graceful degradation. The real model is
exercised in test_embeddings_model.py."""

from __future__ import annotations

import hashlib

import pytest

import config
import document_ingest
import documents
import embeddings


@pytest.fixture(autouse=True)
def _fresh_model_state():
    embeddings.reset()
    yield
    embeddings.reset()


def _chunk(index, page, text, **extra):
    return {"index": index, "page": page, "start": 0, "end": len(text), "text": text,
            "terms": documents.term_counts(text), "length": len(documents.tokens(text)),
            "document_id": "doc_0000000000000001", "version": 1, "filename": "g.txt", **extra}


ROWS = [
    _chunk(0, 1, "The red wordmark must appear in the final five seconds.", embedding=b"v0"),
    _chunk(1, 2, "Footage must not show competitor cans or vending machines.", embedding=b"v1"),
    _chunk(2, 3, "Talent must wear seat belts in every driving scene.", embedding=b"v2"),
]


def test_without_similarities_the_ranking_is_the_keyword_ranking():
    hits = documents.rank("competitor cans", ROWS)
    assert [h["page"] for h in hits] == [2]
    assert hits[0]["match"] == "keyword" and hits[0]["similarity"] is None


def test_a_passage_relevant_by_meaning_alone_is_returned_and_labelled():
    # No word in common with any chunk: keyword retrieval abstains...
    assert documents.rank("passengers buckled up", ROWS) == []
    # ...and a similarity above the threshold makes page 3 relevant.
    sims = {0: 0.41, 1: 0.44, 2: documents.MIN_SIMILARITY + 0.02}
    hits = documents.rank("passengers buckled up", ROWS, similarity=sims)
    assert [h["page"] for h in hits] == [3]
    assert hits[0]["match"] == "semantic" and hits[0]["score"] == 0.0


def test_below_the_threshold_nothing_is_invented():
    sims = {i: documents.MIN_SIMILARITY - 0.01 for i in range(3)}
    assert documents.rank("quarterly revenue forecast", ROWS, similarity=sims) == []


def test_fusion_rewards_agreement_and_never_returns_the_vector():
    sims = {0: 0.62, 1: 0.75, 2: 0.30}
    hits = documents.rank("competitor cans", ROWS, similarity=sims)
    assert hits[0]["page"] == 2 and hits[0]["match"] == "both"
    assert [h["page"] for h in hits] == [2, 1]
    assert all("embedding" not in h for h in hits)


def test_top_k_still_bounds_semantic_results():
    rows = [_chunk(i, 1, f"unrelated passage {i}") for i in range(20)]
    sims = {i: 0.9 for i in range(20)}
    assert len(documents.rank("anything", rows, top_k=50, similarity=sims)) == documents.MAX_TOP_K


def test_sentences_split_and_normalise():
    assert documents.sentences("One.  Two!\n\nThree?") == ["One.", "Two!", "Three?"]


# --- model integrity: fail closed ---------------------------------------------

def _model_files(tmp_path, *, corrupt=None, missing=None):
    for name, digest in embeddings.MODEL_FILES.items():
        if name == missing:
            continue
        (tmp_path / name).write_bytes(b"tampered" if name == corrupt else b"x")
    return tmp_path


def test_a_missing_model_file_is_refused(tmp_path):
    _model_files(tmp_path, missing=next(iter(embeddings.MODEL_FILES)))
    with pytest.raises(embeddings.EmbeddingUnavailable, match="missing"):
        embeddings.verify_model_dir(tmp_path)


def test_a_file_that_does_not_match_its_pinned_hash_is_refused(tmp_path):
    _model_files(tmp_path)
    with pytest.raises(embeddings.EmbeddingUnavailable, match="checksum"):
        embeddings.verify_model_dir(tmp_path)


def test_every_pin_is_a_sha256_and_the_revision_is_a_full_commit():
    assert len(embeddings.MODEL_REVISION) == 40
    assert all(len(h) == 64 and int(h, 16) >= 0 for h in embeddings.MODEL_FILES.values())
    assert hashlib.sha256(b"").hexdigest() not in embeddings.MODEL_FILES.values()


def test_a_configured_directory_is_verified_not_trusted(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    monkeypatch.setenv("EMBEDDING_MODEL_DIR", str(_model_files(tmp_path)))
    status = embeddings.status()
    assert status["available"] is False and "checksum" in status["reason"]
    assert str(tmp_path) not in status["reason"]          # no path leaks to a client


def test_a_load_failure_is_remembered_not_retried_per_request(tmp_path, monkeypatch):
    calls = []

    def broken(_directory):
        calls.append(1)
        raise embeddings.EmbeddingUnavailable("The embedding model file x is missing.")

    monkeypatch.setenv("EMBEDDING_MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(embeddings, "verify_model_dir", broken)
    for _ in range(3):
        with pytest.raises(embeddings.EmbeddingUnavailable):
            embeddings.embed_query("q")
    assert calls == [1]


# --- configuration ------------------------------------------------------------

def test_provider_configuration(monkeypatch):
    monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
    assert config.load_embedding_provider() == "local"
    monkeypatch.setenv("EMBEDDING_PROVIDER", " None ")
    assert config.load_embedding_provider() == "none"
    monkeypatch.setenv("EMBEDDING_PROVIDER", "titan")
    with pytest.raises(config.ConfigurationError):
        config.load_embedding_provider()


def test_status_when_disabled_says_so():
    assert embeddings.status() == {
        "provider": "none", "model": None, "available": False,
        "reason": "Semantic retrieval is not enabled on this deployment."}


# --- degradation --------------------------------------------------------------

def test_ingestion_without_a_model_still_indexes_for_keywords(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")

    def unavailable(_texts):
        raise embeddings.EmbeddingUnavailable("The embedding model could not be downloaded.")

    monkeypatch.setattr(embeddings, "embed_passages", unavailable)
    rows, fields = document_ingest.build(b"Never show the logo on a busy background.", "txt")
    assert rows and fields["embedding_model"] is None
    assert all("embedding" not in r for r in rows)
    assert documents.rank("logo busy background", rows)


def test_ingestion_records_the_model_with_every_vector(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    monkeypatch.setattr(embeddings, "embed_passages", lambda texts: [b"v"] * len(texts))
    rows, fields = document_ingest.build(b"Never show the logo on a busy background.", "txt")
    assert fields["embedding_model"] == embeddings.MODEL_ID
    assert all(r["embedding"] == b"v" and r["embedding_model"] == embeddings.MODEL_ID
               for r in rows)


def test_disabled_provider_never_touches_the_model(monkeypatch):
    def forbidden(_texts):
        raise AssertionError("the model must not be used when the provider is none")

    monkeypatch.setattr(embeddings, "embed_passages", forbidden)
    rows, fields = document_ingest.build(b"Never show the logo on a busy background.", "txt")
    assert fields["embedding_model"] is None and rows
