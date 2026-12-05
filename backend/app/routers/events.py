from __future__ import annotations

from datetime import date as date_t, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse

from ..config import get_settings
from ..deps import current_user, database, gcal_for
from ..schemas import EventIn, EventPatch
from ..services import events as svc
from ..services.slots import free_slots
from ..services.timeutil import resolve_tz, to_utc

router = APIRouter(tags=["events"])


def _tz(name: str | None) -> str:
    try:
        return resolve_tz(name or get_settings().default_tz).key
    except ValueError as exc:
        raise HTTPException(422, detail={"error": "invalid_timezone", "message": str(exc)}) from exc


def _times(start: str, end: str, tz: str) -> tuple[datetime, datetime]:
    try:
        s, e = to_utc(start, tz), to_utc(end, tz)
    except ValueError as exc:
        raise HTTPException(422, detail={"error": "invalid_datetime", "message": str(exc)}) from exc
    if e <= s:
        raise HTTPException(422, detail={"error": "invalid_range", "message": "End must be after start."})
    return s, e


def _via(user_agent_hint: str | None) -> str:
    return "mcp" if (user_agent_hint or "").lower() == "mcp" else "web"


@router.get("/events")
async def get_events(
    start: str | None = None,
    end: str | None = None,
    tz: str | None = None,
    gcal=Depends(gcal_for),
    db=Depends(database),
):
    zone = _tz(tz)
    now = svc.utcnow()
    s = to_utc(start, zone) if start else now - timedelta(days=7)
    e = to_utc(end, zone) if end else now + timedelta(days=30)
    return await svc.list_events(gcal, db, s, e)


@router.post("/events/check")
async def check_event(body: EventIn, exclude_id: str | None = None, gcal=Depends(gcal_for), db=Depends(database)):
    tz = _tz(body.timezone)
    s, e = _times(body.start, body.end, tz)
    payload = await svc.check_conflicts(gcal, db, s, e, tz, exclude_id=exclude_id)
    return {"conflict": False} if payload is None else {"conflict": True, **payload}


@router.post("/events", status_code=201)
async def create_event(
    body: EventIn,
    via: str | None = Query(default=None, description="'mcp' when called by the MCP server"),
    user=Depends(current_user),
    gcal=Depends(gcal_for),
    db=Depends(database),
):
    tz = _tz(body.timezone)
    s, e = _times(body.start, body.end, tz)
    async with svc.write_lock:
        payload = await svc.check_conflicts(gcal, db, s, e, tz)
        if payload:
            await svc.log_conflict(db, user, _via(via), s, e, tz, payload)
            return JSONResponse(status_code=409, content=payload)
        ev = await gcal.insert(svc.google_body(body.title, s, e, tz, body.description or ""))
    now = svc.utcnow()
    await db.event_meta.update_one(
        {"google_event_id": ev["id"]},
        {"$set": {"created_by": user["email"], "created_via": _via(via), "created_at": now,
                  "updated_at": now, "updated_by": user["email"]}},
        upsert=True,
    )
    await svc.mark_rebooked(db, user, s, e)
    users = await svc.users_by_email(db)
    meta = {ev["id"]: {"created_via": _via(via)}}
    return await svc.event_out(ev, users, meta)


@router.patch("/events/{event_id}")
async def update_event(
    event_id: str,
    body: EventPatch,
    via: str | None = None,
    user=Depends(current_user),
    gcal=Depends(gcal_for),
    db=Depends(database),
):
    current = await gcal.get(event_id)
    cur_tz = (current.get("start") or {}).get("timeZone")
    tz = _tz(body.timezone or cur_tz)
    times_changed = body.start is not None or body.end is not None or body.timezone is not None
    s = e = None
    if times_changed:
        cur_s, _ = svc._g_time(current.get("start", {}))
        cur_e, _ = svc._g_time(current.get("end", {}))
        try:
            s = to_utc(body.start, tz) if body.start is not None else cur_s
            e = to_utc(body.end, tz) if body.end is not None else None
        except ValueError as exc:
            raise HTTPException(422, detail={"error": "invalid_datetime", "message": str(exc)}) from exc
        if e is None:
            # moving only the start keeps the original duration
            e = s + (cur_e - cur_s) if (body.start is not None and cur_s and cur_e) else cur_e
        if s is None or e is None or e <= s:
            raise HTTPException(422, detail={"error": "invalid_range", "message": "End must be after start."})
    async with svc.write_lock:
        if times_changed:
            payload = await svc.check_conflicts(gcal, db, s, e, tz, exclude_id=event_id)
            if payload:
                await svc.log_conflict(db, user, _via(via), s, e, tz, payload)
                return JSONResponse(status_code=409, content=payload)
        ev = await gcal.patch(event_id, svc.google_body(body.title, s, e, tz, body.description))
    await db.event_meta.update_one(
        {"google_event_id": event_id},
        {"$set": {"updated_at": svc.utcnow(), "updated_by": user["email"]},
         "$setOnInsert": {"created_via": "external"}},
        upsert=True,
    )
    if times_changed:
        await svc.mark_rebooked(db, user, s, e)
    users = await svc.users_by_email(db)
    meta = {m["google_event_id"]: m async for m in db.event_meta.find({"google_event_id": event_id})}
    return await svc.event_out(ev, users, meta)


@router.delete("/events/{event_id}", status_code=204)
async def delete_event(event_id: str, user=Depends(current_user), gcal=Depends(gcal_for), db=Depends(database)):
    await gcal.delete(event_id)
    await db.event_meta.update_one(
        {"google_event_id": event_id},
        {"$set": {"deleted_at": svc.utcnow(), "deleted_by": user["email"]}},
        upsert=True,
    )
    return Response(status_code=204)


@router.get("/slots")
async def get_slots(
    date: date_t,
    duration_minutes: int = Query(default=60, ge=15, le=600),
    tz: str | None = None,
    gcal=Depends(gcal_for),
    db=Depends(database),
):
    s = get_settings()
    zone = _tz(tz)
    z = resolve_tz(zone)
    day_start = datetime.combine(date, time(0), z)
    users = await svc.users_by_email(db)
    raw = await gcal.list(day_start - timedelta(days=1), day_start + timedelta(days=2))
    busy = [iv for ev in raw if (iv := svc.to_interval(ev, users))]
    slots = free_slots(date, timedelta(minutes=duration_minutes), busy, zone, now=svc.utcnow(),
                       work_start=s.work_start_hour, work_end=s.work_end_hour)
    return {"date": date.isoformat(), "timezone": zone, "duration_minutes": duration_minutes,
            "slots": svc.slot_payload(slots, zone)}
