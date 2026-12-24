"""Accounts, browser sessions, CSRF/Origin, password hashing and media tokens.

Phase 3 introduced Argon2id hashing and token validation; upgrade Phase 2
replaced bearer session tokens with server-side sessions in an HttpOnly cookie
(ADR 0007). The hashing tests are unchanged. The session tests run over HTTP
through the real middleware stack against the in-memory MongoDB; the races
that need a real database are in test_integration_mongodb.py.

All accounts here are synthetic. No real password, hash, or credential appears
in this file, and no test prints a stored hash.
"""

import base64
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import auth
import config

TEST_PASSWORD = "correct-horse-battery-staple"
WRONG_PASSWORD = "not-the-right-password"

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

def test_new_hashes_use_argon2id():
    stored = auth.hash_password(TEST_PASSWORD)
    assert stored.startswith("$argon2id$"), "passwords must use Argon2id"
    assert auth.is_argon2_hash(stored)


def test_hash_is_salted_so_identical_passwords_differ():
    """The old SHA-256 scheme produced identical hashes for identical inputs,
    which made precomputed-table attacks trivial."""
    first = auth.hash_password(TEST_PASSWORD)
    second = auth.hash_password(TEST_PASSWORD)
    assert first != second


def test_password_is_not_recoverable_from_the_hash():
    stored = auth.hash_password(TEST_PASSWORD)
    assert TEST_PASSWORD not in stored


def test_sha256_of_the_password_is_not_the_stored_value():
    """Guards against a regression back to the unsalted digest."""
    stored = auth.hash_password(TEST_PASSWORD)
    legacy = hashlib.sha256(TEST_PASSWORD.encode()).hexdigest()
    assert stored != legacy


def test_correct_password_verifies():
    stored = auth.hash_password(TEST_PASSWORD)
    result = auth.check_password(TEST_PASSWORD, stored)
    assert result.ok is True
    assert result.was_legacy is False
    assert result.needs_rehash is False


def test_wrong_password_is_rejected():
    stored = auth.hash_password(TEST_PASSWORD)
    assert auth.check_password(WRONG_PASSWORD, stored).ok is False


# ---------------------------------------------------------------------------
# Legacy hash recognition
# ---------------------------------------------------------------------------

def test_legacy_sha256_hash_is_recognised_and_verifies():
    legacy = hashlib.sha256(TEST_PASSWORD.encode()).hexdigest()
    assert auth.is_legacy_hash(legacy)

    result = auth.check_password(TEST_PASSWORD, legacy)
    assert result.ok is True
    assert result.was_legacy is True
    assert result.needs_rehash is True, "a verified legacy hash must be upgraded"


def test_legacy_hash_with_wrong_password_is_rejected():
    legacy = hashlib.sha256(TEST_PASSWORD.encode()).hexdigest()
    result = auth.check_password(WRONG_PASSWORD, legacy)
    assert result.ok is False
    assert result.needs_rehash is False


@pytest.mark.parametrize(
    "malformed",
    [
        None,
        "",
        "   ",
        "not-a-hash",
        "abc123",
        "A" * 64,  # uppercase hex: not the legacy format
        "0" * 63,  # too short
        "0" * 65,  # too long
        "$2b$12$abcdefghijklmnopqrstuv",  # a bcrypt hash, not ours
        12345,
        {"$ne": None},  # a NoSQL-injection shaped value
    ],
)
def test_malformed_stored_hashes_never_authenticate(malformed):
    """An unrecognised stored value must be refused, not guessed at.

    This is the control that stops an empty or attacker-influenced password
    field from being treated as a legacy record.
    """
    assert auth.is_legacy_hash(malformed) is False
    assert auth.check_password(TEST_PASSWORD, malformed).ok is False
    assert auth.check_password("", malformed).ok is False


# ---------------------------------------------------------------------------
# HTTP helpers. Every test below goes through the real middleware stack
# (Origin guard, rate limiter, CORS) with the in-memory MongoDB.
# ---------------------------------------------------------------------------

EMAIL = "Ada.Lovelace@Example.com"
PASSWORD = "a long and memorable passphrase"


@pytest.fixture
def client(fake_db):
    from conftest import _find_rate_limiter

    import app as app_module

    return TestClient(app_module.app, raise_server_exceptions=False)


