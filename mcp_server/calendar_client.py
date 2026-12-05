"""HTTP client for the Shared Calendar backend. Returns model-friendly text for every outcome."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx

API_KEY_PREFIX = "sk_cal_"
ALIASES = {"IST": "Asia/Kolkata", "UTC": "UTC", "GMT": "UTC"}


def zone(name: str | None, default: str) -> str:
    n = (name or default).strip()
    return ALIASES.get(n.upper(), n)


def local(iso: str, tz: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo(tz))


def fmt_time(iso: str, tz: str) -> str:
    return local(iso, tz).strftime("%I:%M %p").lstrip("0")


def fmt_day(iso: str, tz: str) -> str:
    return local(iso, tz).strftime("%a %d %b %Y")


def tz_abbr(tz: str) -> str:
    return "IST" if tz == "Asia/Kolkata" else (datetime.now(ZoneInfo(tz)).tzname() or tz)


def add_minutes(start: str, minutes: int) -> str:
    dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
    return (dt + timedelta(minutes=minutes)).isoformat()


class CalendarClient:
    def __init__(self, base_url: str, api_key: str, default_tz: str = "Asia/Kolkata",
                 transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.default_tz = default_tz
        self._transport = transport

    # ---- plumbing -----------------------------------------------------------------
    def _config_error(self) -> str | None:
        if not self.base_url:
            return "Configuration error: CALENDAR_API_URL is not set in the Claude Desktop MCP config."
        if not self.api_key:
            return ("No API key. Generate one on the web app's 'Connect Claude' page, then either set "
                    "CALENDAR_API_KEY in claude_desktop_config.json (local) or send it to the hosted /mcp "
                    "endpoint as 'Authorization: Bearer sk_cal_...' or '?key=sk_cal_...'.")
        return None

    async def _call(self, method: str, path: str, **kw) -> httpx.Response:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=30, transport=self._transport,
                                     headers={"Authorization": f"Bearer {self.api_key}"}) as c:
            return await c.request(method, path, **kw)

    @staticmethod
    def _error_text(r: httpx.Response) -> str:
        try:
            body: dict[str, Any] = r.json()
        except ValueError:
            body = {}
        code, msg = body.get("error"), body.get("message") or r.text[:200]
        if r.status_code == 401 and code == "google_reauth_required":
            return "ERROR: Google access for this user expired. Ask the user to sign in again on the web app."
        if r.status_code == 401:
            return "ERROR: The calendar API key is invalid. Ask the user to generate a new key on the web app's Connect Claude page."
        if r.status_code == 404:
            return "ERROR: Event not found. Call list_events to get the current event IDs."
        if r.status_code == 422:
            return f"ERROR: Invalid input: {msg}"
        return f"ERROR ({r.status_code}): {msg}"

    def _event_line(self, e: dict[str, Any], tz: str) -> str:
        who = e.get("owner_name") or e.get("owner_email") or "unknown"
        if e.get("all_day"):
            when = f"{fmt_day(e['start'], tz)} (all day)"
        else:
            when = f"{fmt_day(e['start'], tz)} {fmt_time(e['start'], tz)}–{fmt_time(e['end'], tz)} {tz_abbr(tz)}"
        return f"- [{e['id']}] \"{e['title']}\" | {when} | owner: {who}"

    def _conflict_text(self, p: dict[str, Any], action: str) -> str:
        tz = p.get("timezone") or self.default_tz
        lines = [f"CONFLICT: {p.get('message', 'That time overlaps an existing booking.')}"]
        for c in p.get("conflicts", []):
            lines.append(f"  - Overlaps \"{c['title']}\" booked by {c.get('owner_name') or c.get('owner_email')} "
                         f"({fmt_time(c['start'], tz)}–{fmt_time(c['end'], tz)} {tz_abbr(tz)})")
        sug = p.get("suggestions", [])
        if sug:
            lines.append("Free alternative slots on the same day (computed by the calendar backend):")
            for i, s in enumerate(sug, 1):
                lines.append(f"  {i}. {s['label']}  (start={s['start']}, end={s['end']})")
            lines.append(f"Nothing was booked. Tell the user who holds the slot, offer these options, and when they "
                         f"choose one, call {action} again with that option's exact start and end.")
        else:
            lines.append("No free slot of that length remains that day within working hours. Nothing was booked. "
                         "Suggest another day (find_free_slots).")
        return "\n".join(lines)

    # ---- tools --------------------------------------------------------------------
    async def current_context(self) -> str:
        if err := self._config_error():
            return err
        r = await self._call("GET", "/me")
        if r.status_code != 200:
            return self._error_text(r)
        me = r.json()
        tz = self.default_tz
        now = datetime.now(timezone.utc).astimezone(ZoneInfo(tz))
        return (f"Current user: {me['name']} <{me['email']}>\n"
                f"Now: {now.strftime('%A %d %B %Y, %I:%M %p').replace(' 0', ' ')} {tz_abbr(tz)} ({now.isoformat(timespec='minutes')})\n"
                f"Today: {now.date().isoformat()} | Tomorrow: {(now.date() + timedelta(days=1)).isoformat()}\n"
                f"Default timezone: {tz}. Working hours for suggestions: 9:00 AM–6:00 PM.")

    async def list_events(self, date_from: str, date_to: str | None = None, tz: str | None = None) -> str:
        if err := self._config_error():
            return err
        tz = zone(tz, self.default_tz)
        try:
            d0 = date.fromisoformat(date_from)
            d1 = date.fromisoformat(date_to) if date_to else d0
        except ValueError:
            return "ERROR: dates must be YYYY-MM-DD."
        params = {"start": f"{d0.isoformat()}T00:00", "end": f"{(d1 + timedelta(days=1)).isoformat()}T00:00", "tz": tz}
        r = await self._call("GET", "/events", params=params)
        if r.status_code != 200:
            return self._error_text(r)
        events = sorted(r.json(), key=lambda e: e["start"])
        span = d0.isoformat() if d1 == d0 else f"{d0.isoformat()} to {d1.isoformat()}"
        if not events:
            return f"No events on the shared calendar for {span}."
        return f"Events on the shared calendar for {span} ({tz}):\n" + "\n".join(self._event_line(e, tz) for e in events)

    async def create_event(self, title: str, start: str, end: str | None = None, duration_minutes: int | None = None,
                           tz: str | None = None, description: str = "") -> str:
        if err := self._config_error():
            return err
        tz = zone(tz, self.default_tz)
        if not end:
            end = add_minutes(start, duration_minutes or 60)
        body = {"title": title, "start": start, "end": end, "timezone": tz, "description": description}
        r = await self._call("POST", "/events", params={"via": "mcp"}, json=body)
        if r.status_code == 409:
            return self._conflict_text(r.json(), "create_event")
        if r.status_code != 201:
            return self._error_text(r)
        return "BOOKED: " + self._event_line(r.json(), tz).lstrip("- ")

    async def update_event(self, event_id: str, title: str | None = None, start: str | None = None,
                           end: str | None = None, tz: str | None = None, description: str | None = None) -> str:
        if err := self._config_error():
            return err
        body = {k: v for k, v in {"title": title, "start": start, "end": end, "description": description}.items()
                if v is not None}
        if tz:
            body["timezone"] = zone(tz, self.default_tz)
        elif start or end:
            body["timezone"] = self.default_tz
        if not body:
            return "ERROR: nothing to change. Provide a new title, start, end or description."
        r = await self._call("PATCH", f"/events/{event_id}", params={"via": "mcp"}, json=body)
        if r.status_code == 409:
            return self._conflict_text(r.json(), "update_event (same event_id)")
        if r.status_code != 200:
            return self._error_text(r)
        return "UPDATED: " + self._event_line(r.json(), body.get("timezone") or self.default_tz).lstrip("- ")

    async def delete_event(self, event_id: str) -> str:
        if err := self._config_error():
            return err
        r = await self._call("DELETE", f"/events/{event_id}")
        if r.status_code != 204:
            return self._error_text(r)
        return f"DELETED: event {event_id} was removed from the shared calendar."

    async def free_slots(self, day: str, duration_minutes: int = 60, tz: str | None = None) -> str:
        if err := self._config_error():
            return err
        tz = zone(tz, self.default_tz)
        r = await self._call("GET", "/slots", params={"date": day, "duration_minutes": duration_minutes, "tz": tz})
        if r.status_code != 200:
            return self._error_text(r)
        slots = r.json().get("slots", [])
        if not slots:
            return f"No free {duration_minutes}-minute slots on {day} within working hours."
        lines = [f"Free {duration_minutes}-minute slots on {day} ({tz}):"]
        lines += [f"  {i}. {s['label']}  (start={s['start']}, end={s['end']})" for i, s in enumerate(slots[:12], 1)]
        if len(slots) > 12:
            lines.append(f"  …and {len(slots) - 12} more.")
        return "\n".join(lines)
