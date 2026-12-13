"""The MongoDB client must never outlive the event loop it was bound to.

Regression for the defect found in upgrade Phase 0 (2026-12-13).

`AsyncIOMotorClient` binds itself to the event loop that is running when it
first does I/O. `db.get_database()` cached ONE client in a module global for
the life of the process. That is fine for the API - uvicorn runs a single loop
forever - but the worker calls `anyio.run(...)` once per operation, and every
`anyio.run` creates a fresh loop and closes it on return. The cached client was
therefore bound to the first, already-closed loop, and every later operation
raised `RuntimeError: Event loop is closed`.

Observed against a real MongoDB before the fix:
  * `worker.py --status` crashed on its second query (exit 1);
  * `worker.py --once` failed the queue read and every recovery sweep, yet
    exited 0 because each sweep logs and continues - so a deployed worker
    would never have claimed a job.

No existing test caught it because every test replaces `get_database` with a
fake (`conftest.fake_db`, `test_integration_mongodb.patched_db`), so the real
function had never been executed under test. These tests exercise the real
function with a stand-in client class: no database is needed.
"""

import anyio
import pytest

import db as db_module


class _FakeMotorClient:
    """Records construction and close; indexing returns a sentinel database."""

    instances: list["_FakeMotorClient"] = []

    def __init__(self, url, **kwargs):
        self.url = url
        self.kwargs = kwargs
        self.closed = False
        _FakeMotorClient.instances.append(self)

    def __getitem__(self, name):
        return ("database", name, id(self))

    def close(self):
        self.closed = True


@pytest.fixture
def fake_client(monkeypatch):
    """Use the fake client class, and leave the module's cache as found."""
    _FakeMotorClient.instances = []
    monkeypatch.setattr(db_module, "AsyncIOMotorClient", _FakeMotorClient)
    saved = dict(vars(db_module.db))
    db_module.db.client = None
    db_module.db.db = None
    if hasattr(db_module.db, "loop"):
        db_module.db.loop = None
    yield _FakeMotorClient
    vars(db_module.db).clear()
    vars(db_module.db).update(saved)


def test_a_new_event_loop_gets_a_new_client(fake_client):
    """Two `anyio.run` calls are two loops; the second must not reuse the first's client."""
    first = anyio.run(db_module.get_database)
    second = anyio.run(db_module.get_database)

    assert len(fake_client.instances) == 2, (
        "the client bound to the first (now closed) loop was reused - this is "
        "exactly what made worker.py fail with 'Event loop is closed'"
    )
    assert first != second


def test_the_previous_loops_client_is_closed_when_replaced(fake_client):
    """Replacing a client must release it, not leak its connection pool."""
    anyio.run(db_module.get_database)
    anyio.run(db_module.get_database)

    old, new = fake_client.instances
    assert old.closed is True
    assert new.closed is False


def test_one_event_loop_reuses_one_client(fake_client):
    """Within a single loop - the API's case - the client is created once."""

    async def call_three_times():
        return [await db_module.get_database() for _ in range(3)]

    results = anyio.run(call_three_times)

    assert len(fake_client.instances) == 1
    assert results[0] == results[1] == results[2]


def test_the_client_keeps_its_connection_settings(fake_client):
    """The fix must not change how the client is configured."""
    anyio.run(db_module.get_database)
    client = fake_client.instances[0]

    assert client.url == db_module.MONGODB_URL
    assert client.kwargs == {"serverSelectionTimeoutMS": 5000}


def test_close_database_closes_and_forgets_the_client(fake_client):
    """After close, the next call must build a fresh client, not use a closed one."""

    async def open_close_open():
        await db_module.get_database()
        await db_module.close_database()
        return await db_module.get_database()

    anyio.run(open_close_open)

    assert len(fake_client.instances) == 2
    assert fake_client.instances[0].closed is True
    assert fake_client.instances[1].closed is False


def test_close_database_without_a_client_is_a_no_op(fake_client):
    anyio.run(db_module.close_database)
    assert fake_client.instances == []
