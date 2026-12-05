"""Timezone helpers. Every datetime inside the backend is an aware UTC datetime."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "Asia/Kolkata"

_ALIASES = {
    "IST": "Asia/Kolkata",
    "UTC": "UTC",
    "GMT": "UTC",
    "Z": "UTC",
}


def resolve_tz(name: str | None) -> ZoneInfo:
    """IANA name or a common alias (IST, UTC) -> ZoneInfo. None -> default (IST)."""
    if not name:
        return ZoneInfo(DEFAULT_TZ)
    key = _ALIASES.get(name.strip().upper(), name.strip())
    try:
        return ZoneInfo(key)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown timezone: {name!r}") from exc


def to_utc(value: datetime | str, tz: str | None) -> datetime:
    """Parse/convert to aware UTC. Naive values are interpreted in `tz`."""
    if isinstance(value, str):
        s = value.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        value = datetime.fromisoformat(s)
    if value.tzinfo is None:
        value = value.replace(tzinfo=resolve_tz(tz))
    return value.astimezone(timezone.utc)


def fmt_local(dt: datetime, tz: str | None) -> str:
    """Human-friendly local time, e.g. '2:30 PM'."""
    loc = dt.astimezone(resolve_tz(tz))
    return loc.strftime("%I:%M %p").lstrip("0")


def tz_label(tz: str | None) -> str:
    """Short label for a zone ('IST' for Asia/Kolkata, else the abbreviation or key)."""
    z = resolve_tz(tz)
    if z.key == "Asia/Kolkata":
        return "IST"
    abbr = datetime.now(z).tzname()
    return abbr or z.key
