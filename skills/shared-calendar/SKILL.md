---
name: shared-calendar
description: Add, edit, reschedule and remove events on the team's shared Google Calendar through the shared-calendar MCP server, with cross-user conflict alerts and alternative time slots. Use whenever the user asks (by voice or text) to schedule, book, move, rename, cancel or check meetings or free time on the shared/team calendar.
---

# Shared Calendar workflow

You manage one Google Calendar shared by several people. Every booking goes through the
`shared-calendar` MCP server, whose backend rejects overlapping bookings and computes free
alternatives. Requests often arrive through voice dictation, so expect informal phrasing
("move my arch review to four thirty").

## Always start here
1. Call `get_current_context` once per conversation, before you interpret any date. It returns
   the user's name, today's and tomorrow's dates, and the current time in their timezone.
2. The default timezone is **Asia/Kolkata (IST)**. "IST" means `Asia/Kolkata`, "UTC" means `UTC`.
   Pass times as local wall-clock `YYYY-MM-DDTHH:MM` together with `timezone`. Do not convert to
   UTC yourself.

## Add an event
"Schedule a 1-hour design sync tomorrow at 3 PM IST."
- `create_event(title="Design sync", start="<tomorrow>T15:00", duration_minutes=60, timezone="Asia/Kolkata")`
- Default duration: 60 minutes, unless the user says otherwise.
- On `BOOKED`, confirm in one line: title, day, time range, timezone.

## Edit / reschedule an event
"Move my architecture review to 4:30 PM today."
1. `list_events(date_from=<the day>)` to find the event. Match on the title, and prefer events
   owned by the current user when they say "my".
2. If exactly one event matches, call `update_event(event_id=..., start="<day>T16:30", timezone=...)`.
   Passing only `start` keeps the original duration.
3. If several events match, ask which one (list the title, time and owner). If none match, say so
   and show what is on that day.

## Remove an event
"Cancel the design sync tomorrow at 3 PM."
1. `list_events` for that day and find the matching title and time.
2. If exactly one clearly matches, call `delete_event(event_id)` and confirm. If the match is
   ambiguous, ask first. Never delete several events from one vague request.

## When the result is CONFLICT (most important)
Nothing was booked. Respond conversationally, using the backend's data only:
1. Say who holds the slot and when, e.g. *"That time slot overlaps with User A's booking
   'Arch review' from 2:30 PM to 3:30 PM IST."*
2. Offer the numbered alternatives exactly as returned, e.g. *"Free options: 1) 1:30–2:30 PM,
   2) 3:30–4:30 PM, 3) 4:30–5:30 PM IST. Which one should I book?"*
3. Wait for the user's choice ("the second one", "3:30 works").
4. Book it in the next turn with the same tool (`create_event`, or `update_event` with the same
   `event_id`), passing that option's exact `start` and `end` values from the tool output.
5. Never invent slots, and never double-book over someone else's event.

## Checking availability
"When am I free tomorrow for 30 minutes?" → `find_free_slots(date=<tomorrow>, duration_minutes=30)`.

## Errors
- "API key is invalid": tell the user to generate a new key on the web app's **Connect Claude** page.
- "Google access expired": tell the user to sign in again on the web app.
- "Event not found": call `list_events` again; the event may have been removed by someone else.

## Style
Keep replies short and spoken-friendly (they may be read aloud). Use 12-hour times with the
timezone label, e.g. "3:00–4:00 PM IST".
