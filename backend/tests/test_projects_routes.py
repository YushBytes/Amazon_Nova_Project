"""Project workspace API (upgrade Phase 2): MongoDB persistence, ownership,
lifecycle, revisions, search and cursor pagination.

Callers hold real server-side sessions (conftest.session_headers) and requests
pass through the real middleware stack. MongoDB is the in-memory fake here;
concurrency, index use and uniqueness are proven against a real MongoDB in
test_integration_mongodb.py, because a fake cannot prove atomicity.

Retired with the DynamoDB marketplace (ADR 0008), and what replaces each
security guarantee the old tests carried:

* "client cannot accept / agent cannot create / non-owner cannot review"
  -> every project is private: non-owners get 404 on read AND write
     (test_*_cannot_* below); agents gain nothing on new projects.
* "marketplace store failure is not an empty list"
  -> test_store_failure_is_503_never_an_empty_list.
* "chat refuses a non-participant before saying 501"
  -> the retired paths answer 410 to everyone and read nothing.
* "no route returns 500 from coroutine misuse" -> test_no_project_route_500s.
"""

import re
import uuid

import pytest
from fastapi.testclient import TestClient

import app as app_module
from conftest import session_headers


@pytest.fixture
def client(fake_db):
    return TestClient(app_module.app, raise_server_exceptions=False)


@pytest.fixture
def alice(fake_db):
    return session_headers(fake_db, "alice")


@pytest.fixture
def bob(fake_db):
    return session_headers(fake_db, "bob")


