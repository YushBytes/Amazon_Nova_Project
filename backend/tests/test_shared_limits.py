"""Rate limits shared across API processes (upgrade Phase 11)."""

from __future__ import annotations

import anyio
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from limits import parse

import config
import shared_limits
from rate_limit import RateLimitMiddleware


def _app():
    inner = FastAPI()

    @inner.post("/auth/login")
    async def login():
        return {"ok": True}

    return RateLimitMiddleware(inner, rules={("POST", "/auth/login"): "3/minute"})


@pytest.fixture
def shared(monkeypatch, fake_db):
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "mongodb")
    config.reset_settings_cache()
    yield fake_db
    config.reset_settings_cache()


def test_two_processes_share_one_budget(shared):
    a, b = TestClient(_app()), TestClient(_app())        # separate in-memory limiters
    codes = [c.post("/auth/login").status_code for c in (a, b, a, b, a)]
    assert codes == [200, 200, 200, 429, 429]
    refused = b.post("/auth/login")
    assert refused.status_code == 429 and int(refused.headers["Retry-After"]) >= 1
    # Nothing identifying is stored: keys are hashes.
    stored = shared["rate_limits"].docs
    assert stored and all(len(d["_id"]) == 64 for d in stored)
    assert all("127.0.0.1" not in str(d) and "testclient" not in str(d) for d in stored)


def test_memory_backend_is_per_process(monkeypatch, fake_db):
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")
    config.reset_settings_cache()
    a, b = TestClient(_app()), TestClient(_app())
    assert [a.post("/auth/login").status_code for _ in range(4)][-1] == 429
    assert b.post("/auth/login").status_code == 200        # the multiplication the doc warns of


def test_a_store_outage_degrades_to_the_process_limit_never_to_none(shared, monkeypatch):
    async def down(*_a, **_k):
        raise RuntimeError("mongodb unreachable")

    monkeypatch.setattr(shared_limits, "hit", down)
    client = TestClient(_app())
    assert [client.post("/auth/login").status_code for _ in range(4)] == [200, 200, 200, 429]


def test_production_refuses_per_process_limits_unless_accepted(monkeypatch):
    monkeypatch.setenv("NOVAFLOW_ENV", "production")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")
    with pytest.raises(config.ConfigurationError):
        config.load_rate_limit_backend()
    monkeypatch.setenv("RATE_LIMIT_ALLOW_MEMORY_IN_PRODUCTION", "true")
    assert config.load_rate_limit_backend() == "memory"
    monkeypatch.delenv("RATE_LIMIT_BACKEND")
    assert config.load_rate_limit_backend() == "mongodb"


def test_the_account_failure_budget_is_shared(shared):
    import auth

    limit = parse("2/minute")

    async def scenario():
        for _ in range(2):
            await auth._account_failure(limit, "k")
        return await auth._account_allowed(limit, "k")

    assert anyio.run(scenario) is False
