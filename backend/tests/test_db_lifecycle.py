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

    async def close(self):          # PyMongo async: close() is a coroutine
        self.closed = True


@pytest.fixture
def fake_client(monkeypatch):
    """Use the fake client class, and leave the module's cache as found."""
    _FakeMotorClient.instances = []
    monkeypatch.setattr(db_module, "AsyncMongoClient", _FakeMotorClient)
    monkeypatch.setattr(db_module, "db", db_module.Database())
    yield _FakeMotorClient


def test_a_new_event_loop_gets_a_new_client(fake_client):
    """Two `anyio.run` calls are two loops; the second must not reuse the first's client."""
    first = anyio.run(db_module.get_database)
    second = anyio.run(db_module.get_database)

    assert len(fake_client.instances) == 2, (
        "the client bound to the first (now closed) loop was reused - this is "
        "exactly what made worker.py fail with 'Event loop is closed'"
    )
    assert first != second


def test_a_closed_loops_client_is_released_on_the_next_request(fake_client):
    """A client whose loop has closed is released and never reused.

    Upgrade Phase 11 (PyMongo async): its close() is a coroutine and cannot
    run on the dead loop, so the client is forgotten rather than closed; only
    the development inline mode creates short-lived loops at all.
    """
    anyio.run(db_module.get_database)
    anyio.run(db_module.get_database)

    old, new = fake_client.instances
    assert old is not new
    assert db_module.db.open_count() == 1          # the dead loop's client is gone
    assert new.closed is False


def test_a_live_loops_client_is_never_closed_by_another_loop(fake_client):
    """Upgrade Phase 3 regression.

    The Phase 0 fix closed the cached client whenever a DIFFERENT loop asked
    for one. With two live loops - the API's, and an inline job thread's
    short-lived one - that closed the API's client mid-request. A live loop's
    client must survive another loop building its own.
    """
    import threading

    async def outer():
        mine = await db_module.get_database()
        done = threading.Event()

        def other_loop():
            anyio.run(db_module.get_database)
            done.set()

        thread = threading.Thread(target=other_loop)
        thread.start()
        thread.join(10)
        assert done.is_set()
        # Ask again on this (still live) loop: same client, not closed.
        return mine, await db_module.get_database()

    first, again = anyio.run(outer)
    assert first == again
    api_client = fake_client.instances[0]
    assert api_client.closed is False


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
