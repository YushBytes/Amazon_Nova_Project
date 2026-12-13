import asyncio
import os
from motor.motor_asyncio import AsyncIOMotorClient

# MongoDB Connection Configuration
MONGODB_URL = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
DATABASE_NAME = os.getenv("MONGODB_DB_NAME", "novaflow")

class Database:
    client: AsyncIOMotorClient = None
    db = None
    # The event loop `client` was created on. A motor client is bound to the
    # loop it first runs in and cannot be used from any other.
    loop: asyncio.AbstractEventLoop = None

db = Database()

async def get_database():
    # One client per event loop. The API runs a single loop for its whole
    # life, so it still builds exactly one client. The worker calls
    # `anyio.run(...)` per operation - a new loop each time, closed on return -
    # and reusing the first loop's client there raised "Event loop is closed"
    # on every query after the first. See tests/test_db_lifecycle.py.
    loop = asyncio.get_running_loop()
    if db.client is None or db.loop is not loop:
        if db.client is not None:
            # Bound to a loop that is gone; release its connection pool.
            db.client.close()
        # Add serverSelectionTimeoutMS for better handling of cloud connection failures
        db.client = AsyncIOMotorClient(
            MONGODB_URL,
            serverSelectionTimeoutMS=5000
        )
        db.db = db.client[DATABASE_NAME]
        db.loop = loop
    return db.db

async def close_database():
    if db.client:
        db.client.close()
        db.client = None
        db.db = None
        db.loop = None
