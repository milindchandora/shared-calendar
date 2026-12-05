"""Event orchestration: Google <-> metadata, conflict checks, suggestion payloads."""
from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta, timezone
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase

from ..config import get_settings
from .conflicts import Interval, find_conflicts
from .gcal import GCalClient
from .slots import suggest_slots
from .timeutil import fmt_local, resolve_tz, to_utc, tz_label

UNKNOWN_COLOR = "#6B7280"
PALETTE = ["#4F46E5", "#E11D48", "#059669", "#D97706", "#0891B2", "#7C3AED"]

# Serializes check-then-write within this process (closes the double-booking race on one instance).
write_lock = asyncio.Lock()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _g_time(part: dict[str, Any]) -> tuple[datetime | None, bool]:
    if "dateTime" in part:
        return to_utc(part["dateTime"], part.get("timeZone")), False
    if "date" in part:
        return to_utc(part["date"] + "T00:00:00", part.get("timeZone") or "UTC"), True
    return None, False


def to_interval(ev: dict[str, Any], users: dict[str, dict]) -> Interval | None:
    """Google event -> Interval, or None for all-day/cancelled events (they never block)."""
    if ev.get("status") == "cancelled":
        return None
    start, all_day = _g_time(ev.get("start", {}))
    end, _ = _g_time(ev.get("end", {}))
    if all_day or start is None or end is None:
        return None
    email = (ev.get("creator") or {}).get("email")
    u = users.get(email or "")
    return Interval(id=ev["id"], title=ev.get("summary") or "(no title)", start=start, end=end,
                    owner_email=email, owner_name=(u or {}).get("name") or email)


async def users_by_email(db: AsyncIOMotorDatabase) -> dict[str, dict]:
    return {u["email"]: u async for u in db.users.find({}, {"refresh_token_enc": 0, "api_key_hash": 0})}


async def event_out(ev: dict[str, Any], users: dict[str, dict], meta: dict[str, dict]) -> dict[str, Any]:
    start, all_day = _g_time(ev.get("start", {}))
    end, _ = _g_time(ev.get("end", {}))
    email = (ev.get("creator") or {}).get("email")
    u = users.get(email or "")
    m = meta.get(ev["id"], {})
    return {
        "id": ev["id"],
        "title": ev.get("summary") or "(no title)",
        "description": ev.get("description") or "",
        "start": iso(start) if start else None,
        "end": iso(end) if end else None,
        "all_day": all_day,
        "timezone": (ev.get("start") or {}).get("timeZone") or get_settings().default_tz,
        "owner_email": email,
        "owner_name": (u or {}).get("name") or email,
        "owner_color": (u or {}).get("color") or UNKNOWN_COLOR,
        "created_via": m.get("created_via", "external"),
        "html_link": ev.get("htmlLink"),
    }


async def list_events(gcal: GCalClient, db: AsyncIOMotorDatabase, start: datetime, end: datetime) -> list[dict]:
    raw = [e for e in await gcal.list(start, end) if e.get("status") != "cancelled"]
    users = await users_by_email(db)
    ids = [e["id"] for e in raw]
    meta = {m["google_event_id"]: m async for m in db.event_meta.find({"google_event_id": {"$in": ids}})}
    return [await event_out(e, users, meta) for e in raw]


def conflict_message(conflicts: list[Interval], tz: str) -> str:
    c = conflicts[0]
    lbl = tz_label(tz)
    who = c.owner_name or c.owner_email or "someone"
    msg = (f"That time slot overlaps with {who}'s booking \"{c.title}\" from "
           f"{fmt_local(c.start, tz)} to {fmt_local(c.end, tz)} {lbl}.")
    if len(conflicts) > 1:
        msg += f" (+{len(conflicts) - 1} more overlapping event{'s' if len(conflicts) > 2 else ''})"
    return msg


def slot_payload(slots: list[tuple[datetime, datetime]], tz: str) -> list[dict[str, str]]:
    lbl = tz_label(tz)
    return [{"start": iso(s), "end": iso(e), "label": f"{fmt_local(s, tz)} – {fmt_local(e, tz)} {lbl}"}
            for s, e in slots]


async def check_conflicts(
    gcal: GCalClient,
    db: AsyncIOMotorDatabase,
    start: datetime,
    end: datetime,
    tz: str,
    exclude_id: str | None = None,
) -> dict[str, Any] | None:
    """None if free; otherwise the 409 conflict payload (with suggestions)."""
    s = get_settings()
    window_start, window_end = start - timedelta(days=1), end + timedelta(days=1)
    users = await users_by_email(db)
    intervals = [iv for e in await gcal.list(window_start, window_end) if (iv := to_interval(e, users))]
    conflicts = find_conflicts(start, end, intervals, exclude_id=exclude_id)
    if not conflicts:
        return None
    busy = [iv for iv in intervals if iv.id != exclude_id]
    slots = suggest_slots(start, end - start, busy, tz, now=utcnow(),
                          work_start=s.work_start_hour, work_end=s.work_end_hour)
    message = conflict_message(conflicts, tz)
    zone = resolve_tz(tz)
    work_day_end = datetime.combine(start.astimezone(zone).date(), time(s.work_end_hour), zone)
    if work_day_end <= utcnow():
        message += " The working hours of that day have already passed, so no alternative slots can be offered; choose a future time."
    elif len(slots) < 2:
        message += (" Fewer than 2 free slots remain on that day within working hours "
                    f"({s.work_start_hour}:00–{s.work_end_hour}:00 {tz_label(tz)}).")
    return {
        "error": "conflict",
        "message": message,
        "conflicts": [
            {"id": c.id, "title": c.title, "owner_email": c.owner_email, "owner_name": c.owner_name,
             "start": iso(c.start), "end": iso(c.end),
             "label": f"{fmt_local(c.start, tz)} – {fmt_local(c.end, tz)} {tz_label(tz)}"}
            for c in conflicts
        ],
        "suggestions": slot_payload(slots, tz),
        "timezone": resolve_tz(tz).key,
    }


def google_body(title: str | None, start: datetime | None, end: datetime | None, tz: str,
                description: str | None) -> dict[str, Any]:
    zone = resolve_tz(tz)
    body: dict[str, Any] = {}
    if title is not None:
        body["summary"] = title
    if description is not None:
        body["description"] = description
    if start is not None:
        body["start"] = {"dateTime": start.astimezone(zone).isoformat(), "timeZone": zone.key}
    if end is not None:
        body["end"] = {"dateTime": end.astimezone(zone).isoformat(), "timeZone": zone.key}
    return body


async def log_conflict(db, user: dict, via: str, start: datetime, end: datetime, tz: str,
                       payload: dict[str, Any]) -> None:
    await db.conflict_logs.insert_one({
        "requested_by": user["email"],
        "via": via,
        "requested_start": start,
        "requested_end": end,
        "tz": tz,
        "conflicting_events": payload["conflicts"],
        "suggestions": payload["suggestions"],
        "resolution": "rejected",
        "created_at": utcnow(),
    })


async def mark_rebooked(db, user: dict, start: datetime, end: datetime) -> None:
    """If this booking matches a suggestion from a recent conflict of the same user, mark it resolved."""
    since = utcnow() - timedelta(minutes=60)
    s_iso, e_iso = iso(start), iso(end)
    await db.conflict_logs.update_one(
        {"requested_by": user["email"], "resolution": "rejected", "created_at": {"$gte": since},
         "suggestions": {"$elemMatch": {"start": s_iso, "end": e_iso}}},
        {"$set": {"resolution": "rebooked", "resolved_at": utcnow()}},
    )
