"""Thin async wrapper around the Google Calendar v3 API, acting as one user."""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Protocol

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]


class GoogleReauthRequired(Exception):
    """The user's refresh token is missing, expired or revoked."""


class EventNotFound(Exception):
    pass


class GCalClient(Protocol):
    async def list(self, time_min: datetime, time_max: datetime) -> list[dict[str, Any]]: ...
    async def get(self, event_id: str) -> dict[str, Any]: ...
    async def insert(self, body: dict[str, Any]) -> dict[str, Any]: ...
    async def patch(self, event_id: str, body: dict[str, Any]) -> dict[str, Any]: ...
    async def delete(self, event_id: str) -> None: ...


class GoogleCalendarClient:
    def __init__(self, refresh_token: str, client_id: str, client_secret: str, calendar_id: str):
        if not refresh_token:
            raise GoogleReauthRequired()
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            client_id=client_id,
            client_secret=client_secret,
            token_uri="https://oauth2.googleapis.com/token",
            scopes=SCOPES,
        )
        self._svc = build("calendar", "v3", credentials=creds, cache_discovery=False)
        self._cal = calendar_id

    async def _run(self, req):
        try:
            return await asyncio.to_thread(req.execute)
        except RefreshError as exc:
            raise GoogleReauthRequired() from exc
        except HttpError as exc:
            status = getattr(exc.resp, "status", None)
            if status in (404, 410):
                raise EventNotFound() from exc
            if status == 401:
                raise GoogleReauthRequired() from exc
            raise

    async def list(self, time_min: datetime, time_max: datetime) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = None
        while True:
            req = self._svc.events().list(
                calendarId=self._cal,
                timeMin=time_min.isoformat(),
                timeMax=time_max.isoformat(),
                singleEvents=True,
                orderBy="startTime",
                maxResults=250,
                pageToken=page,
            )
            res = await self._run(req)
            items.extend(res.get("items", []))
            page = res.get("nextPageToken")
            if not page:
                return items

    async def get(self, event_id: str) -> dict[str, Any]:
        return await self._run(self._svc.events().get(calendarId=self._cal, eventId=event_id))

    async def insert(self, body: dict[str, Any]) -> dict[str, Any]:
        return await self._run(self._svc.events().insert(calendarId=self._cal, body=body))

    async def patch(self, event_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return await self._run(self._svc.events().patch(calendarId=self._cal, eventId=event_id, body=body))

    async def delete(self, event_id: str) -> None:
        await self._run(self._svc.events().delete(calendarId=self._cal, eventId=event_id))
