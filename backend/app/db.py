from __future__ import annotations

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from .config import get_settings

_client: AsyncIOMotorClient | None = None


def get_db() -> AsyncIOMotorDatabase:
    global _client
    s = get_settings()
    if _client is None:
        if not s.mongodb_uri:
            raise RuntimeError("MONGODB_URI is not configured")
        _client = AsyncIOMotorClient(s.mongodb_uri, serverSelectionTimeoutMS=8000, tz_aware=True)
    return _client[s.mongodb_db]


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    await db.users.create_index("email", unique=True)
    await db.users.create_index("api_key_hash", sparse=True)
    await db.event_meta.create_index("google_event_id", unique=True)
    await db.conflict_logs.create_index([("requested_by", 1), ("created_at", -1)])
