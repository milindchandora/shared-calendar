"""Pure conflict detection. Intervals are half-open [start, end): back-to-back never conflicts."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Interval:
    id: str
    title: str
    start: datetime  # aware UTC
    end: datetime  # aware UTC
    owner_email: str | None = None
    owner_name: str | None = None


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


def find_conflicts(
    start: datetime,
    end: datetime,
    existing: list[Interval],
    exclude_id: str | None = None,
) -> list[Interval]:
    hits = [
        e for e in existing
        if e.id != exclude_id and overlaps(start, end, e.start, e.end)
    ]
    return sorted(hits, key=lambda e: e.start)
