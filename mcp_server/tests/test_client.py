import json

import httpx
import pytest

from calendar_client import CalendarClient

BASE = "https://api.test"


def make(handler, key="sk_cal_test"):
    return CalendarClient(BASE, key, "Asia/Kolkata", transport=httpx.MockTransport(handler))


CONFLICT = {
    "error": "conflict",
    "message": "That time slot overlaps with User A's booking \"Arch review\" from 2:30 PM to 3:30 PM IST.",
    "conflicts": [{"id": "e1", "title": "Arch review", "owner_email": "a@gmail.com", "owner_name": "User A",
                   "start": "2027-01-11T09:00:00Z", "end": "2027-01-11T10:00:00Z", "label": "x"}],
    "suggestions": [
        {"start": "2027-01-11T08:00:00Z", "end": "2027-01-11T09:00:00Z", "label": "1:30 PM – 2:30 PM IST"},
        {"start": "2027-01-11T10:00:00Z", "end": "2027-01-11T11:00:00Z", "label": "3:30 PM – 4:30 PM IST"},
    ],
    "timezone": "Asia/Kolkata",
}


async def test_create_conflict_is_text_with_owner_and_options():
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"] = req.headers["authorization"]
        seen["via"] = req.url.params.get("via")
        seen["body"] = json.loads(req.content)
        return httpx.Response(409, json=CONFLICT)

    out = await make(handler).create_event("Design sync", "2027-01-11T14:00", duration_minutes=60)
    assert out.startswith("CONFLICT")
    assert "User A" in out and "2:30 PM" in out and "IST" in out
    assert "1. 1:30 PM – 2:30 PM IST" in out and "2. 3:30 PM – 4:30 PM IST" in out
    assert "start=2027-01-11T08:00:00Z" in out
    assert seen["auth"] == "Bearer sk_cal_test"
    assert seen["via"] == "mcp"
    assert seen["body"]["end"] == "2027-01-11T15:00:00"  # default 60 min duration
    assert seen["body"]["timezone"] == "Asia/Kolkata"


async def test_create_success():
    ev = {"id": "abc", "title": "Design sync", "start": "2027-01-11T09:30:00Z", "end": "2027-01-11T10:30:00Z",
          "all_day": False, "owner_name": "User B"}
    out = await make(lambda r: httpx.Response(201, json=ev)).create_event("Design sync", "2027-01-11T15:00",
                                                                           "2027-01-11T16:00", tz="IST")
    assert out.startswith("BOOKED") and "[abc]" in out and "3:00 PM–4:00 PM IST" in out


async def test_list_events_window_and_format():
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        return httpx.Response(200, json=[{"id": "x1", "title": "Arch review", "start": "2027-01-11T09:00:00Z",
                                          "end": "2027-01-11T10:00:00Z", "all_day": False, "owner_name": "User A"}])

    out = await make(handler).list_events("2027-01-11")
    assert seen == {"start": "2027-01-11T00:00", "end": "2027-01-12T00:00", "tz": "Asia/Kolkata"}
    assert "[x1]" in out and "2:30 PM–3:30 PM IST" in out and "owner: User A" in out


async def test_update_sends_only_changed_fields_with_tz():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        seen["path"] = req.url.path
        return httpx.Response(409, json=CONFLICT)

    out = await make(handler).update_event("e9", start="2027-01-11T14:00")
    assert seen["path"] == "/events/e9"
    assert seen["body"] == {"start": "2027-01-11T14:00", "timezone": "Asia/Kolkata"}
    assert out.startswith("CONFLICT") and "update_event" in out


async def test_delete_and_not_found():
    assert (await make(lambda r: httpx.Response(204)).delete_event("e1")).startswith("DELETED")
    out = await make(lambda r: httpx.Response(404, json={"error": "not_found"})).delete_event("nope")
    assert "not found" in out.lower() and "list_events" in out


async def test_missing_key_is_clear_error():
    out = await CalendarClient(BASE, "", "Asia/Kolkata").create_event("x", "2027-01-11T10:00")
    assert "CALENDAR_API_KEY" in out


async def test_bad_key_and_reauth_messages():
    out = await make(lambda r: httpx.Response(401, json={"error": "unauthorized"})).list_events("2027-01-11")
    assert "API key is invalid" in out
    out = await make(lambda r: httpx.Response(401, json={"error": "google_reauth_required"})).list_events("2027-01-11")
    assert "sign in again" in out


async def test_current_context_has_dates():
    out = await make(lambda r: httpx.Response(200, json={"name": "User A", "email": "a@gmail.com"})).current_context()
    assert "User A" in out and "Today:" in out and "Tomorrow:" in out and "IST" in out


@pytest.mark.parametrize("bad", ["11-01-2027", "tomorrow"])
async def test_list_rejects_bad_dates(bad):
    assert "YYYY-MM-DD" in await make(lambda r: httpx.Response(200, json=[])).list_events(bad)
