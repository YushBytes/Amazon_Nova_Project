"""Guideline document routes, durable ingestion and grounded retrieval
(upgrade Phase 5). In-memory MongoDB and S3; real PDFs built at test time."""

from __future__ import annotations

import anyio
import pytest
from fastapi.testclient import TestClient

import app as app_module
import config
import document_ingest
import document_repo
from conftest import session_headers
from pdfs import GUIDELINES, make_pdf


@pytest.fixture(autouse=True)
def _worker_mode(monkeypatch):
    monkeypatch.setenv("JOB_EXECUTION_MODE", "worker")
    config.reset_settings_cache()
    yield
    config.reset_settings_cache()


@pytest.fixture
def client(fake_db, fake_s3):
    return TestClient(app_module.app, raise_server_exceptions=False)


@pytest.fixture
def alice(fake_db):
    return session_headers(fake_db, "alice")


@pytest.fixture
def mallory(fake_db):
    return session_headers(fake_db, "mallory")


PDF = make_pdf(GUIDELINES)


def _project(client, headers, name="Launch"):
    return client.post("/projects", json={"name": name}, headers=headers).json()["project_id"]


def _upload(client, headers, pid, data=PDF, name="guide.pdf"):
    return client.post(f"/projects/{pid}/documents", headers=headers,
                       files={"file": (name, data, "application/pdf")})


def _ingest_all():
    while anyio.run(document_ingest.ingest_one):
        pass


def test_upload_queues_then_the_worker_indexes_with_page_provenance(client, alice, fake_s3):
    pid = _project(client, alice)
    response = _upload(client, alice, pid)
    assert response.status_code == 201, response.text
    doc = response.json()
    assert doc["state"] == "queued" and doc["version"] == 0
    stored = [k for (_, k) in fake_s3.objects if k.startswith(f"documents/{pid}/")]
    assert stored and fake_s3.puts[-1]["ServerSideEncryption"] == "AES256"

    _ingest_all()
    indexed = client.get(f"/projects/{pid}/documents/{doc['document_id']}", headers=alice).json()
    assert indexed["state"] == "indexed" and indexed["version"] == 1
    assert indexed["pages"] == 4 and indexed["pages_without_text"] == 1
    assert any(s["page"] == 2 and s["kind"] == "prohibited_visual" for s in indexed["suggestions"])
    page2 = client.get(f"/projects/{pid}/documents/{doc['document_id']}/passages?page=2",
                       headers=alice).json()["items"]
    assert page2 and all(p["page"] == 2 for p in page2)


def test_search_cites_the_page_and_abstains_without_evidence(client, alice):
    pid = _project(client, alice)
    _upload(client, alice, pid)
    _ingest_all()
    hit = client.get(f"/projects/{pid}/knowledge/search", params={"q": "competitor cans"},
                     headers=alice).json()
    assert not hit["abstained"] and hit["items"][0]["page"] == 2
    assert hit["items"][0]["filename"] == "guide.pdf"
    none = client.get(f"/projects/{pid}/knowledge/search",
                      params={"q": "quarterly revenue forecast"}, headers=alice).json()
    assert none == {"query": "quarterly revenue forecast", "abstained": True, "items": [],
                    "min_score": none["min_score"], "retrieval": "keyword",
                    "min_similarity": None}
    assert hit["retrieval"] == "keyword" and hit["items"][0]["match"] == "keyword"


def test_retrieval_never_crosses_tenants_or_projects(client, alice, mallory):
    mine = _project(client, alice, "Mine")
    other_project = _project(client, alice, "Other")
    theirs = _project(client, mallory, "Theirs")
    _upload(client, mallory, theirs)
    _upload(client, alice, other_project)
    _ingest_all()
    for pid, headers in ((mine, alice),):
        result = client.get(f"/projects/{pid}/knowledge/search",
                            params={"q": "competitor cans"}, headers=headers).json()
        assert result["abstained"] and result["items"] == []
    # Nor can she search or read Mallory's project or document.
    assert client.get(f"/projects/{theirs}/knowledge/search", params={"q": "cans"},
                      headers=alice).status_code == 404
    doc_id = client.get(f"/projects/{theirs}/documents", headers=mallory).json()["items"][0]["document_id"]
    for path in (f"/projects/{theirs}/documents/{doc_id}",
                 f"/projects/{mine}/documents/{doc_id}",
                 f"/projects/{mine}/documents/{doc_id}/passages"):
        assert client.get(path, headers=alice).status_code == 404, path
    assert client.delete(f"/projects/{mine}/documents/{doc_id}", headers=alice).status_code == 404


