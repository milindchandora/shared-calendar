# Shared Google Calendar + Conflict Engine + MCP — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A FastAPI backend (Railway) syncing a shared Google Calendar with conflict detection and slot suggestions, a Next.js UI (Vercel), and a Python MCP server + SKILL.md for Claude Desktop.

**Architecture:** The backend is the only component that talks to Google and Mongo. The frontend authenticates with Auth.js Google and swaps the ID and refresh tokens for a backend JWT. The MCP server calls the backend with a per-user API key. Conflict and slot logic are pure functions in `backend/app/services/conflicts.py` and `slots.py`.

**Tech Stack:** Python 3.12 (Docker on Railway; local 3.14 is fine), FastAPI, pydantic v2, motor, google-api-python-client, google-auth, cryptography (Fernet), PyJWT, pytest + httpx; Next.js 15, TypeScript, Tailwind, next-auth v5, SWR, @fullcalendar/react + timegrid + interaction; `mcp` Python SDK (FastMCP), httpx.

**Spec:** `docs/superpowers/specs/2026-12-05-shared-calendar-design.md`

## Global Constraints
- Overlap iff `a.start < b.end and b.start < a.end` (back-to-back is NOT a conflict).
- Working hours 09:00–18:00 in the requester's tz (env `WORK_START_HOUR=9`, `WORK_END_HOUR=18`); slot step 30 min; return top 3 nearest to the requested start; never in the past.
- Default timezone `Asia/Kolkata`; alias `IST`→`Asia/Kolkata`, `UTC`→`UTC`.
- All-day events never block.
- No secrets in Git: `.env*` gitignored; `.env.example` files list every variable name.
- No AI chat or natural-language input anywhere in the frontend.
- API keys are prefixed `sk_cal_`; only their SHA-256 hash is stored.
- Manual steps (marked **USER**) stop and ask the user, with click-by-click instructions.

## Review Focus
1. Naive datetimes from Claude (no offset), e.g. "2026-12-06T15:00" with tz IST → must be read as IST, not UTC. Test in Task 2.
2. PATCH that only changes the title of an event in a busy slot → must not conflict with itself. Test in Task 2 (exclude_id) and Task 4.
3. An expired or revoked refresh token for one user → a clear 401 "re-sign in", not a 500. Test in Task 4.
4. A requested slot late in the day (17:30–18:30) → the suggestions still fit inside 09–18 and none are in the past. Test in Task 3.
5. Events created directly in calendar.google.com (no metadata) → shown with the owner taken from `creator.email`. Test in Task 4.

---

### Task 0 (USER): Accounts & keys — run alongside Tasks 1–3
Instructions are given to the user in chat; the values go into `backend/.env` (local) and later into the Railway/Vercel dashboards.
- [ ] GCP project → enable Calendar API → OAuth consent screen (External, Testing, both Gmail accounts as test users, scopes `openid email profile calendar.events`) → OAuth Client ID (Web) → `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`
- [ ] User A creates a calendar "Team Shared", shares it with B ("Make changes to events") → `GOOGLE_CALENDAR_ID`
- [ ] MongoDB Atlas M0 → DB user + network 0.0.0.0/0 → `MONGODB_URI`
- [ ] GitHub repo (empty) → URL

### Task 1: Repo + backend scaffold
**Files:** `.gitignore`, `README.md` (stub), `backend/{requirements.txt,requirements-dev.txt,Dockerfile,.env.example}`, `backend/app/{__init__,main,config}.py`, `backend/tests/test_health.py`
**Produces:** `app.config.Settings` (pydantic-settings) fields: `google_client_id, google_client_secret, google_calendar_id, mongodb_uri, mongodb_db="shared_calendar", jwt_secret, fernet_key, frontend_origin, work_start_hour=9, work_end_hour=18, default_tz="Asia/Kolkata"`; `get_settings()` cached. `app.main.app` with CORS for `frontend_origin`, `GET /health → {"status":"ok"}`.
- [ ] `git init`, gitignore (`.env*` except `.env.example`, `node_modules`, `.venv`, `__pycache__`, `.next`)
- [ ] Test: `GET /health` returns 200 `{"status":"ok"}` → run → fail → implement → pass
- [ ] Commit `chore: scaffold backend`

