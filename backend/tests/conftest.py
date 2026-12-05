"""Test harness: in-memory Mongo, in-memory Google Calendar shared by all users, fake ID tokens."""
from __future__ import annotations

import os

os.environ["MONGODB_URI"] = ""  # never touch a real DB from tests
os.environ["JWT_SECRET"] = "test-secret"

import itertools
from datetime import datetime
from typing import Any

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from app import deps
from app.main import app
from app.routers import auth as auth_router
from app.security import decrypt
from app.services.gcal import EventNotFound, GoogleReauthRequired
from app.services.timeutil import to_utc

FAKE_TOKENS = {
    "tok-a": {"email": "usera@gmail.com", "name": "User A", "email_verified": True},
    "tok-b": {"email": "userb@gmail.com", "name": "User B", "email_verified": True},
}


class FakeStore:
    def __init__(self):
        self.events: dict[str, dict[str, Any]] = {}
        self.ids = itertools.count(1)


class FakeGCal:
    def __init__(self, store: FakeStore, email: str, refresh: str | None):
        self.store, self.email, self.refresh = store, email, refresh

    def _check(self):
        if self.refresh == "revoked":
            raise GoogleReauthRequired()

    async def list(self, time_min: datetime, time_max: datetime):
        self._check()
        out = []
        for ev in self.store.events.values():
            s = ev["start"].get("dateTime") or ev["start"]["date"] + "T00:00:00"
            e = ev["end"].get("dateTime") or ev["end"]["date"] + "T00:00:00"
            if to_utc(s, ev["start"].get("timeZone") or "UTC") < time_max and \
               to_utc(e, ev["end"].get("timeZone") or "UTC") > time_min:
                out.append(dict(ev))
        return out

    async def get(self, event_id):
        self._check()
        if event_id not in self.store.events:
            raise EventNotFound()
        return dict(self.store.events[event_id])

    async def insert(self, body):
        self._check()
        eid = f"evt{next(self.store.ids)}"
        ev = {"id": eid, "status": "confirmed", "creator": {"email": self.email}, **body}
        self.store.events[eid] = ev
        return dict(ev)

    async def patch(self, event_id, body):
        self._check()
        if event_id not in self.store.events:
            raise EventNotFound()
        self.store.events[event_id].update(body)
        return dict(self.store.events[event_id])

    async def delete(self, event_id):
        self._check()
        if self.store.events.pop(event_id, None) is None:
            raise EventNotFound()


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def db():
    return AsyncMongoMockClient(tz_aware=True)["test_calendar"]


@pytest.fixture
def client(store, db, monkeypatch):
    def fake_verify(token: str):
        if token not in FAKE_TOKENS:
            raise ValueError("bad token")
        return FAKE_TOKENS[token]

    monkeypatch.setattr(auth_router, "verify_google_id_token", fake_verify)

    def fake_gcal(user=Depends(deps.current_user)):
        enc = user.get("refresh_token_enc")
        refresh = decrypt(enc) if enc else None
        if not refresh:
            raise GoogleReauthRequired()
        return FakeGCal(store, user["email"], refresh)

    app.dependency_overrides[deps.database] = lambda: db
    app.dependency_overrides[deps.gcal_for] = fake_gcal
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def login(client: TestClient, tok: str, refresh: str | None = "refresh-ok") -> dict[str, str]:
    r = client.post("/auth/google", json={"id_token": tok, "refresh_token": refresh})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def add_external(store: FakeStore, title: str, start: str, end: str, email: str, tz: str = "Asia/Kolkata"):
    eid = f"ext{next(store.ids)}"
    store.events[eid] = {"id": eid, "status": "confirmed", "summary": title, "creator": {"email": email},
                         "start": {"dateTime": start, "timeZone": tz}, "end": {"dateTime": end, "timeZone": tz}}
    return eid
