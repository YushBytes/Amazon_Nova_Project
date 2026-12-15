"""Upgrade Phase 2 against a REAL MongoDB: races, uniqueness and index use.

A fake database cannot prove atomicity, so every claim of the form "of two
concurrent requests exactly one wins" is tested here, with requests running
concurrently in one event loop through the real ASGI app (httpx +
ASGITransport) and the real driver.

Skips unless MONGODB_TEST_URL names a disposable test database; the safety
guard and fixtures are shared with test_integration_mongodb.py.
"""

from __future__ import annotations

import asyncio
import uuid

import httpx
import pytest

from test_integration_mongodb import mongo_url, motor_db, patched_db  # noqa: F401

pytestmark = pytest.mark.requires_mongodb

ORIGIN = "http://localhost:3000"
PASSWORD = "a long and memorable passphrase"
NEW_PASSWORD = "another long passphrase!"


@pytest.fixture
async def ready_db(patched_db):  # noqa: F811
    import db_init

    results = await db_init.initialize_database(strict=True)
    assert all(results.values()), results
    return patched_db


def _browser():
    import app as app_module

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app),
                             base_url="http://testserver", headers={"Origin": ORIGIN})


async def _signup(browser, email="ada@example.com", password=PASSWORD):
    response = await browser.post("/auth/signup", json={
        "email": email, "password": password, "display_name": "Ada"})
    assert response.status_code == 201, response.text
    return response.json()["csrf_token"]


async def _login(browser, email="ada@example.com", password=PASSWORD):
    return await browser.post("/auth/login", json={"login": email, "password": password})


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    """These tests fire bursts on purpose; the limiter is tested elsewhere."""
    import app as app_module
    from conftest import _find_rate_limiter

    monkeypatch.setattr(_find_rate_limiter(app_module.app), "enabled", False)


# ---------------------------------------------------------------------------
# Indexes
# ---------------------------------------------------------------------------

async def test_phase2_indexes_exist_with_the_intended_options(ready_db):
    users = await ready_db["users"].index_information()
    assert users["email_1"]["unique"] is True
    assert users["email_1"]["partialFilterExpression"] == {"email": {"$type": "string"}}
    sessions_ix = await ready_db["sessions"].index_information()
    assert sessions_ix["token_hash_1"]["unique"] is True
    assert sessions_ix["expires_at_1"]["expireAfterSeconds"] == 0
    projects_ix = await ready_db["projects"].index_information()
    assert projects_ix["project_id_1"]["unique"] is True
    assert projects_ix["owner_lifecycle_updated"]["key"] == [
        ("owner", 1), ("lifecycle", 1), ("updated_at", -1), ("project_id", -1)]
    assert projects_ix["owner_lifecycle_name"]["key"] == [
        ("owner", 1), ("lifecycle", 1), ("name_key", 1), ("project_id", 1)]
    assert "partialFilterExpression" in projects_ix["legacy_agent"]


async def test_legacy_accounts_without_email_coexist_under_the_unique_index(ready_db):
    await ready_db["users"].insert_one({"username": "old1", "role": "client"})
    await ready_db["users"].insert_one({"username": "old2", "role": "client"})
    from pymongo.errors import DuplicateKeyError

    await ready_db["users"].insert_one({"username": "n1", "email": "x@example.com"})
    with pytest.raises(DuplicateKeyError):
        await ready_db["users"].insert_one({"username": "n2", "email": "x@example.com"})


# ---------------------------------------------------------------------------
# Registration races
# ---------------------------------------------------------------------------

async def test_concurrent_registration_of_one_email_creates_exactly_one_account(ready_db):
    browsers = [_browser() for _ in range(6)]
    try:
        responses = await asyncio.gather(*[
            b.post("/auth/signup", json={"email": "race@example.com", "password": PASSWORD,
                                         "display_name": "R"}) for b in browsers])
    finally:
        await asyncio.gather(*[b.aclose() for b in browsers])
    codes = sorted(r.status_code for r in responses)
    assert codes == [201] + [409] * 5, codes
    assert await ready_db["users"].count_documents({"email": "race@example.com"}) == 1


# ---------------------------------------------------------------------------
# Password change, sign-in, logout: what concurrency can and cannot do
# ---------------------------------------------------------------------------

async def test_a_login_that_read_the_old_password_gets_a_dead_session(ready_db):
    """The exact interleaving the security epoch exists for: sign-in verified
    the OLD password and read epoch 0, then the password change commits, then
    sign-in stores its session. That session must not work."""
    import sessions

    async with _browser() as owner:
        csrf = await _signup(owner)
        user = await ready_db["users"].find_one({"email": "ada@example.com"})
        stale_epoch = user["auth_epoch"]  # what the racing sign-in read
        changed = await owner.post("/auth/password", headers={"X-CSRF-Token": csrf},
                                   json={"current_password": PASSWORD,
                                         "new_password": NEW_PASSWORD})
        assert changed.status_code == 200
        token, _ = await sessions.create(user["username"], stale_epoch)
        assert await sessions.resolve(token) is None


