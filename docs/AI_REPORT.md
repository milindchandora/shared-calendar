# AI Code Evaluation & Testing Report

## 1. AI coding assistant and how it was used

**Tool:** Claude Code (Claude Opus 5.5) running in the VS Code extension on Windows 10. It was used for design, implementation, tests, deployment debugging and documentation.

**How I prompted it:** in stages, not as one big "build everything" prompt.

1. **Requirements conversation first.** I gave it the assessment PDF and asked it to *"just chat for now, understand my needs, then build"*. It asked about the stack and offered three architectures (all-Node on Vercel, FastAPI on Railway + Next.js on Vercel, FastAPI on Vercel functions) with their trade-offs. I chose **FastAPI + Railway + Vercel** because the brief prefers FastAPI and Render's free tier has cold starts.
2. **Written design and plan before any code** (`docs/superpowers/specs/…-design.md`, `docs/superpowers/plans/…md`). These fixed the conflict rules (strict `<` overlap, 09:00–18:00 in the requester's timezone, 30-minute grid, all-day events non-blocking), the API contract, and the decision to call Google *as the requesting user* through stored refresh tokens.
3. **Test-first for the core logic.** The conflict engine and slot finder were written as pure functions, with tests written first, including the brief's exact example (B 14:00–15:00 vs A 14:30–15:30).
4. **Standing rules I gave the assistant:** *"whenever a key is required, ask me and tell me exactly how to get it"* and *"no mistakes allowed"*. In practice this meant it checked every step with a real command (tests, builds, `curl` against the live URLs, MongoDB queries) before calling it done, and it never had secrets typed into chat. Keys were pasted into git-ignored `.env` files, and the assistant validated them by length and format only.
5. **Debugging from evidence.** When I reported a UI problem with a screenshot, the assistant compared Google Calendar's real data, the API's response and the rendered UI before changing any code.

## 2. Bugs and edge cases in AI-generated code, and how they were fixed

| # | Problem | How it showed up | Fix |
|---|---|---|---|
| 1 | **Calendar view drifted from Google after a drag.** FullCalendar mutates its internal event copy optimistically. When a drag was rejected or interrupted, SWR's next poll returned *deep-equal* data, so the `events` prop kept the same reference and FullCalendar never re-synced. | Found in manual two-user testing: the UI showed two events overlapping while Google Calendar had them 2 hours apart, and the backend correctly had no conflict. | Re-seed FullCalendar from server data after **every** successful poll (skipped while a drag is in progress). A rejected drag now reverts *and* opens the editor at the attempted time with the conflict and alternatives. |
| 2 | **One-sided suggestions.** "Nearest first" with ties broken toward earlier times offered 1:30, 1:00 and 12:30 PM, but not the equally useful 3:30 PM. | Spotted in a live screenshot. | The closest slot, then the closest on the **other side** of the requested time, then the rest. New tests: `test_offers_both_earlier_and_later_options`, `test_one_sided_when_only_later_free`. |
| 3 | **Misleading message for past days.** A conflict on an earlier date said "fewer than 2 free slots remain", although the real reason was that the day had already passed (slots are never suggested in the past). | Testing on a past date. | The backend now says the day's working hours have passed. The UI shows that and no longer says "pick an alternative below" when none exist. Test: `test_conflict_on_past_day_explains_no_suggestions`. |
| 4 | **Timezone of naive datetimes.** An LLM sends `2026-12-06T15:00` without an offset. Parsing it as UTC would book 8:30 PM IST. | Designed against up front, and pinned by tests. | `to_utc()` reads naive values in the request's IANA zone. Tests: `test_naive_string_uses_tz`, `test_ist_vs_utc`, `test_utc_request_conflicts_with_ist_event`. |
| 5 | **Self-conflict on edit.** Renaming an event in a busy slot would collide with itself. | Pinned by a test before it could ship. | `exclude_id` in the conflict check. Moving only the start keeps the duration. Tests: `test_patch_title_only_does_not_self_conflict`, `test_patch_move_keeps_duration_and_detects_conflict`. |
| 6 | **OAuth token refresh failures.** A revoked or expired Google refresh token raised `RefreshError` deep in the client, which would have become a 500. | Considered during design. | Mapped to `401 {"error":"google_reauth_required"}`. The UI shows "Sign in again" and the MCP tells the user to re-sign-in. Test: `test_revoked_google_token_is_401_reauth`. |
| 7 | **Double-booking race.** Two simultaneous requests could both pass the check before either wrote. | Considered during design. | `asyncio.Lock` around check-then-write (single instance). Documented as a limitation for multiple instances. |
| 8 | **Dependency major-version drift.** `npm install` pulled `@fullcalendar/react@7` alongside `core@6`, and `pip install mcp` pulled **MCP SDK 2.x**, where `FastMCP` was renamed. | Caught while installing, before any runtime error. | Pinned FullCalendar to `6.1.22` across all packages and `mcp>=1.2,<2`. |
| 9 | **`.env.example` silently ignored.** The `.env*` rule from create-next-app also excluded the template reviewers need. | Caught with `git check-ignore`. | Added `!.env.example`. Checked that only templates are tracked. |
| 10 | **Deployment configuration traps.** Railway's config-as-code path doesn't follow the root directory. Vercel built from the repo root (`NEXT_PUBLIC_…` / "No Next.js version detected"). Vercel refuses `NEXT_PUBLIC_*` variables as *Secret*. Claude Desktop from the Microsoft Store keeps its config in `%LOCALAPPDATA%\Claude-Data\…`, not `%APPDATA%\Claude`. | Each failed visibly during deploy. | Documented the exact settings in the README. `switch_user.py` finds the Store-install config path itself. |
| 12 | **Hosted MCP would have rejected every request with `421 Invalid Host header`.** FastMCP defaults to `host=127.0.0.1`, which silently enables DNS-rebinding protection that allows only `localhost` Host headers, so a public Railway domain would always fail. | Caught by the new HTTP integration test before deploying. | Listen on `0.0.0.0`. The Host allow-list can be re-enabled with `MCP_ALLOWED_HOSTS`. Also reset the per-app session manager, which can start only once. Tests: `tests/test_http.py`. |
| 11 | **A diagnostic script printed a credential.** A check meant to mask the MongoDB URI printed the raw value because the variable held only a password, not a URL. | Found right away while reviewing the output. | Every later diagnostic reports only "set / length / format OK" and never prints values. The URI was rebuilt in code without echoing it. |

## 3. Automated test results

Run with `pytest -v` in `backend/` and `mcp_server/`. **54 passed, 0 failed** (backend 37, MCP 17).

### Backend (37): conflict engine, slot suggestions, API
```
test_conflicts.py  test_back_to_back_not_conflict            PASSED   14-15 vs 15-16 is allowed
                   test_brief_example                        PASSED   B 14:00-15:00 vs A 14:30-15:30 -> conflict, owner A
                   test_containment                          PASSED
                   test_ist_vs_utc                           PASSED   09:00 UTC == 14:30 IST
                   test_naive_string_uses_tz                 PASSED
                   test_aware_string_keeps_offset            PASSED
                   test_exclude_self                         PASSED
                   test_overlaps_primitive                   PASSED
                   test_unknown_tz_raises                    PASSED
                   test_tz_aliases                           PASSED
test_slots.py      test_brief_example_gives_two_plus         PASSED   >=2 slots, none overlapping, all inside 09-18 IST
                   test_nearest_first                        PASSED
                   test_offers_both_earlier_and_later_options PASSED
                   test_one_sided_when_only_later_free       PASSED
                   test_late_day_stays_in_hours              PASSED
                   test_excludes_past                        PASSED
                   test_past_rounds_up_to_step               PASSED
                   test_full_day_returns_empty               PASSED
                   test_merges_overlapping_busy              PASSED
                   test_limit_and_duration_respected         PASSED
test_api.py        test_requires_auth                        PASSED
                   test_create_and_list                      PASSED
                   test_cross_user_conflict_returns_owner_and_suggestions PASSED  (409, owner name, >=2 slots, log rejected->rebooked)
                   test_conflict_on_past_day_explains_no_suggestions      PASSED
                   test_back_to_back_allowed                 PASSED
                   test_utc_request_conflicts_with_ist_event PASSED
                   test_patch_title_only_does_not_self_conflict           PASSED
                   test_patch_move_keeps_duration_and_detects_conflict    PASSED
                   test_delete                               PASSED
                   test_invalid_range_and_timezone           PASSED   422s
                   test_external_event_owner_from_creator    PASSED   events made in calendar.google.com
                   test_all_day_event_does_not_block         PASSED
                   test_revoked_google_token_is_401_reauth   PASSED
                   test_api_key_auth_and_mcp_via             PASSED
                   test_check_endpoint_and_slots             PASSED
                   test_users_have_distinct_colors           PASSED
test_health.py     test_health                               PASSED
```

### MCP server (17)
```
test_create_conflict_is_text_with_owner_and_options  PASSED  (no exception; owner, range, numbered options, exact start/end)
test_create_success                                  PASSED
test_list_events_window_and_format                   PASSED
test_update_sends_only_changed_fields_with_tz        PASSED
test_delete_and_not_found                            PASSED
test_missing_key_is_clear_error                      PASSED
test_bad_key_and_reauth_messages                     PASSED
test_current_context_has_dates                       PASSED
test_list_rejects_bad_dates[11-01-2027]              PASSED
test_list_rejects_bad_dates[tomorrow]                PASSED
test_http.py: test_extract_key_from_bearer_header    PASSED
              test_extract_key_from_query_param      PASSED
              test_header_wins_over_query_and_non_keys_ignored PASSED
              test_health                            PASSED
              test_tools_list_over_http              PASSED  (real JSON-RPC initialize + tools/list on /mcp)
              test_tool_call_uses_the_callers_key    PASSED  (Bearer and ?key= each reach the backend as that user)
              test_tool_call_without_key_explains    PASSED
```

**How the tests are isolated:** API tests swap Google Calendar for an in-memory fake that records `creator.email` per user, MongoDB for `mongomock-motor`, and Google ID-token verification for fixed test identities. They cover the full HTTP layer without touching real accounts. MCP tests use `httpx.MockTransport`.

### Live / end-to-end checks performed
- `curl` against the deployed backend: `/health` 200; unauthenticated, bad-JWT and bad-API-key requests all return 401; Google ID-token verification is active; CORS preflight for GET, POST, PATCH and DELETE passes for the Vercel origin.
- MCP server started over **real stdio** with the official MCP client: 6 tools listed, and a live call to the Railway backend round-tripped.
- **Hosted MCP** at `https://easygoing-wonder-production-25bf98d6.up.railway.app/mcp`, tested live with the official MCP client: 6 tools; User A's key resolves to User A and User B's to User B (Bearer header and `?key=`); no key returns guidance.
- Two-user manual tests on Vercel and in Claude Desktop, checked against MongoDB records: `created_via=mcp` events, a delete, and a cross-user conflict whose log moved from `rejected` to `rebooked` after the user accepted a suggested slot.