### Task 2: Time normalization + conflict detection (pure)
**Files:** `backend/app/services/timeutil.py`, `backend/app/services/conflicts.py`, `backend/tests/test_conflicts.py`
**Produces:**
- `resolve_tz(name: str|None) -> ZoneInfo` (aliases; unknown → `ValueError`)
- `to_utc(value: datetime|str, tz: str|None) -> datetime` (naive is read in tz; aware is converted)
- `@dataclass Interval(id: str, title: str, start: datetime, end: datetime, owner_email: str|None, owner_name: str|None)`
- `overlaps(a_start, a_end, b_start, b_end) -> bool`
- `find_conflicts(start, end, existing: list[Interval], exclude_id: str|None=None) -> list[Interval]`
- [ ] Tests: `test_back_to_back_not_conflict` (14–15 vs 15–16 → []); `test_brief_example` (B 14:00–15:00 IST vs A 14:30–15:30 IST → 1 conflict, owner A); `test_containment`; `test_ist_vs_utc` (09:00 UTC event vs 14:30–15:30 IST request → conflict); `test_naive_string_uses_tz` (`to_utc("2026-12-06T15:00","IST") == 09:30Z`); `test_exclude_self`; `test_unknown_tz_raises`
- [ ] Run → fail → implement → pass → commit `feat: conflict engine`

### Task 3: Slot suggestions (pure)
**Files:** `backend/app/services/slots.py`, `backend/tests/test_slots.py`
**Consumes:** Task 2. **Produces:** `suggest_slots(requested_start: datetime, duration: timedelta, busy: list[Interval], tz: str, now: datetime, work_start: int=9, work_end: int=18, step_min: int=30, limit: int=3) -> list[tuple[datetime, datetime]]` (UTC, sorted by |start − requested_start|); `free_slots(day: date, duration, busy, tz, now, ...)` → all candidates in chronological order.
- [ ] Tests: `test_brief_example_gives_two_plus` (A busy 14:30–15:30 → ≥2 results, none overlapping A, all inside 09–18 IST); `test_nearest_first` (first result is 13:30–14:30 or 15:30–16:30); `test_late_day_stays_in_hours` (request 17:30, 1h → every end ≤ 18:00); `test_excludes_past` (now = 12:00 → no start < 12:00); `test_full_day_returns_empty`; `test_merges_overlapping_busy`
- [ ] Run → fail → implement → pass → commit `feat: slot suggestions`

### Task 4: Persistence, auth, Google client, API routes
**Files:** `backend/app/db.py`, `backend/app/security.py`, `backend/app/deps.py`, `backend/app/services/gcal.py`, `backend/app/services/events.py`, `backend/app/routers/{auth,events,users}.py`, `backend/app/schemas.py`, `backend/tests/{conftest,test_api}.py`
**Consumes:** Tasks 1–3.
**Produces (HTTP contract used by Tasks 5–7, see spec §5.4):**
- `POST /auth/google {id_token, refresh_token?}` → `{token, user}`; `GET /me`; `POST /me/api-key` → `{api_key}`; `GET /users`
- `GET /events?start&end&tz` → `[{id,title,description,start,end,timezone,owner_email,owner_name,owner_color,created_via,html_link}]`
- `POST /events`, `PATCH /events/{id}` body `{title,start,end,timezone,description?}` (PATCH partial) → event, or 409 `{error:"conflict",message,conflicts[],suggestions[{start,end}],timezone}`; `DELETE /events/{id}` → 204; `POST /events/check` → `{conflict: bool, ...same fields}`; `GET /slots?date&duration_minutes&tz` → `{slots:[{start,end}]}`
- Internal: `GCalClient` protocol with `list(time_min, time_max) -> list[dict]`, `insert(body)`, `patch(id, body)`, `delete(id)`, built per user from their decrypted refresh token; `get_gcal_for(user)` is a FastAPI dependency that tests override with a fake in memory.
- [ ] Tests (fake GCal + `mongomock-motor`): create 201; overlapping create → 409 with `owner_name` and ≥2 suggestions, plus a conflict_log written; PATCH title only → 200; DELETE 204; missing auth → 401; `sk_cal_` key auth works; external event without metadata → owner from `creator.email`; a Google `RefreshError` → 401 `{"error":"google_reauth_required"}`; `end <= start` → 422
- [ ] Implement: JWT HS256 7d; Fernet for refresh tokens; user color picked from a fixed palette by order of signup; `asyncio.Lock` around check+write; GCal calls via `asyncio.to_thread`
- [ ] Run all tests → pass → commit `feat: events API`

