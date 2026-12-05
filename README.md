# Team Shared Calendar: Google Calendar sync, conflict detection and a Claude MCP skill

Two Google accounts share one Google Calendar and book time on it from three places:

1. **A custom web app** (Next.js on Vercel): week and day views color-coded by person, create/edit/delete forms, a live conflict warning, and one-click alternative slots.
2. **calendar.google.com**: edits made there appear in the web app within 5 seconds.
3. **Claude Desktop, by voice or text**: an MCP server plus a `SKILL.md` let each user add, move and cancel events in plain language, with conflict alerts and alternative slots. The web app itself has no AI chatbot.

Every create or edit goes through one **FastAPI backend** (on Railway). The backend checks the shared calendar for overlaps across all users, timezone-aware, says who holds the clashing slot, and suggests free slots inside working hours.

## Demo video

[![Watch the 6-minute demo on YouTube](docs/demo/thumbnail.png)](https://youtu.be/um9ljCa9yco)

**[Watch on YouTube](https://youtu.be/um9ljCa9yco)** (6 min, split screen: Claude Desktop on the left, Google Calendar top right, the web app bottom right). A copy is also in the repo: [`docs/demo/Shared-Calendar-Demo.mp4`](docs/demo/Shared-Calendar-Demo.mp4).

| Time | What happens |
|---|---|
| 0:06 | User A adds, edits and removes an event by voice in Claude Desktop |
| 2:10 | Switch to User B, a different Google account |
| 2:22 | Cross-user conflict: Claude names who holds the slot and offers free alternatives |
| 2:52 | User B books a suggested slot (back-to-back is allowed) |
| 3:35 | User B edits and removes an event by voice |
| 4:49 | Manual conflict detection in the web app, before saving |
| 5:50 | Drag-and-drop guard: a conflicting move snaps back |

| | URL |
|---|---|
| Web app (Vercel) | https://shared-calendar-tau.vercel.app |
| Backend API (Railway, HTTPS) | https://shared-calendar-production-3e9d641f.up.railway.app |
| Interactive API docs | https://shared-calendar-production-3e9d641f.up.railway.app/docs |
| Health check | https://shared-calendar-production-3e9d641f.up.railway.app/health |
| **Hosted MCP server** (Streamable HTTP) | https://easygoing-wonder-production-25bf98d6.up.railway.app/mcp |

---

## Architecture

```
 Claude Desktop ──stdio──► mcp_server/ (local)  ─┐
  (voice: Win+H)                                 │ HTTPS + Bearer sk_cal_<personal API key>
 Any MCP client ──HTTPS /mcp──► mcp_server/ on   │
  (claude.ai connector,         Railway (hosted) ─┤
   Claude Desktop via URL)                        ▼
 Next.js on Vercel ──HTTPS + Bearer <backend JWT>──► FastAPI on Railway ──► Google Calendar API v3
  (Auth.js Google sign-in)                              │                 (acts as the requesting user
                                                        ▼                  via their own refresh token)
                                                   MongoDB Atlas
                                       users · event_meta · conflict_logs
```

- **Google Calendar is the source of truth** for events. Conflict checks read it live, so events created directly in calendar.google.com are counted too.
- **MongoDB stores the metadata the brief asks for:** user identity and color, the encrypted Google refresh token, the hashed MCP API key, per-event `created_by` / `created_via` (`web` | `mcp` | `external`) and timestamps, and a **conflict log** of every rejected booking with its suggestions and whether the user re-booked one of them (`rejected` → `rebooked`).
- **Every write runs as the real user.** At sign-in the backend stores that user's Google refresh token (encrypted with Fernet) and calls Google *as them*, so ownership is correct both in this app and in Google Calendar.

## How conflicts are decided

| Rule | Behaviour |
|---|---|
| Overlap | `a.start < b.end and b.start < a.end`. **Back-to-back (14:00–15:00 then 15:00–16:00) is allowed.** |
| Timezones | Everything is compared as UTC instants. Times without an offset are read in the request's IANA zone (`IST` → `Asia/Kolkata`, `UTC`). |
| Edits | An event never conflicts with itself. Moving only the start keeps the duration. |
| All-day events | Never block (holidays, OOO markers). |
| Response | `409` with `message` (*"…overlaps with User A's booking "Arch review" from 2:30 PM to 3:30 PM IST."*), `conflicts[]` (title, owner, range) and `suggestions[]`. |
| Suggestions | Same day, same duration, **09:00–18:00 in the requester's timezone**, 30-minute grid, never in the past. Returns 3: the closest slot, then the closest slot on the *other* side of the requested time (so there's both an earlier and a later option), then the next closest. |
| Races | An `asyncio.Lock` serializes check-then-write inside the instance. |

Example from the brief: User A holds 2:30–3:30 PM. User B asks for 2:00–3:00 PM and gets a 409 naming User A, with **1:30–2:30 PM, 3:30–4:30 PM and 1:00–2:00 PM** offered.

## Repository layout

```
backend/            FastAPI app
  app/main.py         app, CORS, error handlers
  app/routers/        auth.py (Google sign-in → JWT, API keys), events.py (CRUD, /events/check, /slots)
  app/services/       conflicts.py, slots.py, timeutil.py (pure, unit-tested), gcal.py, events.py
  tests/              37 pytest tests (pure logic + API with fake Google + in-memory Mongo)
  Dockerfile, railway.json
frontend/           Next.js 15 + Tailwind + FullCalendar + SWR + Auth.js (no AI UI)
mcp_server/         MCP server, stdio + hosted Streamable HTTP: server.py, calendar_client.py, switch_user.py, Dockerfile, tests/
skills/shared-calendar/SKILL.md   workflow guide for Claude
plugin/.claude-plugin/plugin.json manifest to install the skill as a Claude plugin
docs/               AI_REPORT.md, DEMO_SCRIPT.md, design spec and plan
```

## API

All endpoints except `/health` and `/auth/google` need `Authorization: Bearer <JWT or sk_cal_ key>`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/auth/google` | Verify a Google ID token, store the user and refresh token, return a backend JWT |
| `GET` | `/me`, `/users` | Current user and all users (name, color) |
| `POST` | `/me/api-key` | Create or rotate the personal MCP key (shown once, stored as SHA-256) |
| `GET` | `/events?start=&end=&tz=` | Events from Google plus owner, color and `created_via` |
| `POST` | `/events` | Create → `201`, or `409` conflict payload |
| `PATCH` | `/events/{id}` | Partial update → `200`, or `409` |
| `DELETE` | `/events/{id}` | `204` |
| `POST` | `/events/check` | Dry-run conflict check (powers the live warning in the form) |
| `GET` | `/slots?date=&duration_minutes=&tz=` | Free slots that day |

---

## Setup from scratch

### 1. Google Cloud (free, no billing account)
1. Create a project and **enable the Google Calendar API**.
2. **OAuth consent screen**: External, Testing mode. Add **both Gmail accounts as test users**. Scopes: `openid`, `email`, `profile`, `https://www.googleapis.com/auth/calendar.events`.
3. **Create an OAuth client** of type *Web application*:
   - JavaScript origins: `http://localhost:3000`, `https://<your-app>.vercel.app`
   - Redirect URIs: `http://localhost:3000/api/auth/callback/google`, `https://<your-app>.vercel.app/api/auth/callback/google`

### 2. Shared calendar
User A: calendar.google.com → *Other calendars* → **+** → *Create new calendar* (time zone IST) → *Settings and sharing* → share with User B using **"Make changes to events"** → copy the **Calendar ID** from *Integrate calendar*. User B accepts the invite.

### 3. MongoDB Atlas
Create a free M0 cluster, a database user with `readWrite`, and a network-access entry for `0.0.0.0/0` (Railway's outbound IPs aren't fixed). Copy the `mongodb+srv://` URI.

### 4. Backend
```bash
cd backend
python -m venv .venv && .venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # fill in the values below
pytest                                                # 37 tests
uvicorn app.main:app --reload --port 8000
```

| Variable | Value |
|---|---|
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | OAuth web client |
| `GOOGLE_CALENDAR_ID` | `…@group.calendar.google.com` |
| `MONGODB_URI`, `MONGODB_DB` | Atlas URI, `shared_calendar` |
| `JWT_SECRET` | `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `FERNET_KEY` | `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"` |
| `FRONTEND_ORIGIN` | comma-separated, e.g. `https://<app>.vercel.app,http://localhost:3000` |
| `WORK_START_HOUR`, `WORK_END_HOUR`, `DEFAULT_TZ` | `9`, `18`, `Asia/Kolkata` |

**Deploy on Railway:** create a project from the GitHub repo, set **Root Directory** to `/backend` and **Railway Config File** to `/backend/railway.json` (Docker build, `/health` health check, always on, so there are no cold starts). Paste the variables in the Raw Editor, then *Generate Domain*.

### 5. Frontend
```bash
cd frontend
npm install
cp .env.example .env.local     # AUTH_SECRET, AUTH_GOOGLE_ID, AUTH_GOOGLE_SECRET, NEXT_PUBLIC_API_URL
npm run dev                    # http://localhost:3000
```
**Deploy on Vercel:** import the repo with **Root Directory `frontend`**. Add the three `AUTH_*` variables as *Secret* and `NEXT_PUBLIC_API_URL` as *Config* (public-prefixed variables can't be secret). Then add the Vercel URL to the Google OAuth client and to the backend's `FRONTEND_ORIGIN`.

### 6. Claude Desktop (MCP server + skill)
```bash
cd mcp_server
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
pytest                         # 10 tests
```
1. Sign in to the web app and open **Connect Claude** (`/connect`) → **Generate key**.
2. Claude Desktop → *Settings → Developer → Edit Config*:
   ```json
   {
     "mcpServers": {
       "shared-calendar": {
         "command": "C:\\path\\to\\repo\\mcp_server\\.venv\\Scripts\\python.exe",
         "args": ["C:\\path\\to\\repo\\mcp_server\\server.py"],
         "env": {
           "CALENDAR_API_URL": "https://shared-calendar-production-3e9d641f.up.railway.app",
           "CALENDAR_API_KEY": "sk_cal_…",
           "DEFAULT_TZ": "Asia/Kolkata"
         }
       }
     }
   }
   ```
   Fully quit and reopen Claude Desktop. *Settings → Developer* should show `shared-calendar` **running**.
3. **Skill:** zip `plugin/.claude-plugin/plugin.json` together with `skills/shared-calendar/SKILL.md` (keeping those paths) and use *Plugins → Add → Upload plugin*. On builds that have *Customize → Skills → Upload a skill*, upload a zip of the `shared-calendar/` folder instead.
4. **Two users on one PC:** put both keys in `mcp_server/.env.users` (git-ignored: `USER_A_KEY=…`, `USER_B_KEY=…`), then run `python switch_user.py A` or `B` and restart Claude Desktop.

**Hosted option (no local Python needed):** the same server runs at **`https://easygoing-wonder-production-25bf98d6.up.railway.app/mcp`** (Railway service with Root Directory `/mcp_server`, Config File `/mcp_server/railway.json`, variables `CALENDAR_API_URL` and `DEFAULT_TZ`; no key is stored on the server). Every request authenticates as its caller:
- `Authorization: Bearer sk_cal_…`, for clients that can send headers, e.g. Claude Desktop through `npx mcp-remote https://easygoing-wonder-production-25bf98d6.up.railway.app/mcp --header "Authorization: Bearer sk_cal_…"`
- `https://easygoing-wonder-production-25bf98d6.up.railway.app/mcp?key=sk_cal_…`, for clients that can't send headers, e.g. a claude.ai **custom connector** (Settings → Connectors → Add custom connector). The key acts as a password in the URL, so keep that URL private.

Set `MCP_ALLOWED_HOSTS` to the service's domain to turn on the SDK's DNS-rebinding Host check.

**MCP tools:** `get_current_context`, `list_events`, `create_event`, `update_event`, `delete_event`, `find_free_slots`. A conflict is returned as a normal tool result (`CONFLICT: … 1. … 2. …`), so Claude explains it and books the user's chosen option on the next turn.

Voice examples (Windows Voice Typing **Win+H**, or the Claude app's mic):
- *"Schedule a 1-hour design sync tomorrow at 3 PM IST."*
- *"Move my architecture review to 4:30 PM today."*
- *"Cancel the design sync tomorrow at 3 PM."*

---

## Reviewer access
- **Video:** the split-screen walkthrough shows both Google accounts working across Claude, calendar.google.com and the Vercel app.
- **Live app:** the Google OAuth app is in *Testing* mode, so only listed test users can sign in. To try it, send a Gmail address to be added as a test user. No passwords are ever shared.
- **API:** `/health` and `/docs` are public. Every data endpoint returns `401` without credentials.

## Security
- No secrets in Git: `.env*` files are ignored, and only `.env.example` templates are committed. Production secrets live in Railway and Vercel environment settings.
- Google refresh tokens are encrypted at rest (Fernet). MCP API keys are stored only as SHA-256 hashes and shown once.
- Google ID tokens are verified (signature, audience, expiry). The backend issues its own short-lived JWTs (7 days).
- CORS is limited to the configured frontend origins.

## Tests
`backend`: 37 tests. `mcp_server`: 17 tests (including a JSON-RPC round trip over the hosted `/mcp` transport). Results and the bugs found while building are in [docs/AI_REPORT.md](docs/AI_REPORT.md).

## Known limitations
- The write lock is per process. Running several backend instances would need a distributed lock, such as a Mongo lease or Redis.
- Recurring events are expanded and *read* for conflicts, but editing a whole series isn't supported.
- The web app polls every 5 seconds instead of using Google push notifications, which need a verified webhook domain.