def _cookie_name():
    return config.get_settings().session_cookie_name


def _signup(client, email=EMAIL, password=PASSWORD, name="Ada"):
    return client.post("/auth/signup", json={"email": email, "password": password,
                                             "display_name": name})


def _login(client, login=EMAIL, password=PASSWORD):
    return client.post("/auth/login", json={"login": login, "password": password})


def _csrf(response):
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def _fresh(client):
    """A second, independent browser for the same app."""
    import app as app_module

    return TestClient(app_module.app, raise_server_exceptions=False)


def _session_doc(fake_db):
    return fake_db["sessions"].docs[-1]


# ---------------------------------------------------------------------------
# Sessions: cookie, storage, restore
# ---------------------------------------------------------------------------

def test_signup_sets_a_hardened_session_cookie(client):
    response = _signup(client)
    assert response.status_code == 201
    header = response.headers["set-cookie"]
    name = _cookie_name()
    assert header.startswith(f"{name}=")
    lowered = header.lower()
    assert "httponly" in lowered
    assert "samesite=strict" in lowered
    assert "path=/" in lowered
    assert "domain=" not in lowered  # host-only
    assert "max-age=" in lowered
    # The credential never appears in the body: JavaScript cannot read it.
    token = header.split(";", 1)[0].split("=", 1)[1]
    assert token not in response.text


def test_production_cookie_uses_the_host_prefix():
    assert config.session_cookie_name(True) == "__Host-novaflow_session"
    assert config.session_cookie_name(False) == "novaflow_session"


