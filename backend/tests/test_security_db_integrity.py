"""Phase 3.5: account uniqueness and video-ownership integrity.

References: `docs/SECURITY_IMPLEMENTATION_PLAN.md` items 33 (no
`users.username` unique index) and 34 (pre-Phase-3 uploads without ownership).

The delicate requirement is that creating a unique index on a collection that
already holds duplicates must **fail safely**: no account may be deleted,
merged, or renamed to make the migration succeed, and the diagnostic must not
leak the conflicting usernames.

All accounts and ids here are synthetic.
"""

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

import app as app_module
import auth
import db_init
import video_repo
from conftest import media_token_for, session_headers

GOOD_PASSWORD = "a-sufficiently-long-password"


@pytest.fixture
def client():
    return TestClient(app_module.app, raise_server_exceptions=False)


def _alice():
    return session_headers(None, 'alice', 'client')


# ---------------------------------------------------------------------------
# duplicate detection
# ---------------------------------------------------------------------------

async def test_no_duplicates_reported_for_a_clean_collection(fake_db):
    await fake_db["users"].insert_one({"username": "a1", "role": "client"})
    await fake_db["users"].insert_one({"username": "a2", "role": "client"})

    counts = await db_init.find_duplicate_username_counts(fake_db)
    assert counts == {"groups": 0, "extra_documents": 0}


async def test_duplicates_are_counted_accurately(fake_db):
    users = fake_db["users"]
    # Seed pre-existing bad data, bypassing index checks.
    users.insert_raw({"username": "dupe", "role": "client"})
    users.insert_raw({"username": "dupe", "role": "client"})
    users.insert_raw({"username": "dupe", "role": "agent"})
    users.insert_raw({"username": "other", "role": "client"})
    users.insert_raw({"username": "other", "role": "client"})
    users.insert_raw({"username": "unique", "role": "client"})

    counts = await db_init.find_duplicate_username_counts(fake_db)
    assert counts["groups"] == 2            # "dupe" and "other"
    assert counts["extra_documents"] == 3   # 2 extra for dupe, 1 for other


async def test_duplicate_report_never_exposes_usernames(fake_db, caplog):
    """The diagnostic must be safe to paste into a log or an issue."""
    users = fake_db["users"]
    users.insert_raw({"username": "sensitive-person", "role": "client"})
    users.insert_raw({"username": "sensitive-person", "role": "client"})

    with caplog.at_level("DEBUG"):
        counts = await db_init.find_duplicate_username_counts(fake_db)
        created = await db_init.ensure_user_indexes(fake_db, strict=False)

    assert counts["groups"] == 1
    assert created is False
    assert "sensitive-person" not in caplog.text
    assert "sensitive-person" not in str(counts)


# ---------------------------------------------------------------------------
# index creation is safe and repeatable
# ---------------------------------------------------------------------------

async def test_unique_index_created_on_a_clean_collection(fake_db):
    await fake_db["users"].insert_one({"username": "solo", "role": "client"})

    assert await db_init.ensure_user_indexes(fake_db) is True
    assert ("username", True) in fake_db["users"].indexes


async def test_index_creation_is_idempotent(fake_db):
    await fake_db["users"].insert_one({"username": "solo", "role": "client"})

    assert await db_init.ensure_user_indexes(fake_db) is True
    assert await db_init.ensure_user_indexes(fake_db) is True
    # Declared once, not duplicated.
    assert fake_db["users"].indexes.count(("username", True)) == 1


async def test_index_creation_is_skipped_when_duplicates_exist(fake_db):
    users = fake_db["users"]
    users.insert_raw({"username": "dupe", "role": "client"})
    users.insert_raw({"username": "dupe", "role": "client"})

    assert await db_init.ensure_user_indexes(users and fake_db) is False
    assert ("username", True) not in users.indexes


async def test_strict_mode_raises_for_duplicates(fake_db):
    users = fake_db["users"]
    users.insert_raw({"username": "dupe", "role": "client"})
    users.insert_raw({"username": "dupe", "role": "client"})

    with pytest.raises(db_init.IndexCreationBlocked) as excinfo:
        await db_init.ensure_user_indexes(fake_db, strict=True)

    message = str(excinfo.value)
    assert "1 username(s)" in message
    assert "dupe" not in message, "the blocked-index error leaked a username"


async def test_no_account_is_modified_or_removed_by_a_blocked_migration(fake_db):
    users = fake_db["users"]
    users.insert_raw({"username": "dupe", "role": "client"})
    users.insert_raw({"username": "dupe", "role": "agent"})
    users.insert_raw({"username": "keeper", "role": "client"})
    before = [dict(d) for d in users.docs]

    await db_init.ensure_user_indexes(fake_db, strict=False)

    assert users.docs == before, "a blocked migration altered account data"


