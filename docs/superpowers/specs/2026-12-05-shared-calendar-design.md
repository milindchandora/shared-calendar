# Shared Google Calendar with Conflict Detection + MCP — Design

Date: 2026-12-05 · Deadline: ~15 hours from start

## 1. Intent

A take-home assessment for an internship. Two Google accounts (User A, User B) share one Google Calendar. They book events from three places: a custom web app on Vercel, calendar.google.com, and voice/text commands in Claude Desktop through our MCP server. Every booking goes through a backend that rejects overlaps, says who holds the clashing slot, and suggests free alternatives. All three surfaces must show the same state, which a split-screen video demonstrates.

Success = every rubric item demoable in the video, solid tests for the conflict logic, and no secrets in Git.

## 2. Goals / Non-goals / Anti-goals

**Goals**
- FastAPI backend: `GET/POST/PATCH/DELETE /events` synced with the Google Calendar API, plus metadata and conflict logs in MongoDB Atlas.
- Timezone-aware conflict engine (back-to-back ≠ conflict), with ≥2 alternative slots on the same day inside working hours.
- Next.js frontend on Vercel: Google Sign-In, week/day view colored by user, create/edit/delete modals, conflict banner with clickable suggestions, auto-refresh every 5 s plus a Refresh button.
- Python MCP server + SKILL.md for Claude Desktop: add, edit, delete, list, find free slots, with conversational conflict handling.
- README, AI Code Evaluation & Testing Report, and support material for the video.

**Non-goals**
- Recurring-event editing (recurring events are expanded and *read* for conflicts, never edited).
- Google push-notification webhooks (polling is enough and is explicitly allowed).
- Gemini integration (Claude Desktop is the chosen host).

**Anti-goals (a failure even if the rest works)**
- Any AI chat, assistant box or natural-language input in the frontend.
- Hardcoded secrets or committed `.env` files.
- A backend host that cold-starts during the demo (no Render free tier).

## 3. Constraints
- Free tiers only: Railway (backend, always on), Vercel (frontend), MongoDB Atlas M0.
- The GCP OAuth app stays in "Testing" mode with both Gmail accounts added as test users.
- About 15 hours in total, including setup, video and report.

## 4. Approaches considered

| Option | Trade-off | Decision |
|---|---|---|
| A. All-Node Next.js on Vercel (API + UI + MCP in one) | Fastest, one deploy; but not the stack the reviewers "strongly prefer" | Rejected |
| **B. FastAPI on Railway + Next.js on Vercel** | Matches the preferred stack; costs two deploys and CORS | **Chosen by user** |
| C. FastAPI as Vercel Python functions | One platform, but slow Python cold starts and a fiddly setup | Rejected |

## 5. Architecture

```
 Claude Desktop ──stdio──► mcp_server (Python, local)
   (voice: Win+H)              │  HTTPS + Bearer <user API key>
                               ▼
 Next.js (Vercel) ──HTTPS + Bearer <backend JWT>──► FastAPI (Railway) ──► Google Calendar API
                                                        │                 (acts as the requesting user
                                                        ▼                  via that user's refresh token)
                                                   MongoDB Atlas
                                       users · event_meta · conflict_logs
```

### 5.1 Identity & auth (my call)
1. The frontend uses Auth.js (NextAuth v5) with the Google provider and scopes `openid email profile https://www.googleapis.com/auth/calendar.events`, plus `access_type=offline` and `prompt=consent` so a refresh token is issued.
2. On sign-in, the NextAuth `jwt` callback calls the backend `POST /auth/google` with the Google **ID token** and the **refresh token**. The backend verifies the ID token with `google-auth`, upserts the user (email, name, picture, assigned color, refresh token encrypted with Fernet), and returns a **backend JWT** (HS256, 7 days) that is stored in the NextAuth session.
3. Each user has a personal **MCP API key** (random 32 bytes; only its SHA-256 hash is stored). The frontend has a "Connect Claude" page that shows the key once and lets the user regenerate it, along with a ready-to-paste `claude_desktop_config.json` snippet.
4. The backend accepts either `Authorization: Bearer <JWT>` or `Bearer <api key>` (keys carry the prefix `sk_cal_`). Both resolve to a user.
5. **All Google writes run as the requesting user**, using their refresh token. Google then records the real creator, so attribution is right in calendar.google.com too.

### 5.2 Ownership attribution
The owner of an event is its Google `creator.email`, which works even for events made directly in calendar.google.com. The `users` collection maps email → display name and color. Unknown emails show as their email address in grey.

### 5.3 Data model (MongoDB)
- `users`: `_id, email, name, picture, color, refresh_token_enc, api_key_hash, created_at`
- `event_meta`: `google_event_id, created_by, created_via ('web'|'mcp'|'external'), created_at, updated_at, updated_by, deleted_at?`
- `conflict_logs`: `requested_by, via, requested_start/end, tz, conflicting_events[{id,title,owner,start,end}], suggestions[], resolution ('rejected'|'rebooked'|'forced'), created_at`

### 5.4 API
| Method | Path | Notes |
|---|---|---|
| POST | `/auth/google` | ID token + refresh token → backend JWT |
| GET | `/me` | current user + color |
| POST | `/me/api-key` | (re)generate MCP key, returned once |
| GET | `/users` | for the legend and colors |
| GET | `/events?start=&end=&tz=` | events from Google, merged with metadata and owner |
| POST | `/events` | `{title, start, end, timezone, description?}` → 201, or **409** with conflict payload |
| PATCH | `/events/{id}` | partial update; the conflict check excludes the event itself |
| DELETE | `/events/{id}` | 204 |
| POST | `/events/check` | dry-run conflict check (used for live warnings in the form) |
| GET | `/slots?date=&duration_minutes=&tz=` | free slots for a day |
| GET | `/health` | for uptime and warmth |

