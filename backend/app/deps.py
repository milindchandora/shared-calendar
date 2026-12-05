from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import Depends, Header, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from .config import get_settings
from .db import get_db
from .security import API_KEY_PREFIX, decode_jwt, decrypt, hash_api_key
from .services.gcal import GCalClient, GoogleCalendarClient, GoogleReauthRequired


def database() -> AsyncIOMotorDatabase:
    return get_db()


async def current_user(
    authorization: str | None = Header(default=None),
    db: AsyncIOMotorDatabase = Depends(database),
) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, detail={"error": "unauthorized", "message": "Missing bearer token"})
    token = authorization.split(" ", 1)[1].strip()
    user = None
    if token.startswith(API_KEY_PREFIX):
        user = await db.users.find_one({"api_key_hash": hash_api_key(token)})
    else:
        claims = decode_jwt(token)
        if claims and ObjectId.is_valid(claims.get("sub", "")):
            user = await db.users.find_one({"_id": ObjectId(claims["sub"])})
    if not user:
        raise HTTPException(401, detail={"error": "unauthorized", "message": "Invalid or expired credentials"})
    return user


def gcal_for(user: dict[str, Any] = Depends(current_user)) -> GCalClient:
    s = get_settings()
    refresh = decrypt(user.get("refresh_token_enc") or "") if user.get("refresh_token_enc") else None
    if not refresh:
        raise GoogleReauthRequired()
    return GoogleCalendarClient(refresh, s.google_client_id, s.google_client_secret, s.google_calendar_id)