async def test_initialize_database_is_safe_with_duplicates(fake_db):
    """Startup must not crash, and must still set up what it can."""
    users = fake_db["users"]
    users.insert_raw({"username": "dupe", "role": "client"})
    users.insert_raw({"username": "dupe", "role": "client"})

    results = await db_init.initialize_database(strict=False)

    assert results["user_index"] is False
    assert results["video_indexes"] is True
    assert ("video_id", True) in fake_db["videos"].indexes


async def test_initialize_database_on_a_clean_database(fake_db):
    """Every initialization step reports success on a clean database.

    Asserted as an exact set, deliberately: a new step must be added here
    consciously, so an initialization step cannot be introduced without a test
    acknowledging it exists. Phase 8 added `remediation_indexes`; upgrade
    Phase 2 added sessions and projects.
    """
    results = await db_init.initialize_database(strict=False)
    assert results == {
        "video_indexes": True,
        "remediation_indexes": True,
        "session_indexes": True,
        "account_token_indexes": True,
        "project_indexes": True,
        "policy_indexes": True,
        "document_indexes": True,
        "agent_indexes": True,
        "report_indexes": True,
        "rate_limit_indexes": True,
        "user_index": True,
        "pipeline_indexes": True,
        "frame_indexes": True,
        "job_slot_indexes": True,
    }


# ---------------------------------------------------------------------------
# signup and the uniqueness race
# ---------------------------------------------------------------------------

SIGNUP = {"email": "taken@example.com", "password": GOOD_PASSWORD, "display_name": "T"}


def test_duplicate_signup_is_rejected_cleanly(client, fake_db):
    import anyio

    anyio.run(db_init.ensure_user_indexes, fake_db)
    assert client.post("/auth/signup", json=SIGNUP).status_code == 201
    second = TestClient(app_module.app, raise_server_exceptions=False).post(
        "/auth/signup", json=SIGNUP)
    assert second.status_code == 409
    assert "already exists" in second.json()["detail"].lower()


def test_signup_survives_a_duplicate_key_race(client, fake_db, monkeypatch):
    """The find_one check is not atomic; the unique email index is the real
    guarantee. The losing side of a race must be a clean 409, not a 500."""

    async def always_duplicate(_document):
        raise DuplicateKeyError("E11000 duplicate key error", details={"keyPattern": {"email": 1}})

    monkeypatch.setattr(fake_db["users"], "insert_one", always_duplicate)
    response = client.post("/auth/signup", json=SIGNUP)
    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"


def test_an_internal_id_collision_draws_a_new_id(client, fake_db, monkeypatch):
    """A generated id that hits an existing username is retried, not fatal."""
    real_insert = fake_db["users"].insert_one
    calls = []

    async def collide_once(document):
        calls.append(document["username"])
        if len(calls) == 1:
            raise DuplicateKeyError("E11000 duplicate key error", details={"keyPattern": {"username": 1}})
        return await real_insert(document)

    monkeypatch.setattr(fake_db["users"], "insert_one", collide_once)
    assert client.post("/auth/signup", json=SIGNUP).status_code == 201
    assert len(calls) == 2 and calls[0] != calls[1]


def test_duplicate_key_race_does_not_log_credentials(client, fake_db, monkeypatch, caplog):
    async def always_duplicate(_document):
        raise DuplicateKeyError("E11000 duplicate key error", details={"keyPattern": {"email": 1}})

    monkeypatch.setattr(fake_db["users"], "insert_one", always_duplicate)
    with caplog.at_level("DEBUG"):
        client.post("/auth/signup", json=SIGNUP)
    assert GOOD_PASSWORD not in caplog.text
    assert "$argon2" not in caplog.text


def test_existing_untrimmed_username_can_still_log_in(client, fake_db):
    """A stored " legacy" account must remain reachable.

    This is why usernames are not normalised on read: trimming would make this
    account impossible to authenticate. (New accounts no longer choose a
    username at all; they sign up with an email.)
    """
    fake_db["users"].insert_raw(
        {"username": " legacy", "password": auth.hash_password(GOOD_PASSWORD), "role": "client"}
    )
    response = client.post("/auth/login", json={"login": " legacy", "password": GOOD_PASSWORD})
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# video ownership integrity
# ---------------------------------------------------------------------------

@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    target = tmp_path / "uploads"
    target.mkdir()
    monkeypatch.setattr(app_module, "UPLOAD_DIR", target.resolve())
    return target.resolve()


def _project(owner: str) -> str:
    import anyio
    import project_repo

    return anyio.run(project_repo.create, owner, "Spring launch", "")["project_id"]


def _upload(client, headers, owner="alice"):
    """Start a direct upload (upgrade Phase 3): POST /projects/{id}/videos."""
    return client.post(
        f"/projects/{_project(owner)}/videos",
        json={"filename": "clip.mp4", "size_bytes": 16},
        headers=headers,
    )


def test_upload_persists_the_authenticated_owner(client, fake_db, upload_dir):
    import anyio

    response = _upload(client, _alice())
    assert response.status_code == 201
    vid = response.json()["video"]["video_id"]
    record = anyio.run(video_repo.get_video, vid)
    # The owner came from the session, so it cannot be influenced by the request.
    assert record["owner"] == "alice"


