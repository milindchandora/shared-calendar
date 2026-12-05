"""Shared Calendar MCP server. Exposes the team's shared Google Calendar to Claude.

Two transports, same six tools:
  python server.py          stdio, for Claude Desktop (claude_desktop_config.json)
  python server.py --http   Streamable HTTP at /mcp, for hosted use (Railway)

Env:
  CALENDAR_API_URL  backend base URL, e.g. https://xxx.up.railway.app
  CALENDAR_API_KEY  (stdio) personal key from the web app's "Connect Claude" page (sk_cal_...)
  DEFAULT_TZ        default IANA timezone (Asia/Kolkata)
  PORT              (http) port to listen on

In HTTP mode every request authenticates with the caller's own key:
  Authorization: Bearer sk_cal_...      (preferred)
  https://<host>/mcp?key=sk_cal_...      (for clients that cannot send headers, e.g. claude.ai custom connectors)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx  # noqa: E402
from mcp.server.fastmcp import Context, FastMCP  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from calendar_client import API_KEY_PREFIX, CalendarClient  # noqa: E402

API_URL = os.environ.get("CALENDAR_API_URL", "")
ENV_KEY = os.environ.get("CALENDAR_API_KEY", "")
DEFAULT_TZ = os.environ.get("DEFAULT_TZ", "Asia/Kolkata")
BACKEND_TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests inject a mock here

# FastMCP defaults to host=127.0.0.1, which turns on DNS-rebinding protection that only accepts
# "localhost" Host headers, so every request to a public domain would get 421. We listen on all
# interfaces; set MCP_ALLOWED_HOSTS (e.g. "my-mcp.up.railway.app") to re-enable the Host check.
_allowed = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=bool(_allowed),
    allowed_hosts=_allowed + [f"{h}:*" for h in _allowed],
)

mcp = FastMCP(
    "shared-calendar",
    instructions=(
        "Manage the team's shared Google Calendar. Always call get_current_context first to learn today's date "
        "and the user's identity. Resolve 'my <event>' with list_events before update_event/delete_event. On a "
        "CONFLICT result, tell the user who holds the slot and the time range, list the numbered alternatives, "
        "and book only the option the user picks."
    ),
    host="0.0.0.0",
    transport_security=_security,
    stateless_http=True,  # no server-side sessions: safe behind restarts / load balancers
    json_response=True,
)


def extract_key(headers: Mapping[str, str], query: Mapping[str, str]) -> str | None:
    """The caller's personal API key from `Authorization: Bearer sk_cal_...` or `?key=sk_cal_...`."""
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token.startswith(API_KEY_PREFIX):
            return token
    q = (query.get("key") or "").strip()
    return q if q.startswith(API_KEY_PREFIX) else None


def client_for(ctx: Context | None) -> CalendarClient:
    """Per-request client: HTTP callers use their own key; stdio falls back to the env key."""
    key = None
    req = getattr(getattr(ctx, "request_context", None), "request", None) if ctx else None
    if req is not None:
        key = extract_key(req.headers, req.query_params)
    return CalendarClient(API_URL, key or ENV_KEY, DEFAULT_TZ, transport=BACKEND_TRANSPORT)


@mcp.tool()
async def get_current_context(ctx: Context) -> str:
    """Who the user is, the current date/time in their timezone, and today's/tomorrow's dates.
    Call this before interpreting relative dates like 'today', 'tomorrow' or 'next Monday'."""
    return await client_for(ctx).current_context()


@mcp.tool()
async def list_events(ctx: Context, date_from: str, date_to: str | None = None, timezone: str | None = None) -> str:
    """List events on the shared calendar (all users) between two dates, inclusive.
    date_from/date_to: YYYY-MM-DD. timezone: IANA name like 'Asia/Kolkata' (default) or 'UTC'.
    Each line shows [event_id], title, local time range and owner."""
    return await client_for(ctx).list_events(date_from, date_to, timezone)


@mcp.tool()
async def create_event(ctx: Context, title: str, start: str, end: str | None = None,
                       duration_minutes: int | None = None, timezone: str | None = None,
                       description: str = "") -> str:
    """Book an event on the shared calendar as the current user.
    start/end: local wall-clock 'YYYY-MM-DDTHH:MM' in `timezone` (or full ISO with offset).
    Give either end or duration_minutes (default 60). timezone defaults to Asia/Kolkata (IST).
    Returns BOOKED, or CONFLICT with who holds the slot and numbered alternative slots (nothing is booked then)."""
    return await client_for(ctx).create_event(title, start, end, duration_minutes, timezone, description)


@mcp.tool()
async def update_event(ctx: Context, event_id: str, title: str | None = None, start: str | None = None,
                       end: str | None = None, timezone: str | None = None,
                       description: str | None = None) -> str:
    """Edit or reschedule an event by its event_id (from list_events). Only pass fields that change.
    If only start is given, the original duration is kept. Returns UPDATED, or CONFLICT with alternatives."""
    return await client_for(ctx).update_event(event_id, title, start, end, timezone, description)


@mcp.tool()
async def delete_event(ctx: Context, event_id: str) -> str:
    """Remove an event from the shared calendar by its event_id (from list_events)."""
    return await client_for(ctx).delete_event(event_id)


@mcp.tool()
async def find_free_slots(ctx: Context, date: str, duration_minutes: int = 60, timezone: str | None = None) -> str:
    """Free slots of the given length on a date (YYYY-MM-DD) within working hours (9 AM–6 PM local),
    considering every user's bookings."""
    return await client_for(ctx).free_slots(date, duration_minutes, timezone)


def build_http_app():
    """Starlette app: Streamable HTTP MCP at /mcp plus GET /health."""
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    # A session manager can only run once; reset it so every built app gets its own (matters in tests).
    mcp._session_manager = None
    app = mcp.streamable_http_app()

    async def health(_request):
        return JSONResponse({"status": "ok"})

    app.router.routes.append(Route("/health", health, methods=["GET"]))
    return app


if __name__ == "__main__":
    if "--http" in sys.argv:
        import uvicorn

        uvicorn.run(build_http_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
                    proxy_headers=True, forwarded_allow_ips="*")
    else:
        mcp.run()  # stdio transport (Claude Desktop)
