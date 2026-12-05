from __future__ import annotations

from pydantic import BaseModel, Field


class GoogleAuthIn(BaseModel):
    id_token: str
    refresh_token: str | None = None


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    picture: str | None = None
    color: str
    has_api_key: bool = False
    calendar_connected: bool = False


class AuthOut(BaseModel):
    token: str
    user: UserOut


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start: str = Field(description="ISO 8601; without an offset it is read in `timezone`")
    end: str
    timezone: str | None = None
    description: str | None = ""


class EventPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    start: str | None = None
    end: str | None = None
    timezone: str | None = None
    description: str | None = None


class SlotOut(BaseModel):
    start: str
    end: str
    label: str


class ConflictItem(BaseModel):
    id: str
    title: str
    owner_email: str | None
    owner_name: str | None
    start: str
    end: str


class EventOut(BaseModel):
    id: str
    title: str
    description: str = ""
    start: str
    end: str
    all_day: bool = False
    timezone: str
    owner_email: str | None
    owner_name: str | None
    owner_color: str
    created_via: str
    html_link: str | None = None