def test_an_owner_field_in_the_body_is_refused(client, fake_db, upload_dir):
    """A client cannot name an owner: the request schema forbids extra fields."""
    response = client.post(
        f"/projects/{_project('alice')}/videos",
        json={"filename": "clip.mp4", "size_bytes": 16, "owner": "mallory"},
        headers=_alice(),
    )
    assert response.status_code == 422


def test_ownership_cannot_be_claimed_by_supplying_an_id(client, fake_db, upload_dir):
    """Uploading always mints a fresh server-generated id; there is no route
    that writes an ownership record for an id the client chooses."""
    import anyio

    victim = _upload(client, _alice()).json()["video"]["video_id"]
    mallory = session_headers(None, "mallory", "client")
    attacker = _upload(client, mallory, owner="mallory").json()["video"]["video_id"]

    assert attacker != victim
    assert anyio.run(video_repo.get_video, victim)["owner"] == "alice"
    assert client.get(f"/videos/{victim}", headers=mallory).status_code == 404


def test_duplicate_video_id_cannot_create_a_second_owner(fake_db):
    """The unique index is the backstop against two owners for one id."""
    import anyio

    async def scenario():
        await video_repo.ensure_indexes()
        await video_repo.record_video(
            video_id="vid_abcd1234", owner="alice", stored_filename="vid_abcd1234.mp4",
            original_filename="a.mp4", extension="mp4", size_bytes=10,
        )
        with pytest.raises(DuplicateKeyError):
            await video_repo.record_video(
                video_id="vid_abcd1234", owner="mallory", stored_filename="vid_abcd1234.mp4",
                original_filename="b.mp4", extension="mp4", size_bytes=10,
            )
        return (await video_repo.get_video("vid_abcd1234"))["owner"]

    assert anyio.run(scenario) == "alice"


def test_a_failed_record_write_starts_no_upload(client, fake_db, upload_dir, monkeypatch, fake_s3):
    """If the record cannot be written no grant is issued, so nothing can be
    uploaded that no record would ever name."""

    async def boom(**_kwargs):
        from pymongo.errors import ServerSelectionTimeoutError

        raise ServerSelectionTimeoutError("mongo unavailable")

    monkeypatch.setattr(video_repo, "record_video", boom)
    response = _upload(client, _alice())
    assert response.status_code == 503
    assert not getattr(fake_s3, "presigned", [])
    assert "mongo" not in response.text


def test_missing_ownership_metadata_denies_access(client, fake_db, upload_dir):
    """A video with no record must be denied, not allowed."""
    (upload_dir / "vid_99999999.mp4").write_bytes(b"orphan")
    assert client.get("/videos/vid_99999999", headers=_alice()).status_code == 404
    assert client.post("/videos/vid_99999999/analysis", headers=_alice()).status_code == 404
    token = media_token_for("alice", "vid_99999999")
    assert client.get(f"/uploads/vid_99999999.mp4?access_token={token}").status_code == 404


def test_ownership_is_enforced_on_every_video_route(client, fake_db, upload_dir):
    from conftest import seed_finalized_video

    body = seed_finalized_video("alice")
    vid = body["video_id"]
    mallory = session_headers(None, "mallory", "client")
    for method, path in [
        ("get", f"/videos/{vid}"), ("get", f"/videos/{vid}/findings"),
        ("post", f"/videos/{vid}/analysis"), ("post", f"/videos/{vid}/analysis/retry"),
        ("post", f"/videos/{vid}/analysis/cancel"), ("delete", f"/videos/{vid}/upload"),
        ("post", f"/videos/{vid}/upload/complete"),
    ]:
        kwargs = {"json": {}} if path.endswith("complete") else {}
        response = getattr(client, method)(path, headers=mallory, **kwargs)
        assert response.status_code == 404, (method, path, response.status_code)

    mallory_media = media_token_for("mallory", vid)
    assert client.get(f"/uploads/{body['filename']}?access_token={mallory_media}").status_code == 404



def test_video_indexes_are_created_repeatably(fake_db):
    import anyio

    async def scenario():
        await video_repo.ensure_indexes()
        await video_repo.ensure_indexes()
        return fake_db["videos"].indexes

    indexes = anyio.run(scenario)
    assert indexes.count(("video_id", True)) == 1
    assert ("owner", False) in indexes



def test_an_unreachable_database_skips_initialization_quickly(fake_db):
    """Upgrade Phase 3 regression: with MongoDB down, startup paid the
    server-selection timeout once per index step (~40s with eight steps),
    outlasting readiness probes. One failed ping now skips them all."""
    import anyio

    import db_init

    fake_db.fail_command = RuntimeError("unreachable")
    created = []
    original = fake_db["videos"].create_index

    async def spy(*args, **kwargs):
        created.append(args)
        return await original(*args, **kwargs)

    fake_db["videos"].create_index = spy
    results = anyio.run(db_init.initialize_database)
    assert results and not any(results.values())
    assert created == [], "an index step ran against an unreachable database"