@pytest.mark.parametrize("name,data,status,code", [
    ("guide.docx", b"PK\x03\x04", 415, "unsupported_document"),
    ("empty.txt", b"", 422, "empty_document"),
])
def test_unsupported_or_empty_uploads_are_refused(client, alice, name, data, status, code):
    pid = _project(client, alice)
    response = _upload(client, alice, pid, data, name)
    assert response.status_code == status and response.json()["code"] == code


def test_oversized_uploads_are_refused_while_reading(client, alice, monkeypatch):
    import documents

    monkeypatch.setattr(documents, "MAX_DOCUMENT_BYTES", 1024)
    pid = _project(client, alice)
    response = _upload(client, alice, pid, b"x" * 2048, "big.txt")
    assert response.status_code == 413


def test_the_same_content_twice_is_a_duplicate(client, alice):
    pid = _project(client, alice)
    assert _upload(client, alice, pid).status_code == 201
    again = _upload(client, alice, pid, name="renamed.pdf")
    assert again.status_code == 409 and again.json()["code"] == "duplicate_document"


def test_a_malformed_document_fails_with_a_safe_message(client, alice):
    pid = _project(client, alice)
    doc = _upload(client, alice, pid, make_pdf(["x"], encrypt="pw"), "locked.pdf").json()
    _ingest_all()
    failed = client.get(f"/projects/{pid}/documents/{doc['document_id']}", headers=alice).json()
    assert failed["state"] == "failed" and failed["error"] == "Password-protected PDFs are not supported."


def test_a_storage_outage_requeues_until_attempts_run_out(client, alice, fake_s3):
    pid = _project(client, alice)
    doc = _upload(client, alice, pid).json()
    fake_s3.fail_get = "SlowDown"
    for _ in range(document_repo.MAX_ATTEMPTS):
        assert anyio.run(document_ingest.ingest_one)
    final = client.get(f"/projects/{pid}/documents/{doc['document_id']}", headers=alice).json()
    assert final["state"] == "failed" and "reindex" in final["error"].lower()
    assert anyio.run(document_ingest.ingest_one) is False


def test_reindex_publishes_a_new_version_and_drops_the_old_chunks(client, alice, fake_db):
    pid = _project(client, alice)
    doc = _upload(client, alice, pid).json()
    _ingest_all()
    again = client.post(f"/projects/{pid}/documents/{doc['document_id']}/reindex", headers=alice)
    assert again.status_code == 200 and again.json()["state"] == "queued"
    busy = client.post(f"/projects/{pid}/documents/{doc['document_id']}/reindex", headers=alice)
    assert busy.status_code == 409
    _ingest_all()
    current = client.get(f"/projects/{pid}/documents/{doc['document_id']}", headers=alice).json()
    assert current["version"] == 2
    versions = {c["version"] for c in fake_db["document_chunks"].docs}
    assert versions == {2}


def test_delete_removes_the_document_its_index_and_its_bytes(client, alice, fake_db, fake_s3):
    pid = _project(client, alice)
    doc = _upload(client, alice, pid).json()
    _ingest_all()
    assert client.delete(f"/projects/{pid}/documents/{doc['document_id']}", headers=alice).status_code == 204
    assert fake_db["document_chunks"].docs == []
    assert not [k for (_, k) in fake_s3.objects if k.startswith("documents/")]
    assert client.get(f"/projects/{pid}/knowledge/search", params={"q": "cans"},
                      headers=alice).json()["abstained"]


def test_an_archived_project_takes_no_new_documents(client, alice):
    pid = _project(client, alice)
    project = client.get(f"/projects/{pid}", headers=alice).json()
    client.post(f"/projects/{pid}/archive", json={"revision": project["revision"]}, headers=alice)
    response = _upload(client, alice, pid)
    assert response.status_code == 409 and response.json()["code"] == "project_archived"


def test_a_lost_claim_discards_its_chunks(client, alice, fake_db, monkeypatch):
    pid = _project(client, alice)
    _upload(client, alice, pid)
    real_finish = document_repo.finish

    async def stolen(doc, claim_id, **kwargs):
        for d in fake_db["documents"].docs:
            d["claim_id"] = "someone-else"
        return await real_finish(doc, claim_id, **kwargs)

    monkeypatch.setattr(document_repo, "finish", stolen)
    _ingest_all_once = anyio.run(document_ingest.ingest_one)
    assert _ingest_all_once
    assert fake_db["document_chunks"].docs == []