409 body:
```json
{ "error": "conflict",
  "message": "Overlaps with Milind A's 'Arch review' 14:30–15:30 IST",
  "conflicts": [{ "id","title","owner_email","owner_name","start","end" }],
  "suggestions": [{ "start","end" }, ...],
  "timezone": "Asia/Kolkata" }
```

### 5.5 Conflict engine (pure functions, fully unit-tested)
- Every datetime is normalized to an aware UTC value. Input without an offset is read in the request's `timezone` (an IANA name; aliases like `IST` → `Asia/Kolkata` and `UTC` are accepted).
- Two events overlap iff `a.start < b.end and b.start < a.end`. Strict inequality means back-to-back events are not conflicts.
- Candidates come **live from Google** (`events.list`, `singleEvents=true`) across the requested window ±1 day, so events made externally are counted. On PATCH the event itself is excluded. Cancelled events are ignored. **All-day events do not block** (documented; my call).
- `end <= start` → 422.
- A per-process `asyncio.Lock` serializes "check then write", which closes the race between two near-simultaneous bookings on one instance. It's noted in the report as a known limit beyond a single instance.

### 5.6 Slot suggestions
- Working hours are **09:00–18:00 in the requester's timezone** (env-configurable), on the same calendar day as the requested start.
- Busy intervals are merged and cut to working hours. Candidate starts step every **30 minutes** and keep the requested duration. A candidate must not overlap anything busy, must lie fully inside working hours, and must not be in the past.
- Candidates are ranked by distance from the requested start and the top **3** are returned (≥2 required). If fewer than 2 exist that day, return whatever exists and say so in `message`.

### 5.7 Frontend (Next.js 15 App Router, TypeScript, Tailwind, FullCalendar timeGrid)
- `/` → sign-in screen; after sign-in, the calendar.
- Week/day toggle, prev/next/today, Refresh button, a "last synced Xs ago" indicator, a legend of users and colors. Events are colored by owner and show the owner's initials.
- SWR polling every 5 s, plus a refetch on window focus and after every mutation.
- Clicking or dragging an empty slot opens the Create modal. Clicking an event opens Edit/Delete. Fields: Title, Start, End, Time Zone (select; defaults to the browser zone), Description.
- While the user fills the form, a debounced `POST /events/check` shows a **live red banner**: "Overlaps with **User A**'s *Arch review*, 2:30–3:30 PM IST", with suggestion chips. Clicking a chip fills the times; submitting still re-checks on the server.
- A `/connect` page shows the MCP key and the config snippet.
- **No chat, assistant, or free-text command UI anywhere.**

### 5.8 MCP server + Skill (Python, official `mcp` SDK, FastMCP, stdio)
- Runs locally for each user under Claude Desktop. Env: `CALENDAR_API_URL`, `CALENDAR_API_KEY` (set in that user's `claude_desktop_config.json`, never in Git).
- Tools:
  - `get_current_context()` → now in the user's timezone, the user's name and email (so "tomorrow" and "today" resolve correctly)
  - `list_events(date_from, date_to, timezone)`
  - `create_event(title, start, end, timezone, description?)`
  - `update_event(event_id, title?, start?, end?, timezone?, description?)`
  - `delete_event(event_id)`
  - `find_free_slots(date, duration_minutes, timezone)`
- A conflict is returned as a normal (non-error) tool result with `status: "conflict"`, a sentence naming the owner and the range, and numbered suggestions, so the model presents them and books the user's choice on the next turn.
- `skills/shared-calendar/SKILL.md` covers the workflow: always fetch the current context first; resolve "my X" through `list_events` before an edit or delete; confirm before deleting when the match is ambiguous; on a conflict, quote the owner, time and options and wait for the user's choice; default timezone IST.
- **Stretch goal** (only if time is left): run the same server over streamable HTTP at `/mcp` as a second Railway service, so a hosted MCP URL can also be submitted.

## 6. Repository layout
```
backend/      FastAPI app (app/{main,config,auth,db,deps}.py, app/routers/, app/services/{gcal,conflicts,slots}.py), tests/, Dockerfile/railway config
frontend/     Next.js app
mcp_server/   Python MCP server (pyproject, server.py, README)
skills/shared-calendar/SKILL.md
docs/         design, AI report, demo script
README.md     setup: GCP, shared calendar, env vars, deploy, Claude Desktop config
```

## 7. Testing
- pytest unit tests: overlap (including back-to-back and containment), IST/UTC normalization, exclusion of self on PATCH, all-day events ignored, slot generation (working-hours edges, past times, ranking, fewer-than-2 case), and the exact example from the brief (B wants 14:00–15:00 while A holds 14:30–15:30).
- API tests with a mocked Google client: 201, 409 payload shape, 422, auth rejection.
- Results go into the AI report.

## 8. Order of work (≈15 h)
1. Setup by the user (GCP, OAuth, test users, shared calendar, Atlas, Railway, Vercel) — run alongside the backend core.
2. Conflict and slot engine + tests.
3. Backend API + Google + Mongo, deployed to Railway.
4. Frontend, deployed to Vercel.
5. MCP server + SKILL.md, wired into Claude Desktop for both users.
6. End-to-end two-user run, README, AI report, demo script → the user records the video.

## 9. Left to the builder
Exact component structure, styling details, library minor versions, and wording of messages.

## 10. Needs the user (cannot be automated)
Creating the GCP project and OAuth client, the shared calendar and its ID, Atlas/Railway/Vercel accounts, installing Claude Desktop for both accounts (two Windows user profiles or two machines; or one machine, swapping the config and API key between takes), and recording the video.