@pytest.mark.parametrize("attempt", range(5))
async def test_concurrent_login_and_password_change_never_leave_an_old_password_session(
    ready_db, attempt
):
    async with _browser() as owner, _browser() as attacker:
        csrf = await _signup(owner)
        login, change = await asyncio.gather(
            _login(attacker),
            owner.post("/auth/password", headers={"X-CSRF-Token": csrf},
                       json={"current_password": PASSWORD, "new_password": NEW_PASSWORD}),
        )
        assert change.status_code == 200
        # Whatever the interleaving, the old-password sign-in has no session.
        assert login.status_code in (200, 401)
        assert (await attacker.get("/auth/session")).status_code == 401
        assert (await owner.get("/auth/session")).status_code == 200


async def test_concurrent_password_changes_have_exactly_one_winner(ready_db):
    async with _browser() as a:
        csrf = await _signup(a)
        cookie = a.cookies
        async with _browser() as b:
            b.cookies = httpx.Cookies(cookie)
            first, second = await asyncio.gather(
                a.post("/auth/password", headers={"X-CSRF-Token": csrf},
                       json={"current_password": PASSWORD, "new_password": NEW_PASSWORD}),
                b.post("/auth/password", headers={"X-CSRF-Token": csrf},
                       json={"current_password": PASSWORD, "new_password": NEW_PASSWORD + "2"}),
            )
    codes = sorted([first.status_code, second.status_code])
    # The loser either lost the conditional write (409) or found its session
    # already invalidated by the winner's epoch bump (401).
    assert codes in ([200, 401], [200, 409]), codes
    user = await ready_db["users"].find_one({"email": "ada@example.com"})
    assert user["auth_epoch"] == 1


async def test_logout_racing_a_mutation_leaves_the_session_dead(ready_db):
    """Revocation stops requests that START after it. A request authorized
    just before may complete - documented, and asserted honestly here."""
    async with _browser() as browser:
        csrf = await _signup(browser)
        headers = {"X-CSRF-Token": csrf}
        logout, update = await asyncio.gather(
            browser.post("/auth/logout", headers=headers),
            browser.patch("/auth/me", headers=headers, json={"display_name": "Raced"}),
        )
        assert logout.status_code == 204
        assert update.status_code in (200, 401)
        assert (await browser.get("/auth/session")).status_code == 401


async def test_sign_out_other_sessions_against_a_real_server(ready_db):
    async with _browser() as here, _browser() as elsewhere:
        csrf = await _signup(here)
        assert (await _login(elsewhere)).status_code == 200
        response = await here.post("/auth/sessions/revoke-others",
                                   headers={"X-CSRF-Token": csrf})
        assert response.status_code == 200
        assert (await elsewhere.get("/auth/session")).status_code == 401
        assert (await here.get("/auth/session")).status_code == 200


# ---------------------------------------------------------------------------
# Projects: one winner per revision, and real index use
# ---------------------------------------------------------------------------