### Task 5 (USER + me): Deploy backend to Railway
- [ ] **USER:** push to GitHub, create a Railway project from the repo (root dir `backend`), paste the env vars, generate a domain → give me the URL
- [ ] Verify `curl https://<railway>/health` → `{"status":"ok"}`; commit any config fixes

### Task 6: Frontend
**Files:** `frontend/` (create-next-app TS + Tailwind + App Router), `frontend/auth.ts`, `frontend/app/api/auth/[...nextauth]/route.ts`, `frontend/lib/api.ts`, `frontend/app/page.tsx`, `frontend/components/{CalendarView,EventModal,ConflictBanner,Legend,TopBar}.tsx`, `frontend/app/connect/page.tsx`, `frontend/.env.example`
**Consumes:** Task 4 HTTP contract.
- [ ] Auth.js Google with the scopes from the spec plus `access_type=offline, prompt=consent`; the `jwt` callback calls `POST /auth/google` once and stores `backendToken` and `user` in the session
- [ ] `lib/api.ts`: typed `listEvents, createEvent, updateEvent, deleteEvent, checkEvent, getUsers, regenerateKey`; a 409 is returned as `{conflict}` and never thrown
- [ ] Calendar: FullCalendar `timeGridWeek`/`timeGridDay`, events colored by `owner_color` with initials; SWR `refreshInterval: 5000`, `revalidateOnFocus`; Refresh button + "synced Xs ago"
- [ ] EventModal: Title, Start, End, Time Zone select (IANA, default browser tz), Description; debounced (400 ms) `checkEvent` → ConflictBanner "Overlaps with **{owner}**'s *{title}*, {range} {tz}" + suggestion chips that fill start/end; Delete with confirm
- [ ] `/connect`: generate the key and show the `claude_desktop_config.json` snippet with the key filled in
- [ ] `npm run build` passes and `npm run lint` is clean; grep confirms no "chat"/"assistant"/"prompt" UI → commit `feat: frontend`
- [ ] **USER:** import the repo into Vercel (root `frontend`), set env, add the Vercel URL to the GCP OAuth redirect URIs and to Railway `FRONTEND_ORIGIN`

### Task 7: MCP server + Skill
**Files:** `mcp_server/{pyproject.toml,server.py,README.md}`, `mcp_server/tests/test_tools.py`, `skills/shared-calendar/SKILL.md`
**Consumes:** Task 4 HTTP contract. **Produces:** the tools listed in spec §5.8, with exactly those names.
- [ ] Tests (httpx `MockTransport`): `create_event` on a 409 returns text containing the owner name, the range and "1." / "2." options (no exception); `get_current_context` returns an ISO now in the user's tz; a missing `CALENDAR_API_KEY` gives a clear error message
- [ ] Implement with FastMCP stdio; env `CALENDAR_API_URL`, `CALENDAR_API_KEY`, `DEFAULT_TZ`
- [ ] SKILL.md with the workflow from spec §5.8 + voice examples from the brief
- [ ] Commit `feat: mcp server + skill`
- [ ] **USER:** add it to Claude Desktop config for each account; upload the skill zip; test the three voice commands + a conflict

### Task 8: Docs, report, demo script
**Files:** `README.md`, `docs/AI_REPORT.md`, `docs/DEMO_SCRIPT.md`
- [ ] README: architecture, setup (GCP, calendar, Atlas, Railway, Vercel, Claude Desktop), env tables, live URLs, reviewer access
- [ ] AI_REPORT: tools used + how they were prompted, bugs found and fixed (timezone/naive datetime, self-conflict on PATCH, refresh token, race lock), and the pasted pytest output
- [ ] DEMO_SCRIPT: a 4-minute split-screen run order for both users
- [ ] Commit `docs: readme, ai report, demo script`