def _create(client, headers, name="Spring launch", description="30s vertical cut"):
    response = client.post("/projects", json={"name": name, "description": description},
                           headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Create and read
# ---------------------------------------------------------------------------

def test_create_returns_the_persisted_project(client, fake_db, alice):
    body = _create(client, alice)
    assert re.fullmatch(r"[0-9a-f-]{36}", body["project_id"])
    assert body["lifecycle"] == "active" and body["revision"] == 1
    assert body["access"] == "owner" and body["migrated"] is False
    stored = fake_db["projects"].docs[-1]
    assert stored["owner"] == "alice"
    assert stored["name_key"] == "spring launch"
    assert stored["schema_version"] == 1
    assert "legacy" not in stored  # new projects can never gain legacy access


def test_any_signed_in_role_may_create(client, fake_db):
    agent = session_headers(fake_db, "agent_user", "agent")
    assert _create(client, agent)["access"] == "owner"


def test_owner_can_read_it_back(client, alice):
    created = _create(client, alice)
    response = client.get(f"/projects/{created['project_id']}", headers=alice)
    assert response.status_code == 200
    assert response.json() == created


@pytest.mark.parametrize("body", [
    {"name": ""}, {"name": "   "}, {"name": "x" * 121}, {"name": "tab\x07bell"},
    {"name": "ok", "description": "y" * 2001}, {"name": "ok", "owner": "bob"},
    {"name": "ok", "lifecycle": "archived"}, {"name": "ok", "revision": 9},
    {"name": "ok", "project_id": str(uuid.uuid4())}, {"name": {"$gt": ""}},
])
def test_create_validates_and_refuses_server_fields(client, fake_db, alice, body):
    assert client.post("/projects", json=body, headers=alice).status_code == 422
    assert fake_db["projects"].docs == []


def test_names_are_trimmed_and_descriptions_keep_line_breaks(client, alice):
    body = _create(client, alice, name="  Brand refresh  ", description="Line 1\nLine 2\t!")
    assert body["name"] == "Brand refresh"
    assert body["description"] == "Line 1\nLine 2\t!"


def test_anonymous_callers_get_401(client):
    assert client.get("/projects").status_code == 401
    assert client.post("/projects", json={"name": "x"}).status_code == 401
    assert client.get(f"/projects/{uuid.uuid4()}").status_code == 401


def test_mutations_need_the_csrf_token(client, fake_db, alice):
    headers = {"Cookie": alice["Cookie"]}
    response = client.post("/projects", json={"name": "x"}, headers=headers)
    assert response.status_code == 403
    assert fake_db["projects"].docs == []


# ---------------------------------------------------------------------------
# Cross-user isolation (IDOR / BOLA)
# ---------------------------------------------------------------------------

def test_another_user_gets_the_same_404_as_a_missing_project(client, alice, bob):
    pid = _create(client, alice)["project_id"]
    theirs = client.get(f"/projects/{pid}", headers=bob)
    missing = client.get(f"/projects/{uuid.uuid4()}", headers=bob)
    malformed = client.get("/projects/not-a-uuid", headers=bob)
    assert theirs.status_code == missing.status_code == malformed.status_code == 404
    assert theirs.json() == missing.json() == malformed.json()


@pytest.mark.parametrize("action", ["patch", "archive", "restore"])
def test_another_user_cannot_change_a_project(client, fake_db, alice, bob, action):
    pid = _create(client, alice)["project_id"]
    before = dict(fake_db["projects"].docs[-1])
    if action == "patch":
        response = client.patch(f"/projects/{pid}", json={"revision": 1, "name": "pwned"},
                                headers=bob)
    else:
        response = client.post(f"/projects/{pid}/{action}", json={"revision": 1}, headers=bob)
    assert response.status_code == 404
    assert "X-Current-Revision" not in response.headers  # nothing about the record leaks
    assert fake_db["projects"].docs[-1] == before


def test_lists_summaries_and_search_never_cross_owners(client, alice, bob):
    _create(client, alice, name="Alice secret")
    _create(client, bob, name="Bob launch")
    names = [p["name"] for p in client.get("/projects?q=secret", headers=bob).json()["items"]]
    assert names == []
    names = [p["name"] for p in client.get("/projects", headers=bob).json()["items"]]
    assert names == ["Bob launch"]
    assert client.get("/projects/summary", headers=bob).json() == {
        "active": 1, "archived": 0, "assigned": 0}


# ---------------------------------------------------------------------------
# Updates, lifecycle and revisions
# ---------------------------------------------------------------------------

def test_update_changes_only_the_given_fields(client, alice):
    created = _create(client, alice)
    response = client.patch(f"/projects/{created['project_id']}",
                            json={"revision": 1, "description": "New brief"}, headers=alice)
    assert response.status_code == 200
    body = response.json()
    assert body["description"] == "New brief" and body["name"] == created["name"]
    assert body["revision"] == 2


@pytest.mark.parametrize("extra", [{"owner": "bob"}, {"lifecycle": "archived"},
                                   {"project_id": "x"}, {"archived_at": None}])
def test_update_refuses_server_controlled_fields(client, fake_db, alice, extra):
    pid = _create(client, alice)["project_id"]
    response = client.patch(f"/projects/{pid}", json={"revision": 1, "name": "y", **extra},
                            headers=alice)
    assert response.status_code == 422
    assert fake_db["projects"].docs[-1]["owner"] == "alice"


def test_update_needs_something_to_change(client, alice):
    pid = _create(client, alice)["project_id"]
    response = client.patch(f"/projects/{pid}", json={"revision": 1}, headers=alice)
    assert response.status_code == 422


def test_a_stale_revision_is_a_conflict_and_changes_nothing(client, fake_db, alice):
    pid = _create(client, alice)["project_id"]
    client.patch(f"/projects/{pid}", json={"revision": 1, "name": "First"}, headers=alice)
    response = client.patch(f"/projects/{pid}", json={"revision": 1, "name": "Second"},
                            headers=alice)
    assert response.status_code == 409
    assert response.json()["code"] == "revision_conflict"
    assert response.headers["X-Current-Revision"] == "2"
    assert fake_db["projects"].docs[-1]["name"] == "First"


def test_archive_and_restore_round_trip(client, fake_db, alice):
    pid = _create(client, alice)["project_id"]
    archived = client.post(f"/projects/{pid}/archive", json={"revision": 1}, headers=alice)
    assert archived.status_code == 200
    assert archived.json()["lifecycle"] == "archived" and archived.json()["archived_at"]
    restored = client.post(f"/projects/{pid}/restore", json={"revision": 2}, headers=alice)
    assert restored.status_code == 200
    assert restored.json()["lifecycle"] == "active" and restored.json()["archived_at"] is None
    assert restored.json()["revision"] == 3


def test_archived_projects_must_be_restored_before_editing(client, alice):
    pid = _create(client, alice)["project_id"]
    client.post(f"/projects/{pid}/archive", json={"revision": 1}, headers=alice)
    response = client.patch(f"/projects/{pid}", json={"revision": 2, "name": "x"}, headers=alice)
    assert response.status_code == 409
    assert response.json()["code"] == "lifecycle_conflict"


def test_archiving_twice_is_a_conflict_not_a_second_write(client, alice):
    pid = _create(client, alice)["project_id"]
    client.post(f"/projects/{pid}/archive", json={"revision": 1}, headers=alice)
    again = client.post(f"/projects/{pid}/archive", json={"revision": 2}, headers=alice)
    assert again.status_code == 409


def test_there_is_no_permanent_delete(client, alice):
    pid = _create(client, alice)["project_id"]
    assert client.delete(f"/projects/{pid}", headers=alice).status_code == 405


# ---------------------------------------------------------------------------
# Listing, search and pagination
# ---------------------------------------------------------------------------

def test_pages_are_complete_stable_and_bounded(client, alice):
    created = {_create(client, alice, name=f"Project {i:02d}")["project_id"] for i in range(7)}
    seen, cursor, pages = [], None, 0
    while True:
        url = "/projects?limit=3" + (f"&cursor={cursor}" if cursor else "")
        body = client.get(url, headers=alice).json()
        seen += [p["project_id"] for p in body["items"]]
        pages += 1
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert pages == 3 and len(seen) == 7 and set(seen) == created


def test_name_sort_is_alphabetical_and_case_insensitive(client, alice):
    for name in ["beta", "Alpha", "gamma"]:
        _create(client, alice, name=name)
    body = client.get("/projects?sort=name", headers=alice).json()
    assert [p["name"] for p in body["items"]] == ["Alpha", "beta", "gamma"]


def test_lifecycle_filter(client, alice):
    pid = _create(client, alice, name="Old")["project_id"]
    _create(client, alice, name="Current")
    client.post(f"/projects/{pid}/archive", json={"revision": 1}, headers=alice)
    active = [p["name"] for p in client.get("/projects", headers=alice).json()["items"]]
    archived = [p["name"] for p in
                client.get("/projects?lifecycle=archived", headers=alice).json()["items"]]
    assert active == ["Current"] and archived == ["Old"]
    assert client.get("/projects/summary", headers=alice).json()["archived"] == 1


@pytest.mark.parametrize("q", [".*", "(", "[a-z]+", "$where", "\\", "a|b"])
def test_search_is_a_literal_never_a_pattern(client, alice, q):
    _create(client, alice, name="Plain name")
    response = client.get("/projects", params={"q": q}, headers=alice)
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_search_matches_a_case_insensitive_substring(client, alice):
    _create(client, alice, name="Summer Campaign (EU)")
    _create(client, alice, name="Winter")
    names = [p["name"] for p in
             client.get("/projects", params={"q": "campaign (eu"}, headers=alice).json()["items"]]
    assert names == ["Summer Campaign (EU)"]


@pytest.mark.parametrize("query", ["limit=0", "limit=51", "sort=owner", "lifecycle=deleted",
                                   "scope=everyone", "q=" + "x" * 101, "cursor=" + "a" * 513])
def test_invalid_list_parameters_are_refused(client, alice, query):
    assert client.get(f"/projects?{query}", headers=alice).status_code == 422


@pytest.mark.parametrize("cursor", ["garbage!", "e30", "eyJmIjoxfQ"])
def test_unreadable_cursors_are_400(client, alice, cursor):
    _create(client, alice)
    response = client.get(f"/projects?cursor={cursor}", headers=alice)
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_cursor"


def test_a_cursor_cannot_be_replayed_with_other_filters(client, alice):
    for i in range(3):
        _create(client, alice, name=f"P{i}")
    cursor = client.get("/projects?limit=1", headers=alice).json()["next_cursor"]
    assert client.get(f"/projects?limit=1&sort=name&cursor={cursor}",
                      headers=alice).status_code == 400


def test_a_cursor_from_another_user_only_pages_the_callers_own_list(client, alice, bob):
    for i in range(3):
        _create(client, alice, name=f"A{i}")
    cursor = client.get("/projects?limit=1", headers=alice).json()["next_cursor"]
    body = client.get(f"/projects?limit=5&cursor={cursor}", headers=bob).json()
    assert body["items"] == []


# ---------------------------------------------------------------------------
# Migrated legacy projects: read-only for the assigned agent
# ---------------------------------------------------------------------------

def _legacy(fake_db, agent="agent_user"):
    import migrate_projects

    item = {"project_id": str(uuid.uuid4()), "sk": "metadata", "title": "Old brief",
            "requirements": "From the marketplace", "client_id": "alice", "agent_id": agent,
            "status": "IN_PROGRESS", "created_at": "2026-10-19T00:00:00+00:00"}
    doc, reason = migrate_projects.transform(item)
    assert doc is not None, reason
    fake_db["projects"].insert_raw(doc)
    return doc["project_id"]


def test_assigned_agent_can_read_but_not_change_a_legacy_project(client, fake_db):
    agent = session_headers(fake_db, "agent_user", "agent")
    pid = _legacy(fake_db)
    read = client.get(f"/projects/{pid}", headers=agent)
    assert read.status_code == 200
    assert read.json()["access"] == "assigned" and read.json()["migrated"] is True
    write = client.patch(f"/projects/{pid}", json={"revision": 1, "name": "x"}, headers=agent)
    assert write.status_code == 403 and write.json()["code"] == "read_only"
    archive = client.post(f"/projects/{pid}/archive", json={"revision": 1}, headers=agent)
    assert archive.status_code == 403
    assert fake_db["projects"].docs[-1]["name"] == "Old brief"


def test_assigned_projects_list_separately_and_count_in_the_summary(client, fake_db):
    agent = session_headers(fake_db, "agent_user", "agent")
    _legacy(fake_db)
    assert client.get("/projects", headers=agent).json()["items"] == []
    assigned = client.get("/projects?scope=assigned", headers=agent).json()["items"]
    assert [p["name"] for p in assigned] == ["Old brief"]
    assert client.get("/projects/summary", headers=agent).json()["assigned"] == 1


def test_another_agent_cannot_read_a_legacy_project(client, fake_db):
    pid = _legacy(fake_db)
    other = session_headers(fake_db, "other_agent", "agent")
    assert client.get(f"/projects/{pid}", headers=other).status_code == 404


def test_the_owner_can_edit_a_migrated_project(client, fake_db, alice):
    pid = _legacy(fake_db)
    response = client.patch(f"/projects/{pid}", json={"revision": 1, "name": "Renamed"},
                            headers=alice)
    assert response.status_code == 200
    assert fake_db["projects"].docs[-1]["legacy"]["agent_id"] == "agent_user"


# ---------------------------------------------------------------------------
# Retired marketplace endpoints (ADR 0008)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("method,path", [
    ("get", "/projects/marketplace"),
    ("patch", f"/projects/{uuid.uuid4()}/accept"),
    ("post", f"/projects/{uuid.uuid4()}/upload-init"),
    ("post", f"/projects/{uuid.uuid4()}/review"),
    ("post", f"/projects/{uuid.uuid4()}/chat"),
])
def test_retired_endpoints_answer_410(client, alice, method, path):
    response = getattr(client, method)(path, headers=alice)
    assert response.status_code == 410
    assert response.json()["code"] == "endpoint_retired"