async def _project(browser, csrf, name="Spring"):
    response = await browser.post("/projects", headers={"X-CSRF-Token": csrf},
                                  json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["project_id"]


async def test_concurrent_updates_from_one_revision_have_one_winner(ready_db):
    async with _browser() as browser:
        csrf = await _signup(browser)
        pid = await _project(browser, csrf)
        responses = await asyncio.gather(*[
            browser.patch(f"/projects/{pid}", headers={"X-CSRF-Token": csrf},
                          json={"revision": 1, "name": f"Edit {i}"}) for i in range(8)])
    codes = sorted(r.status_code for r in responses)
    assert codes == [200] + [409] * 7, codes
    doc = await ready_db["projects"].find_one({"project_id": pid})
    assert doc["revision"] == 2
    winner = next(r for r in responses if r.status_code == 200).json()["name"]
    assert doc["name"] == winner


async def test_concurrent_archive_and_restore_cannot_both_apply(ready_db):
    async with _browser() as browser:
        csrf = await _signup(browser)
        pid = await _project(browser, csrf)
        h = {"X-CSRF-Token": csrf}
        archives = await asyncio.gather(*[
            browser.post(f"/projects/{pid}/archive", headers=h, json={"revision": 1})
            for _ in range(5)])
        assert sorted(r.status_code for r in archives) == [200] + [409] * 4
        restore, edit = await asyncio.gather(
            browser.post(f"/projects/{pid}/restore", headers=h, json={"revision": 2}),
            browser.patch(f"/projects/{pid}", headers=h, json={"revision": 2, "name": "x"}),
        )
    # The edit targeted revision 2 of an ACTIVE project; the project was
    # archived at revision 2, so the edit can never apply.
    assert restore.status_code == 200 and edit.status_code == 409
    doc = await ready_db["projects"].find_one({"project_id": pid})
    assert doc["lifecycle"] == "active" and doc["name"] == "Spring" and doc["revision"] == 3


async def test_another_user_cannot_change_a_project_on_a_real_server(ready_db):
    async with _browser() as alice, _browser() as bob:
        a_csrf = await _signup(alice)
        b_csrf = await _signup(bob, email="bob@example.com")
        pid = await _project(alice, a_csrf)
        response = await bob.patch(f"/projects/{pid}", headers={"X-CSRF-Token": b_csrf},
                                   json={"revision": 1, "name": "pwned"})
        assert response.status_code == 404
        assert (await bob.get(f"/projects/{pid}")).status_code == 404
    doc = await ready_db["projects"].find_one({"project_id": pid})
    assert doc["name"] == "Spring" and doc["revision"] == 1


async def _seed_projects(db, owner, count):
    import project_repo

    base = project_repo._now()
    from datetime import timedelta

    await db["projects"].insert_many([{
        "project_id": str(uuid.uuid4()), "owner": owner, "name": f"Project {i:05d}",
        "name_key": f"project {i:05d}", "description": "", "lifecycle": "active",
        "created_at": base, "updated_at": base - timedelta(seconds=i % 97),
        "archived_at": None, "revision": 1, "schema_version": 1,
    } for i in range(count)])


def _stages(plan):
    found = []

    def walk(node):
        if isinstance(node, dict):
            if "stage" in node:
                found.append(node["stage"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(plan)
    return found


@pytest.mark.parametrize("sort,index", [("updated", "owner_lifecycle_updated"),
                                        ("name", "owner_lifecycle_name")])
async def test_listing_uses_its_index_and_reads_one_page_of_documents(ready_db, sort, index):
    import project_repo

    await _seed_projects(ready_db, "big", 2000)
    await _seed_projects(ready_db, "small", 30)
    order = ([("updated_at", -1), ("project_id", -1)] if sort == "updated"
             else [("name_key", 1), ("project_id", 1)])
    plan = await ready_db["projects"].find(
        {"owner": "big", "lifecycle": "active"}).sort(order).limit(21).explain()
    stages = _stages(plan["queryPlanner"]["winningPlan"])
    assert "IXSCAN" in stages and "SORT" not in stages and "COLLSCAN" not in stages, stages
    assert index in str(plan["queryPlanner"]["winningPlan"])
    stats = plan["executionStats"]
    assert stats["totalDocsExamined"] <= 21, stats["totalDocsExamined"]

    # The same through the repository, across every page: complete, no repeats.
    seen, cursor = [], None
    while True:
        docs, cursor = await project_repo.list_page(
            "small", scope="owned", lifecycle="active", sort=sort, q="", limit=7, cursor=cursor)
        seen += [d["project_id"] for d in docs]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 30


async def test_search_cost_is_bounded_by_one_owners_projects(ready_db):
    """Substring search is linear in the caller's own project count - the
    documented limitation - and never touches another owner's documents."""
    await _seed_projects(ready_db, "big", 2000)
    await _seed_projects(ready_db, "small", 30)
    plan = await ready_db["projects"].find({"$and": [
        {"owner": "small", "lifecycle": "active"},
        {"name_key": {"$regex": "000"}},
    ]}).sort([("updated_at", -1), ("project_id", -1)]).limit(21).explain()
    stats = plan["executionStats"]
    assert stats["totalKeysExamined"] <= 31 and stats["totalDocsExamined"] <= 30, stats


# ---------------------------------------------------------------------------
# Migration against a real destination
# ---------------------------------------------------------------------------

class _PagedTable:
    def __init__(self, items, page=2):
        self.items, self.page = items, page

    def scan(self, ExclusiveStartKey=None):
        start = ExclusiveStartKey["i"] if ExclusiveStartKey else 0
        chunk = self.items[start:start + self.page]
        out = {"Items": chunk}
        if start + self.page < len(self.items):
            out["LastEvaluatedKey"] = {"i": start + self.page}
        return out


def _item(**overrides):
    item = {"project_id": str(uuid.uuid4()), "sk": "metadata", "title": "Old",
            "requirements": "Brief", "client_id": "alice", "agent_id": "agent_user",
            "status": "SUBMITTED", "created_at": "2026-10-19T00:00:00+00:00"}
    item.update(overrides)
    return item


async def test_migration_is_idempotent_and_never_overwrites(ready_db):
    import migrate_projects

    items = [_item() for _ in range(5)]
    table = _PagedTable(items)
    first = await migrate_projects.run(table, ready_db, "apply")
    assert first.inserted == 5 and not first.unresolved
    again = await migrate_projects.run(table, ready_db, "apply")
    assert again.inserted == 0 and again.already_present == 5
    # Edited in MongoDB after migration: still "present", never reverted.
    await ready_db["projects"].update_one({"project_id": items[0]["project_id"]},
                                          {"$set": {"name": "Edited"}})
    await migrate_projects.run(table, ready_db, "apply")
    doc = await ready_db["projects"].find_one({"project_id": items[0]["project_id"]})
    assert doc["name"] == "Edited"
    # The source changed after migration: a conflict, reported, not applied.
    items[1]["title"] = "Changed at the source"
    report = await migrate_projects.run(table, ready_db, "apply")
    assert report.conflicts == [items[1]["project_id"]] and report.unresolved
    verify = await migrate_projects.run(_PagedTable(items[2:]), ready_db, "verify")
    assert not verify.unresolved and verify.already_present == 3
