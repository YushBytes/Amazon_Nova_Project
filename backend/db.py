import asyncio
import inspect
import os
import threading

# Upgrade Phase 11: PyMongo's native async client. Motor (used until now) is
# deprecated upstream in favour of it; the API is the same for every call this
# codebase makes, except that aggregate() and close() are coroutines.
from pymongo import AsyncMongoClient

# MongoDB Connection Configuration
MONGODB_URL = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
DATABASE_NAME = os.getenv("MONGODB_DB_NAME", "novaflow")


class Database:
    """Async MongoDB clients, one per live event loop.

    An async client is bound to the loop it first runs in. The API and (since
    upgrade Phase 3) the worker each run ONE long-lived loop, so each builds
    exactly one client. The development `inline` execution mode still runs a
    job on a thread with its own short-lived loop; that loop gets its own
    client.

    Upgrade Phase 0 kept a single client and closed it whenever a different
    loop asked - which, with two loops alive at once (the API's, plus an inline
    job thread's), closed the API's client out from under it. A client is now
    closed only when its own loop has closed.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: dict[asyncio.AbstractEventLoop, AsyncMongoClient] = {}

    def get(self, loop: asyncio.AbstractEventLoop):
        with self._lock:
            # Forget clients whose loop is gone (their sockets died with it;
            # an async close cannot run on a closed loop). Never touch a live
            # loop's client.
            for dead in [lp for lp in self._clients if lp.is_closed()]:
                self._clients.pop(dead)
            client = self._clients.get(loop)
            if client is None:
                client = AsyncMongoClient(MONGODB_URL, serverSelectionTimeoutMS=5000)
                self._clients[loop] = client
            return client[DATABASE_NAME]

    async def close(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            client = self._clients.pop(loop, None)
        if client is not None:
            result = client.close()
            if inspect.isawaitable(result):
                await result

    def open_count(self) -> int:
        with self._lock:
            return len(self._clients)


db = Database()


async def get_database():
    return db.get(asyncio.get_running_loop())


async def close_database():
    """Close the client belonging to the calling loop."""
    await db.close(asyncio.get_running_loop())
