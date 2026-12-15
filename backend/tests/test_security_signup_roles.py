"""Public registration must not grant privileged roles.

Audit reference: docs/SECURITY_AUDIT.md finding S3. Phase 3 made the server
ignore a client-supplied role; upgrade Phase 2 goes further and REFUSES any
field outside the sign-up schema (422), so a role cannot even be submitted.
Roles come only from stored account data: operators grant `agent` by updating
MongoDB directly, and that grant survives sign-in untouched.

Since upgrade Phase 2 the `agent` role grants nothing beyond `client` on new
data: its only privileged routes (the project marketplace) were retired
(ADR 0008). The role is kept for compatibility and for read-only access to
migrated projects it was assigned to (test_projects_routes.py).
"""

import pytest
from fastapi.testclient import TestClient

import app as app_module
import auth
import config

GOOD_PASSWORD = "a-sufficiently-long-password"


@pytest.fixture
def client(fake_db):
    return TestClient(app_module.app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    "requested_role",
    ["agent", "admin", "superuser", "root", "moderator", "AGENT", "Agent", "client"],
)
def test_signup_refuses_any_role_field(client, fake_db, requested_role):
    response = client.post("/auth/signup", json={
        "email": "new@example.com", "password": GOOD_PASSWORD, "display_name": "New",
        "role": requested_role})
    assert response.status_code == 422
    assert fake_db["users"].docs == []


def test_signup_assigns_the_least_privileged_role(client, fake_db):
    response = client.post("/auth/signup", json={
        "email": "new@example.com", "password": GOOD_PASSWORD, "display_name": "New"})
    assert response.status_code == 201
    assert response.json()["user"]["role"] == config.DEFAULT_SIGNUP_ROLE == "client"
    assert fake_db["users"].docs[-1]["role"] == "client"


def _seed(fake_db, username, role):
    fake_db["users"].insert_raw({"username": username, "role": role,
                                 "password": auth.hash_password(GOOD_PASSWORD)})


def test_operator_granted_agent_keeps_the_role_through_sign_in(client, fake_db):
    _seed(fake_db, "realagent", "agent")
    response = client.post("/auth/login", json={"login": "realagent", "password": GOOD_PASSWORD})
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "agent"
    assert fake_db["users"].docs[-1]["role"] == "agent"


def test_login_refuses_a_role_field(client, fake_db):
    _seed(fake_db, "roleliar", "client")
    response = client.post("/auth/login", json={"login": "roleliar", "password": GOOD_PASSWORD,
                                                "role": "agent"})
    assert response.status_code == 422


def test_session_role_follows_storage_on_every_request(client, fake_db):
    """A role change by an operator applies to the next request, not the next
    sign-in: the role is read from the account, never from the session."""
    _seed(fake_db, "promoted", "client")
    client.post("/auth/login", json={"login": "promoted", "password": GOOD_PASSWORD})
    assert client.get("/auth/session").json()["user"]["role"] == "client"
    fake_db["users"].docs[-1]["role"] = "agent"
    assert client.get("/auth/session").json()["user"]["role"] == "agent"