# ---------------------------------------------------------------------------
# Failures are reported, never disguised
# ---------------------------------------------------------------------------

@pytest.fixture
def broken_store(fake_db, monkeypatch):
    from pymongo.errors import ServerSelectionTimeoutError

    import project_repo

    async def down():
        raise ServerSelectionTimeoutError("no servers")

    monkeypatch.setattr(project_repo, "get_database", down)


def test_store_failure_is_503_never_an_empty_list(client, alice, broken_store):
    response = client.get("/projects", headers=alice)
    assert response.status_code == 503
    assert response.json()["code"] == "store_unavailable"
    assert "items" not in response.json()


def test_a_failed_create_is_never_reported_as_created(client, alice, broken_store):
    response = client.post("/projects", json={"name": "x"}, headers=alice)
    assert response.status_code == 503
    assert "Server" not in response.text and "mongo" not in response.text.lower()


def test_no_project_route_500s(client, alice):
    pid = _create(client, alice)["project_id"]
    for method, path, body in [
        ("get", "/projects", None), ("get", "/projects/summary", None),
        ("get", f"/projects/{pid}", None),
        ("patch", f"/projects/{pid}", {"revision": 1, "name": "y"}),
        ("post", f"/projects/{pid}/archive", {"revision": 2}),
        ("post", f"/projects/{pid}/restore", {"revision": 3}),
    ]:
        kwargs = {"json": body} if body else {}
        response = getattr(client, method)(path, headers=alice, **kwargs)
        assert response.status_code < 500, (method, path, response.text)
