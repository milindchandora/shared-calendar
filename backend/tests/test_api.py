import asyncio

from .conftest import add_external, login

DAY = "2027-01-11"  # a future Monday, so "never in the past" doesn't interfere
IST = "Asia/Kolkata"


def ev(title, start, end, tz=IST, **kw):
    return {"title": title, "start": f"{DAY}T{start}", "end": f"{DAY}T{end}", "timezone": tz, **kw}


def test_requires_auth(client):
    assert client.get("/events").status_code == 401
    assert client.get("/events", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_create_and_list(client):
    a = login(client, "tok-a")
    r = client.post("/events", json=ev("Arch review", "14:30", "15:30"), headers=a)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["owner_name"] == "User A"
    assert body["start"] == f"{DAY}T09:00:00Z"
    assert body["created_via"] == "web"
    listed = client.get("/events", params={"start": f"{DAY}T00:00", "end": f"{DAY}T23:59", "tz": IST},
                        headers=a).json()
    assert [e["title"] for e in listed] == ["Arch review"]


def test_cross_user_conflict_returns_owner_and_suggestions(client, db):
    a, b = login(client, "tok-a"), login(client, "tok-b")
    assert client.post("/events", json=ev("Arch review", "14:30", "15:30"), headers=a).status_code == 201
    r = client.post("/events", json=ev("Design sync", "14:00", "15:00"), headers=b)
    assert r.status_code == 409
    p = r.json()
    assert p["error"] == "conflict"
    assert p["conflicts"][0]["owner_name"] == "User A"
    assert "User A" in p["message"] and "2:30 PM" in p["message"] and "IST" in p["message"]
    assert len(p["suggestions"]) >= 2
    logs = asyncio.run(db.conflict_logs.count_documents({"requested_by": "userb@gmail.com"}))
    assert logs == 1
    # book the first suggestion -> succeeds and marks the conflict log as rebooked
    s = p["suggestions"][0]
    r2 = client.post("/events", json={"title": "Design sync", "start": s["start"], "end": s["end"],
                                      "timezone": IST}, headers=b)
    assert r2.status_code == 201, r2.text
    log = asyncio.run(db.conflict_logs.find_one({"requested_by": "userb@gmail.com"}))
    assert log["resolution"] == "rebooked"


def test_conflict_on_past_day_explains_no_suggestions(client):
    a, b = login(client, "tok-a"), login(client, "tok-b")
    past = {"title": "A", "start": "2026-01-05T14:00", "end": "2026-01-05T15:00", "timezone": IST}
    assert client.post("/events", json=past, headers=a).status_code == 201
    r = client.post("/events", json={**past, "title": "B"}, headers=b)
    assert r.status_code == 409
    assert r.json()["suggestions"] == []
    assert "already passed" in r.json()["message"]


def test_back_to_back_allowed(client):
    a, b = login(client, "tok-a"), login(client, "tok-b")
    client.post("/events", json=ev("A", "14:00", "15:00"), headers=a)
    assert client.post("/events", json=ev("B", "15:00", "16:00"), headers=b).status_code == 201


def test_utc_request_conflicts_with_ist_event(client):
    a, b = login(client, "tok-a"), login(client, "tok-b")
    client.post("/events", json=ev("A", "14:30", "15:30"), headers=a)
    r = client.post("/events", json=ev("B", "09:00", "10:00", tz="UTC"), headers=b)
    assert r.status_code == 409


def test_patch_title_only_does_not_self_conflict(client):
    a = login(client, "tok-a")
    eid = client.post("/events", json=ev("A", "14:00", "15:00"), headers=a).json()["id"]
    r = client.patch(f"/events/{eid}", json={"title": "Renamed"}, headers=a)
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "Renamed"


def test_patch_move_keeps_duration_and_detects_conflict(client):
    a, b = login(client, "tok-a"), login(client, "tok-b")
    client.post("/events", json=ev("A", "16:00", "17:00"), headers=a)
    eid = client.post("/events", json=ev("B", "10:00", "11:30"), headers=b).json()["id"]
    r = client.patch(f"/events/{eid}", json={"start": f"{DAY}T12:00", "timezone": IST}, headers=b)
    assert r.status_code == 200
    assert r.json()["end"] == f"{DAY}T08:00:00Z"  # 13:30 IST, 90 min kept
    r = client.patch(f"/events/{eid}", json={"start": f"{DAY}T15:30", "timezone": IST}, headers=b)
    assert r.status_code == 409
    assert r.json()["conflicts"][0]["owner_name"] == "User A"


def test_delete(client):
    a = login(client, "tok-a")
    eid = client.post("/events", json=ev("A", "14:00", "15:00"), headers=a).json()["id"]
    assert client.delete(f"/events/{eid}", headers=a).status_code == 204
    assert client.delete(f"/events/{eid}", headers=a).status_code == 404


def test_invalid_range_and_timezone(client):
    a = login(client, "tok-a")
    assert client.post("/events", json=ev("A", "15:00", "14:00"), headers=a).status_code == 422
    assert client.post("/events", json=ev("A", "14:00", "15:00", tz="Mars/Base"), headers=a).status_code == 422


def test_external_event_owner_from_creator(client, store):
    a = login(client, "tok-b")
    login(client, "tok-a")
    add_external(store, "Made in Google", f"{DAY}T11:00:00+05:30", f"{DAY}T12:00:00+05:30", "usera@gmail.com")
    add_external(store, "Stranger", f"{DAY}T12:00:00+05:30", f"{DAY}T12:30:00+05:30", "x@example.com")
    listed = {e["title"]: e for e in client.get("/events", params={"start": f"{DAY}T00:00",
              "end": f"{DAY}T23:59", "tz": IST}, headers=a).json()}
    assert listed["Made in Google"]["owner_name"] == "User A"
    assert listed["Made in Google"]["created_via"] == "external"
    assert listed["Stranger"]["owner_name"] == "x@example.com"
    assert listed["Stranger"]["owner_color"] == "#6B7280"


def test_all_day_event_does_not_block(client, store):
    a = login(client, "tok-a")
    store.events["allday"] = {"id": "allday", "status": "confirmed", "summary": "Holiday",
                              "creator": {"email": "usera@gmail.com"},
                              "start": {"date": DAY}, "end": {"date": "2027-01-12"}}
    assert client.post("/events", json=ev("A", "10:00", "11:00"), headers=a).status_code == 201


def test_revoked_google_token_is_401_reauth(client):
    a = login(client, "tok-a", refresh="revoked")
    r = client.get("/events", headers=a)
    assert r.status_code == 401
    assert r.json()["error"] == "google_reauth_required"


def test_api_key_auth_and_mcp_via(client):
    a = login(client, "tok-a")
    key = client.post("/me/api-key", headers=a).json()["api_key"]
    assert key.startswith("sk_cal_")
    k = {"Authorization": f"Bearer {key}"}
    assert client.get("/me", headers=k).json()["email"] == "usera@gmail.com"
    r = client.post("/events?via=mcp", json=ev("Voice", "10:00", "11:00"), headers=k)
    assert r.status_code == 201
    assert r.json()["created_via"] == "mcp"


def test_check_endpoint_and_slots(client):
    a, b = login(client, "tok-a"), login(client, "tok-b")
    client.post("/events", json=ev("A", "14:30", "15:30"), headers=a)
    r = client.post("/events/check", json=ev("B", "14:00", "15:00"), headers=b).json()
    assert r["conflict"] is True and len(r["suggestions"]) >= 2
    assert client.post("/events/check", json=ev("B", "16:00", "17:00"), headers=b).json() == {"conflict": False}
    slots = client.get("/slots", params={"date": DAY, "duration_minutes": 60, "tz": IST}, headers=b).json()
    starts = [s["label"].split(" – ")[0] for s in slots["slots"]]
    assert "9:00 AM" in starts and "2:30 PM" not in starts and "2:00 PM" not in starts


def test_users_have_distinct_colors(client):
    a = login(client, "tok-a")
    login(client, "tok-b")
    users = client.get("/users", headers=a).json()
    assert len({u["color"] for u in users}) == 2