def test_only_a_digest_of_the_session_is_stored(client, fake_db):
    response = _signup(client)
    token = response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    stored = _session_doc(fake_db)
    assert token not in repr(stored)
    assert stored["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    # No device, address or location data is collected.
    assert set(stored) == {"_id", "token_hash", "username", "auth_epoch", "csrf_token",
                           "created_at", "last_seen_at", "expires_at", "revoked_at"}


def test_session_restores_after_a_reload(client):
    created = _signup(client)
    restored = client.get("/auth/session")
    assert restored.status_code == 200
    body = restored.json()
    assert body["user"]["email"] == "ada.lovelace@example.com"
    assert body["user"]["display_name"] == "Ada"
    assert body["user"]["role"] == config.DEFAULT_SIGNUP_ROLE
    assert body["csrf_token"] == created.json()["csrf_token"]
    assert restored.headers["cache-control"] == "no-store"


def test_absolute_lifetime_is_seven_days_and_idle_is_one_day():
    settings = config.get_settings()
    assert settings.session_absolute_minutes == 7 * 24 * 60
    assert settings.session_idle_minutes == 24 * 60


def test_an_expired_session_is_rejected_even_before_ttl_cleanup(client, fake_db):
    _signup(client)
    _session_doc(fake_db)["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert client.get("/auth/session").status_code == 401


def test_an_idle_session_is_rejected(client, fake_db):
    _signup(client)
    _session_doc(fake_db)["last_seen_at"] = datetime.now(timezone.utc) - timedelta(hours=24, seconds=1)
    assert client.get("/auth/session").status_code == 401


def test_activity_never_extends_the_absolute_lifetime(client, fake_db):
    _signup(client)
    doc = _session_doc(fake_db)
    doc["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    doc["last_seen_at"] = datetime.now(timezone.utc)
    assert client.get("/auth/session").status_code == 401
    assert doc["expires_at"] < datetime.now(timezone.utc)


def test_activity_is_recorded_at_most_every_ten_minutes(client, fake_db):
    _signup(client)
    doc = _session_doc(fake_db)
    five_ago = datetime.now(timezone.utc) - timedelta(minutes=5)
    doc["last_seen_at"] = five_ago
    client.get("/auth/session")
    assert doc["last_seen_at"] == five_ago
    eleven_ago = datetime.now(timezone.utc) - timedelta(minutes=11)
    doc["last_seen_at"] = eleven_ago
    client.get("/auth/session")
    assert doc["last_seen_at"] > eleven_ago


@pytest.mark.parametrize("value", ["forged", "x" * 65, "%E2%98%83", ""])
def test_forged_or_malformed_cookies_are_rejected(client, value):
    response = client.get("/auth/session", headers={"Cookie": f"{_cookie_name()}={value}"})
    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_a_session_from_an_older_security_epoch_is_rejected(client, fake_db):
    """What makes a login that raced a password change useless."""
    _signup(client)
    fake_db["users"].docs[-1]["auth_epoch"] = 1
    assert client.get("/auth/session").status_code == 401


def test_a_deleted_account_has_no_session(client, fake_db):
    _signup(client)
    fake_db["users"].docs.clear()
    assert client.get("/auth/session").status_code == 401


def test_an_unrecognised_stored_role_ends_the_session(client, fake_db):
    _signup(client)
    fake_db["users"].docs[-1]["role"] = "superuser"
    assert client.get("/auth/session").status_code == 401


def test_database_outage_is_503_not_a_sign_out(client, fake_db, monkeypatch):
    from pymongo.errors import ServerSelectionTimeoutError

    import sessions

    _signup(client)

    async def down():
        raise ServerSelectionTimeoutError("no servers")

    monkeypatch.setattr(sessions, "get_database", down)
    response = client.get("/auth/session")
    assert response.status_code == 503
    assert response.json()["code"] == "auth_unavailable"
    # The cookie is left alone so the browser recovers when the store returns.
    assert "set-cookie" not in response.headers


def test_login_issues_a_new_session_and_ignores_a_planted_one(client, fake_db):
    _signup(client)
    planted = "attacker-chosen-session-value"
    browser = _fresh(client)
    browser.cookies.set(_cookie_name(), planted)
    response = _login(browser)
    issued = response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    assert issued != planted
    assert all(d["token_hash"] != hashlib.sha256(planted.encode()).hexdigest()
               for d in fake_db["sessions"].docs)


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

def test_logout_revokes_the_session_and_clears_the_cookie(client, fake_db):
    created = _signup(client)
    old_cookie = client.cookies.get(_cookie_name())
    response = client.post("/auth/logout", headers=_csrf(created))
    assert response.status_code == 204
    cleared = response.headers["set-cookie"].lower()
    assert "max-age=0" in cleared and "httponly" in cleared and "samesite=strict" in cleared
    assert _session_doc(fake_db)["revoked_at"] is not None
    # Replaying the old cookie value does not work.
    replay = _fresh(client).get("/auth/session",
                                headers={"Cookie": f"{_cookie_name()}={old_cookie}"})
    assert replay.status_code == 401


def test_repeated_logout_is_harmless(client):
    created = _signup(client)
    assert client.post("/auth/logout", headers=_csrf(created)).status_code == 204
    assert client.post("/auth/logout").status_code == 204


def test_logout_needs_the_csrf_token(client, fake_db):
    _signup(client)
    assert client.post("/auth/logout").status_code == 403
    assert _session_doc(fake_db)["revoked_at"] is None


# ---------------------------------------------------------------------------
# CSRF and Origin
# ---------------------------------------------------------------------------

def test_mutation_without_csrf_token_is_refused_and_changes_nothing(client, fake_db):
    _signup(client)
    response = client.patch("/auth/me", json={"display_name": "Mallory"})
    assert response.status_code == 403
    assert response.json()["code"] == "csrf_failed"
    assert fake_db["users"].docs[-1]["display_name"] == "Ada"


def test_mutation_with_another_sessions_csrf_token_is_refused(client):
    _signup(client)
    other = _fresh(client)
    theirs = _signup(other, email="b@example.com")
    response = client.patch("/auth/me", json={"display_name": "X"}, headers=_csrf(theirs))
    assert response.status_code == 403


def test_mutation_with_the_right_csrf_token_succeeds(client):
    created = _signup(client)
    response = client.patch("/auth/me", json={"display_name": "Countess"}, headers=_csrf(created))
    assert response.status_code == 200
    assert response.json()["display_name"] == "Countess"


@pytest.mark.parametrize("origin", [None, "null", "https://evil.example", "http://localhost:3001",
                                    "http://127.0.0.1:3000"])
def test_unsafe_requests_need_an_exact_trusted_origin(fake_db, origin):
    """Login CSRF included: /auth/login has no session to protect it."""
    import app as app_module

    browser = TestClient(app_module.app, raise_server_exceptions=False)
    if origin is None:
        del browser.headers["origin"]
    else:
        browser.headers["origin"] = origin
    response = _signup(browser)
    assert response.status_code == 403
    assert response.json()["code"] == "origin_rejected"
    assert fake_db["users"].docs == []


def test_cors_preflight_allows_only_the_trusted_origin(client):
    ok = client.options("/projects", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "content-type,x-csrf-token"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert ok.headers["access-control-allow-credentials"] == "true"
    assert "x-csrf-token" in ok.headers["access-control-allow-headers"].lower()
    bad = client.options("/projects", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "PATCH"})
    assert "access-control-allow-origin" not in bad.headers


def test_untrusted_origin_cannot_read_an_authenticated_response(client):
    _signup(client)
    response = client.get("/auth/session", headers={"Origin": "https://evil.example"})
    # The server answers (GET is safe) but without CORS headers the browser
    # withholds the body from the other site's script.
    assert "access-control-allow-origin" not in response.headers


def test_put_is_not_allowed_cross_origin(client):
    """PUT is used by no route. DELETE became allowed in upgrade Phase 3 for
    cancelling a pending upload; it is still refused without a trusted Origin
    and the session's CSRF token (test_video_uploads.py)."""
    response = client.options("/projects", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "PUT"})
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Sign-up
# ---------------------------------------------------------------------------

def test_signup_normalises_the_email_and_assigns_the_default_role(client, fake_db):
    body = _signup(client).json()
    assert body["user"]["email"] == "ada.lovelace@example.com"
    stored = fake_db["users"].docs[-1]
    assert stored["role"] == config.DEFAULT_SIGNUP_ROLE
    assert stored["password"].startswith("$argon2id$")
    assert stored["auth_epoch"] == 0
    assert re.fullmatch(r"usr_[0-9a-f]{32}", stored["username"])


@pytest.mark.parametrize("extra", [{"role": "agent"}, {"username": "admin"}, {"auth_epoch": 9},
                                   {"id": "usr_" + "0" * 32}])
def test_signup_refuses_server_controlled_fields(client, fake_db, extra):
    body = {"email": "x@example.com", "password": PASSWORD, "display_name": "X", **extra}
    assert client.post("/auth/signup", json=body).status_code == 422
    assert fake_db["users"].docs == []


@pytest.mark.parametrize("email", ["ADA.LOVELACE@example.com", " ada.lovelace@EXAMPLE.COM "])
def test_duplicate_email_in_any_case_is_refused(client, email):
    _signup(client)
    response = _signup(_fresh(client), email=email)
    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"


def test_email_equal_to_a_legacy_username_is_refused(client, fake_db):
    fake_db["users"].insert_raw({"username": "Ada.Lovelace@Example.com", "role": "client",
                                 "password": auth.hash_password("legacy password")})
    assert _signup(client).status_code == 409


@pytest.mark.parametrize("email", ["plainaddress", "a@b", "a@b.c", "a b@example.com",
                                   "a@exa mple.com", '"quoted"@example.com', "x" * 250 + "@ex.com"])
def test_invalid_emails_are_refused(client, email):
    assert _signup(client, email=email).status_code == 422


@pytest.mark.parametrize("password", ["short", "elevenchars", "x" * 257])
def test_password_length_policy(client, password):
    assert _signup(client, password=password).status_code == 422


def test_long_passphrases_are_accepted_and_never_truncated(client):
    long_password = "word " * 50  # 250 characters
    assert _signup(client, password=long_password).status_code == 201
    browser = _fresh(client)
    assert _login(browser, password=long_password).status_code == 200
    assert _login(_fresh(client), password=long_password[:-1]).status_code == 401


@pytest.mark.parametrize("name", ["", "   ", "x" * 81, "bad\x00name", "zero​width"])
def test_display_name_rules(client, name):
    assert _signup(client, name=name).status_code == 422


# ---------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------

def test_login_by_email_is_case_insensitive(client):
    _signup(client)
    assert _login(_fresh(client), login="ADA.lovelace@example.COM").status_code == 200


def test_wrong_password_and_unknown_account_look_identical(client):
    _signup(client)
    wrong = _login(_fresh(client), password="not the right passphrase")
    unknown = _login(_fresh(client), login="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_generated_internal_id_is_not_a_credential(client, fake_db):
    _signup(client)
    internal = fake_db["users"].docs[-1]["username"]
    assert _login(_fresh(client), login=internal).status_code == 401


def test_legacy_username_login_is_exact(client, fake_db):
    fake_db["users"].insert_raw({"username": "Alice", "role": "client",
                                 "password": auth.hash_password("legacy password")})
    assert _login(client, login="Alice", password="legacy password").status_code == 200
    assert _login(_fresh(client), login="alice", password="legacy password").status_code == 401
    assert _login(_fresh(client), login=" Alice", password="legacy password").status_code == 401


def test_legacy_username_that_looks_like_an_email_still_signs_in(client, fake_db):
    fake_db["users"].insert_raw({"username": "old@example.com", "role": "client",
                                 "password": auth.hash_password("legacy password")})
    assert _login(client, login="old@example.com", password="legacy password").status_code == 200


def test_email_login_never_reaches_a_legacy_account_with_the_same_text(client, fake_db):
    """An email account and a legacy username can never share a sign-in
    string: sign-up refuses it, and lookup prefers the email account."""
    _signup(client)
    fake_db["users"].insert_raw({"username": "ada.lovelace@example.com", "role": "client",
                                 "password": auth.hash_password("legacy password")})
    # The legacy password does not open the email account.
    assert _login(_fresh(client), login="ada.lovelace@example.com",
                  password="legacy password").status_code == 401


def test_legacy_short_password_can_still_sign_in(client, fake_db):
    fake_db["users"].insert_raw({"username": "shorty", "role": "client",
                                 "password": auth.hash_password("short1")})
    assert _login(client, login="shorty", password="short1").status_code == 200


def test_legacy_sha256_record_is_upgraded_on_sign_in(client, fake_db):
    legacy = hashlib.sha256(TEST_PASSWORD.encode()).hexdigest()
    fake_db["users"].insert_raw({"username": "legacy1", "password": legacy, "role": "client"})
    assert _login(client, login="legacy1", password=TEST_PASSWORD).status_code == 200
    assert fake_db["users"].docs[-1]["password"].startswith("$argon2id$")


def test_failed_sign_in_leaves_a_legacy_record_untouched(client, fake_db):
    legacy = hashlib.sha256(TEST_PASSWORD.encode()).hexdigest()
    fake_db["users"].insert_raw({"username": "legacy2", "password": legacy, "role": "client"})
    assert _login(client, login="legacy2", password=WRONG_PASSWORD).status_code == 401
    assert fake_db["users"].docs[-1]["password"] == legacy


@pytest.mark.parametrize("stored", [{"role": "superuser"}, {"password": "not-a-hash"}])
def test_corrupt_accounts_cannot_sign_in(client, fake_db, stored):
    record = {"username": "corrupt", "role": "client",
              "password": auth.hash_password(TEST_PASSWORD), **stored}
    fake_db["users"].insert_raw(record)
    assert _login(client, login="corrupt", password=TEST_PASSWORD).status_code == 401


def test_sign_in_is_throttled_per_account_from_any_address(client, monkeypatch):
    """Ten failures for one identifier, whatever the source address, stop
    further attempts on it for the window; other accounts are unaffected."""
    from conftest import _find_rate_limiter

    import app as app_module

    monkeypatch.setattr(_find_rate_limiter(app_module.app), "enabled", False)
    _signup(client)
    for _ in range(10):
        assert _login(_fresh(client), password=WRONG_PASSWORD + "!!").status_code == 401
    blocked = _login(_fresh(client))  # even the right password waits
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "too_many_attempts"
    assert _login(_fresh(client), login="someone@example.com").status_code == 401


def test_sign_in_does_not_log_secrets(client, fake_db, caplog):
    with caplog.at_level("DEBUG"):
        _signup(client)
        response = _login(_fresh(client))
    token = response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    text = caplog.text
    for secret in (PASSWORD, token, "$argon2id$", response.json()["csrf_token"]):
        assert secret not in text


# ---------------------------------------------------------------------------
# Account: profile, password, other sessions
# ---------------------------------------------------------------------------

def test_me_reads_the_stored_account(client, fake_db):
    created = _signup(client)
    fake_db["users"].docs[-1]["role"] = "agent"  # operator change
    body = client.get("/auth/me").json()
    assert body["role"] == "agent"
    assert body["active_sessions"] == 1
    assert "password" not in body and "auth_epoch" not in body
    assert created.json()["user"]["id"] == body["id"]


@pytest.mark.parametrize("field", [{"role": "agent"}, {"email": "new@example.com"},
                                   {"id": "usr_x"}, {"username": "x"}])
def test_profile_update_refuses_protected_fields(client, fake_db, field):
    created = _signup(client)
    response = client.patch("/auth/me", json={"display_name": "Ada", **field},
                            headers=_csrf(created))
    assert response.status_code == 422
    stored = fake_db["users"].docs[-1]
    assert stored["role"] == "client" and stored["email"] == "ada.lovelace@example.com"


def test_password_change_requires_the_current_password(client, fake_db):
    created = _signup(client)
    before = fake_db["users"].docs[-1]["password"]
    response = client.post("/auth/password", headers=_csrf(created),
                           json={"current_password": WRONG_PASSWORD + "xx",
                                 "new_password": "another long passphrase"})
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_current_password"
    assert fake_db["users"].docs[-1]["password"] == before


def test_password_change_signs_out_every_other_session(client, fake_db):
    created = _signup(client)
    other = _fresh(client)
    assert _login(other).status_code == 200
    response = client.post("/auth/password", headers=_csrf(created),
                           json={"current_password": PASSWORD,
                                 "new_password": "another long passphrase"})
    assert response.status_code == 200
    assert fake_db["users"].docs[-1]["auth_epoch"] == 1
    # This browser carries on with its fresh session; the other one is out.
    assert client.get("/auth/session").status_code == 200
    assert other.get("/auth/session").status_code == 401
    assert _login(_fresh(client)).status_code == 401
    assert _login(_fresh(client), password="another long passphrase").status_code == 200


def test_password_change_refuses_the_same_password(client):
    created = _signup(client)
    response = client.post("/auth/password", headers=_csrf(created),
                           json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert response.status_code == 400


def test_password_change_loses_cleanly_to_a_concurrent_change(client, fake_db):
    """The write is conditional on the verified hash: if it changed in between,
    this request reports a conflict instead of overwriting."""
    created = _signup(client)
    original = auth.check_password

    def race(password, stored):
        result = original(password, stored)
        fake_db["users"].docs[-1]["password"] = auth.hash_password("changed elsewhere!!")
        return result

    import auth as auth_module

    auth_module.check_password = race
    try:
        response = client.post("/auth/password", headers=_csrf(created),
                               json={"current_password": PASSWORD,
                                     "new_password": "another long passphrase"})
    finally:
        auth_module.check_password = original
    assert response.status_code == 409
    assert response.json()["code"] == "account_changed"


def test_sign_out_other_sessions(client, fake_db):
    created = _signup(client)
    other = _fresh(client)
    _login(other)
    assert client.get("/auth/me").json()["active_sessions"] == 2
    response = client.post("/auth/sessions/revoke-others", headers=_csrf(created))
    assert response.status_code == 200
    assert other.get("/auth/session").status_code == 401
    assert client.get("/auth/session").status_code == 200
    assert client.get("/auth/me").json()["active_sessions"] == 1


# ---------------------------------------------------------------------------
# Media tokens (PyJWT)
# ---------------------------------------------------------------------------

def _claims(**overrides):
    now = datetime.now(timezone.utc)
    claims = {"iss": "novaflow", "aud": "novaflow-playback", "sub": "alice", "scope": "media",
              "vid": "vid_abcd1234", "sid": "0" * 24, "iat": now, "exp": now + timedelta(minutes=5)}
    claims.update(overrides)
    return {k: v for k, v in claims.items() if v is not None}


def _sign(claims, key=None, algorithm="HS256"):
    return jwt.encode(claims, key or config.get_settings().jwt_secret, algorithm=algorithm)


def _rejected(token):
    with pytest.raises(HTTPException) as excinfo:
        auth.decode_media_token(token)
    assert excinfo.value.status_code == 401
    return excinfo.value


def test_media_token_round_trip():
    token = auth.create_media_token("alice", "vid_abcd1234", "0" * 24)
    claims = auth.decode_media_token(token)
    assert claims["vid"] == "vid_abcd1234" and claims["sid"] == "0" * 24
    assert claims["aud"] == "novaflow-playback" and claims["iss"] == "novaflow"


def test_unsigned_none_algorithm_media_token_is_rejected():
    header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=")
    body = base64.urlsafe_b64encode(
        json.dumps({**_claims(), "iat": 0, "exp": 9999999999}).encode()).rstrip(b"=")
    _rejected(f"{header.decode()}.{body.decode()}.")


def test_a_different_algorithm_is_rejected():
    # A 64-byte key, so the only thing wrong is the algorithm.
    _rejected(_sign(_claims(), key="k" * 64, algorithm="HS512"))


def test_hmac_key_must_match_the_algorithm_strength(monkeypatch):
    monkeypatch.setenv("JWT_ALGORITHM", "HS512")
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 50)
    with pytest.raises(config.ConfigurationError):
        config.Settings()
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 64)
    assert config.Settings().jwt_algorithm == "HS512"


def test_a_different_key_is_rejected():
    _rejected(_sign(_claims(), key="another-key-that-is-long-enough-0123456789"))


def test_an_expired_media_token_is_rejected():
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    _rejected(_sign(_claims(exp=past, iat=past - timedelta(minutes=5))))


@pytest.mark.parametrize("claim", ["exp", "iat", "iss", "aud", "sub", "scope", "vid", "sid"])
def test_every_required_claim_is_enforced(claim):
    _rejected(_sign(_claims(**{claim: None})))


@pytest.mark.parametrize("override", [{"aud": "someone-else"}, {"iss": "evil"},
                                      {"scope": "access"}, {"vid": ""}, {"sid": " "}])
def test_wrong_audience_issuer_or_scope_is_rejected(override):
    _rejected(_sign(_claims(**override)))


@pytest.mark.parametrize("token", ["", "not.a.jwt", "a.b", "x" * 4000])
def test_malformed_media_tokens_are_rejected(token):
    _rejected(token)


def test_media_token_is_not_a_session(client):
    token = auth.create_media_token("alice", "vid_abcd1234", "0" * 24)
    response = client.get("/auth/session", headers={"Cookie": f"{_cookie_name()}={token}"})
    assert response.status_code == 401


def test_collision_check_treats_the_email_literally(client, fake_db):
    """`+` and `.` in an address are literal: a legacy username that only
    matches when they are read as regex syntax must not block sign-up."""
    fake_db["users"].insert_raw({"username": "aab@example.com", "role": "client",
                                 "password": auth.hash_password("legacy password")})
    fake_db["users"].insert_raw({"username": "xyexampleycom@exampleXcom", "role": "client",
                                 "password": auth.hash_password("legacy password")})
    assert _signup(client, email="a+b@example.com").status_code == 201


async def test_password_hashing_never_blocks_other_requests(fake_db, monkeypatch):
    """Argon2 is slow by design; it must run off the event loop. With a 0.6 s
    hash, a liveness probe sent at the same time must still answer at once."""
    import asyncio
    import time

    import httpx

    import app as app_module

    real_hash = auth.hash_password

    def slow_hash(password):
        time.sleep(0.6)  # blocking, like real Argon2 work
        return real_hash(password)

    monkeypatch.setattr(auth, "hash_password", slow_hash)
    transport = httpx.ASGITransport(app=app_module.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t",
                                 headers={"Origin": "http://localhost:3000"}) as browser:
        started = time.perf_counter()

        async def probe():
            # Sent while the hash is running; measured from the moment it was
            # due, so time spent behind a blocked event loop counts.
            await asyncio.sleep(0.1)
            response = await browser.get("/health/live")
            return response.status_code, time.perf_counter() - started - 0.1

        signup, (status, elapsed) = await asyncio.gather(
            browser.post("/auth/signup", json={"email": "slow@example.com",
                                               "password": PASSWORD, "display_name": "S"}),
            probe(),
        )
    assert signup.status_code == 201
    assert status == 200 and elapsed < 0.3, f"liveness waited {elapsed:.2f}s behind hashing"


# ---------------------------------------------------------------------------
# Invitations and operator-issued recovery links (ADR 0033)
# ---------------------------------------------------------------------------

def _issue(purpose, subject, minutes=30):
    import asyncio

    import account_tokens

    return asyncio.run(account_tokens.issue(purpose, subject, timedelta(minutes=minutes)))


def _invited(client, token, email=EMAIL):
    return client.post("/auth/signup", json={"email": email, "password": PASSWORD,
                                             "display_name": "Ada", "invite": token})


@pytest.fixture
def invite_only(monkeypatch, client):
    monkeypatch.setattr(config.get_settings(), "signup_mode", "invite")
    return client


def test_production_is_invite_only_unless_an_operator_says_otherwise(monkeypatch):
    monkeypatch.delenv("SIGNUP_MODE", raising=False)
    monkeypatch.setenv("NOVAFLOW_ENV", "production")
    assert config.load_signup_mode() == "invite"
    monkeypatch.setenv("SIGNUP_MODE", "open")
    assert config.load_signup_mode() == "open"
    monkeypatch.setenv("SIGNUP_MODE", "anyone")
    with pytest.raises(config.ConfigurationError):
        config.load_signup_mode()


def test_an_invitation_opens_one_account_for_one_address(invite_only, fake_db):
    token = _issue("invite", EMAIL.lower())
    assert _invited(invite_only, "x" * 43).status_code == 403                    # guessed
    assert _invited(invite_only, token, "eve@example.com").status_code == 403    # not theirs
    assert _invited(invite_only, token).status_code == 201
    assert _invited(invite_only, token).status_code in (403, 429)                # spent
    assert len(fake_db["users"].docs) == 1


def test_an_uninvited_visitor_cannot_tell_which_addresses_have_accounts(invite_only):
    assert _invited(invite_only, _issue("invite", EMAIL.lower())).status_code == 201
    known, unknown = _signup(_fresh(invite_only)), _signup(_fresh(invite_only), "nobody@example.com")
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())


def test_tokens_are_stored_only_as_digests(client, fake_db):
    token = _issue("recovery", "usr_x")
    assert token not in repr(fake_db["account_tokens"].docs)


def test_recovery_sets_the_password_and_signs_out_everywhere(client, fake_db):
    _signup(client)
    user = fake_db["users"].docs[0]
    token = _issue("recovery", user["username"])
    other = _fresh(client)
    new = "an entirely new passphrase"
    done = other.post("/auth/recover", json={"token": token, "new_password": new})
    assert done.status_code == 200 and done.json()["user"]["id"] == user["username"]
    assert client.get("/auth/session").status_code == 401            # the old session
    assert other.get("/auth/session").status_code == 200             # the new one
    assert _login(_fresh(client)).status_code == 401                 # the old password
    assert _login(_fresh(client), password=new).status_code == 200


def test_every_invalid_recovery_link_gets_the_same_answer(client, fake_db):
    _signup(client)
    name = fake_db["users"].docs[0]["username"]
    expired, replaced = _issue("recovery", name, minutes=-1), _issue("recovery", name)
    current, invite = _issue("recovery", name), _issue("invite", EMAIL.lower())
    answers = [client.post("/auth/recover", json={"token": t, "new_password": PASSWORD})
               for t in (expired, replaced, invite, "never-issued")]
    assert {a.status_code for a in answers} == {400}
    assert len({a.text for a in answers}) == 1
    # Still the only valid one: nothing above consumed or weakened it.
    assert client.post("/auth/recover",
                       json={"token": current, "new_password": PASSWORD}).status_code == 200


def test_recovery_attempts_are_rate_limited():
    import rate_limit

    rules = rate_limit.build_credential_rules(config.get_settings())
    assert rules[("POST", "/auth/recover")] == config.get_settings().rate_limit_password


def test_the_api_has_no_way_to_ask_for_a_link():
    """Issuing is an operator command: no route may create or list tokens."""
    import app as app_module

    paths = app_module.app.openapi()["paths"]
    assert [p for p in paths if "invite" in p or "recover" in p] == ["/auth/recover"]
