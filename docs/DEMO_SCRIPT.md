# Split-screen demo script (target: 4 minutes)

## Screen layout (required by the brief)
```
+----------------------------------+----------------------------------+
|                                  | TOP-RIGHT: calendar.google.com   |
| LEFT: Claude Desktop chat        | (Team Shared calendar, Day view: |
|                                  |  tomorrow)                       |
| Voice: press Win+H, speak,       +----------------------------------+
| press Enter                      | BOTTOM-RIGHT: Vercel app         |
|                                  | shared-calendar-tau.vercel.app   |
|                                  | (Day view: tomorrow)             |
+----------------------------------+----------------------------------+
```
**Window setup:** click Claude, press **Win+←**. Click the Google Calendar window and drag its title bar into the **top-right corner** of the screen. Drag the Vercel window into the **bottom-right corner**. In both browser windows, switch to **Day** view and go to **tomorrow** so events are large and readable. Zoom the browsers to about 80% if needed (Ctrl + minus).

**Recorder:** OBS Studio (free) with a *Display Capture* source plus your mic, or Clipchamp → *Record screen*. Windows Game Bar records only one window, so don't use it.

## Preparation (before you hit record)
1. Delete old test events for tomorrow (in the Vercel app or Google Calendar) so the screen is clean.
2. **As User A on Vercel:** create **"Architecture review", tomorrow 2:30–3:30 PM**. This is the slot User B will clash with.
3. Claude Desktop is set to **User A**: run `mcp_server\.venv\Scripts\python mcp_server\switch_user.py A` and restart Claude. Start a **new chat**, and say "Who am I on the shared calendar?" once off-camera so the tools are already allowed.
4. Have a second browser window signed in as **User B** on the Vercel app, ready for part 4.

## Script

### 0:00 – 0:20 · Intro
> "This is a shared Google Calendar for two users. On the left is Claude Desktop with my MCP server and skill. Top right is the real Google Calendar, bottom right is my own web app on Vercel. The web app has no AI chatbot; all the AI happens in Claude. I'm signed in as User A."

### 0:20 – 0:55 · User A ADDS by voice
**Win+H** → *"Schedule a one-hour design sync tomorrow at 11 AM IST."* → Enter
> "Claude books it through my backend, and it appears in Google Calendar and in my app within a few seconds, colored for User A, with a 'via Claude' tag."

### 0:55 – 1:25 · User A EDITS by voice
**Win+H** → *"Move my design sync to 12 PM tomorrow."* → Enter
> "It looked up the event by name, moved it and kept the one-hour duration. Both calendars update."

### 1:25 – 1:50 · User A REMOVES by voice
**Win+H** → *"Cancel the design sync tomorrow."* → Enter
> "Deleted, and it's gone from both views."

### 1:50 – 2:50 · Switch to User B → cross-user CONFLICT by voice (the key moment)
*(Cut the recording, run `switch_user.py B`, restart Claude, open a new chat, resume recording.)*
> "Now I'm User B, a different Google account."

**Win+H** → *"Schedule a one-hour client call tomorrow at 2 PM IST."* → Enter
> "The backend rejects it: it overlaps User A's Architecture review from 2:30 to 3:30 PM IST. Claude shows the free alternatives my API computed, one before and one after."

**Win+H** → *"Book the 3:30 one."* (or *"the second option"*) → Enter
> "Booked as User B at 3:30, in User B's color, right after User A's meeting. Back-to-back is allowed."

Optional, if time allows: *"Move my client call to 5 PM"*, then *"Cancel my client call"*, to show User B can also edit and remove.

### 2:50 – 3:40 · MANUAL conflict detection in the Vercel UI (bottom right, as User B)
1. Drag-select **tomorrow 2:00–3:00 PM** → title *"Budget review"*.
2. Before saving, the **red ⚠ Time conflict** box appears: *"Booked by User A: Architecture review, 2:30–3:30 PM IST"*, with green alternative buttons.
> "The web form checks conflicts live, before saving, and names who holds the slot."
3. Click a green alternative → **Create event**. It appears in Google Calendar (top right) too.
4. Drag that event onto User A's meeting → it **snaps back** and the conflict editor opens.

### 3:40 – 4:00 · Wrap-up
> "Everything goes through one FastAPI backend on Railway. It checks Google Calendar live across all users, timezone-aware, treats back-to-back as fine, and stores who did what plus a conflict log in MongoDB. 54 automated tests cover the conflict and slot logic, and the same MCP server is also hosted over HTTPS. Thanks!"

## Checklist the video must show (from the brief)
- [ ] Both Google accounts add, edit and remove (voice in Claude and/or the Vercel UI)
- [ ] A cross-user conflict triggered and resolved with an AI-suggested slot
- [ ] Google Calendar (top right) and the Vercel app (bottom right) both update on every change
- [ ] Manual conflict detection in the Vercel UI
- [ ] Length 3–5 minutes, narrated
