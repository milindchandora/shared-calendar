from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from google.auth.transport import requests as g_requests
from google.oauth2 import id_token as g_id_token

from ..config import get_settings
from ..deps import current_user, database
from ..schemas import AuthOut, GoogleAuthIn, UserOut
from ..security import create_jwt, encrypt, hash_api_key, new_api_key
from ..services.events import PALETTE, utcnow

router = APIRouter(tags=["auth"])


def verify_google_id_token(token: str) -> dict[str, Any]:
    """Verify signature, audience and expiry of a Google ID token. Patched in tests."""
    return g_id_token.verify_oauth2_token(token, g_requests.Request(), get_settings().google_client_id)


def user_out(u: dict[str, Any]) -> UserOut:
    return UserOut(id=str(u["_id"]), email=u["email"], name=u.get("name") or u["email"],
                   picture=u.get("picture"), color=u.get("color", "#6B7280"),
                   has_api_key=bool(u.get("api_key_hash")),
                   calendar_connected=bool(u.get("refresh_token_enc")))


@router.post("/auth/google", response_model=AuthOut)
async def auth_google(body: GoogleAuthIn, db=Depends(database)):
    try:
        claims = verify_google_id_token(body.id_token)
    except Exception as exc:  # invalid signature / audience / expiry
        raise HTTPException(401, detail={"error": "invalid_id_token", "message": str(exc)}) from exc
    if not claims.get("email_verified", True):
        raise HTTPException(401, detail={"error": "email_not_verified"})
    email = claims["email"].lower()
    existing = await db.users.find_one({"email": email})
    update: dict[str, Any] = {"name": claims.get("name") or email, "picture": claims.get("picture"),
                              "updated_at": utcnow()}
    if body.refresh_token:
        update["refresh_token_enc"] = encrypt(body.refresh_token)
    if existing:
        await db.users.update_one({"_id": existing["_id"]}, {"$set": update})
    else:
        count = await db.users.count_documents({})
        update.update({"email": email, "color": PALETTE[count % len(PALETTE)], "created_at": utcnow()})
        await db.users.insert_one(update)
    user = await db.users.find_one({"email": email})
    return AuthOut(token=create_jwt(str(user["_id"]), email), user=user_out(user))


@router.get("/me", response_model=UserOut)
async def me(user=Depends(current_user)):
    return user_out(user)


@router.post("/me/api-key")
async def regenerate_api_key(user=Depends(current_user), db=Depends(database)):
    key = new_api_key()
    await db.users.update_one({"_id": user["_id"]}, {"$set": {"api_key_hash": hash_api_key(key)}})
    return {"api_key": key, "note": "Shown once. Store it in your Claude Desktop config."}


@router.get("/users", response_model=list[UserOut])
async def list_users(_=Depends(current_user), db=Depends(database)):
    return [user_out(u) async for u in db.users.find({}).sort("created_at", 1)]
