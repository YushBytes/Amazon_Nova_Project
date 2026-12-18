"""Phase 3: route authentication, role enforcement, and cross-user access.

Audit references: docs/SECURITY_AUDIT.md findings S4 (unauthenticated routes)
and S5 (insecure direct object references).

Before this phase, 6 of the 16 registered routes required no authentication at
all, and no route verified that a per-video or per-project resource belonged to
the caller. A user who knew or guessed another user's `video_id` could read
their violations, start billable analysis on their footage, and download the
file; any authenticated user could read any project's brief.

Callers hold real server-side sessions (conftest.session_headers), so no test can
pass by bypassing authentication. MongoDB is the in-memory fake; DynamoDB and
S3 are mocked. Nothing contacts AWS.
"""

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

import app as app_module
import auth
import video_repo
from conftest import session_headers

PROJECT_ID = "11111111-2222-3333-4444-555555555555"

# Every route that must reject an anonymous caller, with a request body where
# one is required. /status, /auth/login and /auth/signup are deliberately
# public and are asserted separately.
PROTECTED_ROUTES = [
    ("post", "/execute", {"goal": "do a thing"}),
    # Upgrade Phase 3 video routes.
    ("get", f"/projects/{PROJECT_ID}/videos", None),
    ("post", f"/projects/{PROJECT_ID}/videos", {"filename": "a.mp4", "size_bytes": 10}),
    ("get", "/videos/unassigned", None),
    ("get", "/videos/vid_abcd1234", None),
    ("post", "/videos/vid_abcd1234/upload/complete", {}),
    ("delete", "/videos/vid_abcd1234/upload", None),
    ("post", "/videos/vid_abcd1234/project", {"project_id": PROJECT_ID}),
    ("post", "/videos/vid_abcd1234/analysis", None),
    ("post", "/videos/vid_abcd1234/analysis/retry", None),
    ("post", "/videos/vid_abcd1234/analysis/cancel", None),
    ("get", "/videos/vid_abcd1234/findings", None),
    ("get", "/auth/me", None),
    ("patch", "/auth/me", {"display_name": "x"}),
    ("get", "/auth/session", None),
    ("post", "/auth/password", {"current_password": "x", "new_password": "y" * 12}),
    ("post", "/auth/sessions/revoke-others", None),
    ("post", "/projects", {"name": "t"}),
    ("get", "/projects", None),
    ("get", "/projects/summary", None),
    ("get", f"/projects/{PROJECT_ID}", None),
    ("patch", f"/projects/{PROJECT_ID}", {"revision": 1, "name": "t"}),
    ("post", f"/projects/{PROJECT_ID}/archive", {"revision": 1}),
    ("post", f"/projects/{PROJECT_ID}/restore", {"revision": 1}),
]


@pytest.fixture
def client():
    return TestClient(app_module.app, raise_server_exceptions=False)


def _bearer(username: str, role: str) -> dict:
    return session_headers(None, username, role)


@pytest.fixture
def alice_client(fake_db):
    return _bearer("alice", "client")


@pytest.fixture
def bob_client(fake_db):
    return _bearer("bob", "client")


def _call(client, method, path, body=None, headers=None):
    kwargs = {"headers": headers} if headers else {}
    if body is not None:
        kwargs["json"] = body
    return getattr(client, method)(path, **kwargs)


# ---------------------------------------------------------------------------
# 1. Authentication is required
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("method,path,body", PROTECTED_ROUTES)
def test_protected_route_rejects_anonymous_caller(client, method, path, body):
    response = _call(client, method, path, body)
    assert response.status_code == 401, (
        f"{method.upper()} {path} answered {response.status_code} without a token"
    )


@pytest.mark.parametrize("method,path,body", PROTECTED_ROUTES)
def test_protected_route_rejects_a_forged_session(client, fake_db, method, path, body):
    from config import get_settings

    headers = {"Cookie": f"{get_settings().session_cookie_name}=not-a-real-session"}
    response = _call(client, method, path, body, headers)
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# 2. Public routes stay public
# ---------------------------------------------------------------------------

def test_status_is_public(client):
    response = client.get("/status")
    assert response.status_code == 200
    assert response.json()["status"] == "online"


def test_status_does_not_leak_configuration(client):
    """The health probe must not become a configuration oracle.

    The static version string contains "aws", which is a product label rather
    than configuration; the check targets actual secrets and connection
    details.
    """
    import config

    body = client.get("/status").text
    lowered = body.lower()
    for leak in ("secret", "mongodb://", "jwt", "bucket", "password", "arn:"):
        assert leak not in lowered, f"/status leaked {leak!r}"
    assert config.get_settings().jwt_secret not in body


