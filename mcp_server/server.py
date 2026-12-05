"""Shared Calendar MCP server (stdio). Exposes the shared Google Calendar to Claude Desktop.

Env (set in claude_desktop_config.json, never committed):
  CALENDAR_API_URL  - backend base URL, e.g. https://xxx.up.railway.app
  CALENDAR_API_KEY  - personal key from the web app's "Connect Claude" page (sk_cal_...)
  DEFAULT_TZ        - default IANA timezone (Asia/Kolkata)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from calendar_client import CalendarClient  # noqa: E402

client = CalendarClient(
    base_url=os.environ.get("CALENDAR_API_URL", ""),
    api_key=os.environ.get("CALENDAR_API_KEY", ""),
    default_tz=os.environ.get("DEFAULT_TZ", "Asia/Kolkata"),
)

mcp = FastMCP(
    "shared-calendar",
    instructions=(
        "Manage the team's shared Google Calendar. Always call get_current_context first to learn today's date "
        "and the user's identity. Resolve 'my <event>' with list_events before update_event/delete_event. On a "
        "CONFLICT result, tell the user who holds the slot and the time range, list the numbered alternatives, "
        "and book only the option the user picks."
    ),
)


@mcp.tool()
async def get_current_context() -> str:
    """Who the user is, the current date/time in their timezone, and today's/tomorrow's dates.
    Call this before interpreting relative dates like 'today', 'tomorrow' or 'next Monday'."""
    return await client.current_context()


@mcp.tool()
async def list_events(date_from: str, date_to: str | None = None, timezone: str | None = None) -> str:
    """List events on the shared calendar (all users) between two dates, inclusive.
    date_from/date_to: YYYY-MM-DD. timezone: IANA name like 'Asia/Kolkata' (default) or 'UTC'.
    Each line shows [event_id], title, local time range and owner."""
    return await client.list_events(date_from, date_to, timezone)


@mcp.tool()
async def create_event(title: str, start: str, end: str | None = None, duration_minutes: int | None = None,
                       timezone: str | None = None, description: str = "") -> str:
    """Book an event on the shared calendar as the current user.
    start/end: local wall-clock 'YYYY-MM-DDTHH:MM' in `timezone` (or full ISO with offset).
    Give either end or duration_minutes (default 60). timezone defaults to Asia/Kolkata (IST).
    Returns BOOKED, or CONFLICT with who holds the slot and numbered alternative slots (nothing is booked then)."""
    return await client.create_event(title, start, end, duration_minutes, timezone, description)


@mcp.tool()
async def update_event(event_id: str, title: str | None = None, start: str | None = None, end: str | None = None,
                       timezone: str | None = None, description: str | None = None) -> str:
    """Edit or reschedule an event by its event_id (from list_events). Only pass fields that change.
    If only start is given, the original duration is kept. Returns UPDATED, or CONFLICT with alternatives."""
    return await client.update_event(event_id, title, start, end, timezone, description)


@mcp.tool()
async def delete_event(event_id: str) -> str:
    """Remove an event from the shared calendar by its event_id (from list_events)."""
    return await client.delete_event(event_id)


@mcp.tool()
async def find_free_slots(date: str, duration_minutes: int = 60, timezone: str | None = None) -> str:
    """Free slots of the given length on a date (YYYY-MM-DD) within working hours (9 AM–6 PM local),
    considering every user's bookings."""
    return await client.free_slots(date, duration_minutes, timezone)


if __name__ == "__main__":
    mcp.run()  # stdio transport