def test_signup_and_login_are_public(client, fake_db):
    created = client.post("/auth/signup", json={
        "email": "public@example.com", "password": "a-good-long-password",
        "display_name": "Public"})
    assert created.status_code == 201

    logged_in = client.post(
        "/auth/login", json={"login": "public@example.com", "password": "a-good-long-password"}
    )
    assert logged_in.status_code == 200
    assert logged_in.json()["csrf_token"]


# ---------------------------------------------------------------------------
# 4. Cross-user video access (IDOR)
# ---------------------------------------------------------------------------

async def _own_video(fake_db, owner: str, video_id: str = "vid_abcd1234") -> str:
    await video_repo.record_video(
        video_id=video_id,
        owner=owner,
        stored_filename=f"{video_id}.mp4",
        original_filename="clip.mp4",
        extension="mp4",
        size_bytes=1024,
    )
    return video_id


def test_owner_can_read_their_own_findings(client, fake_db, alice_client):
    import anyio

    from conftest import seed_published_frame

    anyio.run(_own_video, fake_db, "alice")
    seed_published_frame("vid_abcd1234", "alice", detections=[{"category": "logo"}])
    response = client.get("/videos/vid_abcd1234/findings", headers=alice_client)
    assert response.status_code == 200
    assert response.json()["video_id"] == "vid_abcd1234"
    assert [f["category"] for f in response.json()["items"]] == ["logo"]


def test_another_user_cannot_read_findings(client, fake_db, bob_client):
    """Bob must not read Alice's audit results by supplying her video id."""
    import anyio

    from conftest import seed_published_frame

    anyio.run(_own_video, fake_db, "alice")
    seed_published_frame("vid_abcd1234", "alice", detections=[{"category": "logo"}])
    for path in ("/videos/vid_abcd1234/findings", "/videos/vid_abcd1234"):
        response = client.get(path, headers=bob_client)
        assert response.status_code == 404
        assert "logo" not in response.text


def test_another_user_cannot_start_retry_or_cancel_analysis(client, fake_db, bob_client):
    """Analysis spends model budget; every action on it is owner-only."""
    import anyio

    anyio.run(_own_video, fake_db, "alice")
    for action in ("analysis", "analysis/retry", "analysis/cancel"):
        response = client.post(f"/videos/vid_abcd1234/{action}", headers=bob_client)
        assert response.status_code == 404, action


def test_video_with_no_ownership_record_is_denied(client, fake_db, alice_client):
    """A pre-existing upload with no owner record must not be accessible."""
    assert client.get("/videos/vid_99999999", headers=alice_client).status_code == 404


def test_malformed_video_id_is_rejected(client, fake_db, alice_client):
    for bad in ["vid_XXXX", "vid_1", "' OR 1=1", "vid_abcd1234x"]:
        response = client.get(f"/videos/{bad}", headers=alice_client)
        assert response.status_code in (400, 404), f"{bad} -> {response.status_code}"


@pytest.mark.parametrize("method,path", [
    ("post", "/upload-reel"), ("get", "/submissions"),
    ("post", "/analyze/vid_abcd1234"), ("post", "/analyze/vid_abcd1234/retry"),
    ("get", "/jobs/vid_abcd1234"), ("get", "/violations/vid_abcd1234"),
])
def test_retired_video_routes_answer_410(client, method, path):
    """Upgrade Phase 3: the old one-request upload and id-only routes are
    gone; they fail loudly with a stable code instead of 404 or a redirect."""
    response = getattr(client, method)(path)
    assert response.status_code == 410
    assert response.json()["code"] == "endpoint_retired"


# ---------------------------------------------------------------------------
# 5. Not-implemented routes stay honest. Project access control moved to
#    test_projects_routes.py with the MongoDB rebuild (ADR 0008).
# ---------------------------------------------------------------------------

def test_execute_is_not_implemented_for_an_authenticated_caller(client, alice_client):
    """Upgrade Phase 1: /execute called a Strands method that does not exist
    and returned a 500 on every request. Until Phase 6 builds a real agent it
    says so plainly - and never reaches a model."""
    response = client.post("/execute", json={"goal": "do a thing"}, headers=alice_client)
    assert response.status_code == 501
    assert response.json() == {"detail": "Agent execution is not implemented"}
    assert "steps" not in response.json()


def test_execute_still_requires_authentication(client):
    assert client.post("/execute", json={"goal": "x"}).status_code == 401
