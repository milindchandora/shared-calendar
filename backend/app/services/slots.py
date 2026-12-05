"""Free-slot computation inside working hours of the requester's timezone."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from .conflicts import Interval
from .timeutil import resolve_tz


def _merge(busy: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[tuple[datetime, datetime]] = []
    for s, e in sorted(busy):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def free_slots(
    day: date,
    duration: timedelta,
    busy: list[Interval],
    tz: str,
    now: datetime,
    work_start: int = 9,
    work_end: int = 18,
    step_min: int = 30,
) -> list[tuple[datetime, datetime]]:
    """All free [start, end) candidates of `duration` on `day` (local), chronological, UTC."""
    zone = resolve_tz(tz)
    day_start = datetime.combine(day, time(work_start), zone).astimezone(timezone.utc)
    day_end = datetime.combine(day, time(work_end), zone).astimezone(timezone.utc)
    step = timedelta(minutes=step_min)

    # earliest candidate: work start, or `now` rounded up to the next step boundary
    cursor = day_start
    if now > cursor:
        steps = -(-(now - day_start) // step)  # ceil division
        cursor = day_start + steps * step

    blocks = _merge([(b.start, b.end) for b in busy if b.end > day_start and b.start < day_end])
    out: list[tuple[datetime, datetime]] = []
    while cursor + duration <= day_end:
        end = cursor + duration
        clash = next((b for b in blocks if cursor < b[1] and b[0] < end), None)
        if clash is None:
            out.append((cursor, end))
            cursor += step
        else:
            # jump to the first step boundary at/after the blocking interval's end
            gap = clash[1] - day_start
            cursor = day_start + (-(-gap // step)) * step
    return out


def suggest_slots(
    requested_start: datetime,
    duration: timedelta,
    busy: list[Interval],
    tz: str,
    now: datetime,
    work_start: int = 9,
    work_end: int = 18,
    step_min: int = 30,
    limit: int = 3,
) -> list[tuple[datetime, datetime]]:
    """Free slots on the requested local day.

    Order: the single closest slot first, then the closest slot on the *other* side of the
    requested time (so the user sees both an earlier and a later option when both exist),
    then the remaining slots by closeness.
    """
    day = requested_start.astimezone(resolve_tz(tz)).date()
    cands = free_slots(day, duration, busy, tz, now, work_start, work_end, step_min)
    cands.sort(key=lambda se: (abs((se[0] - requested_start).total_seconds()), se[0]))
    if not cands or limit <= 0:
        return []
    picked = [cands[0]]
    first_is_earlier = cands[0][0] < requested_start
    other_side = next((c for c in cands[1:] if (c[0] < requested_start) != first_is_earlier), None)
    if other_side and limit > 1:
        picked.append(other_side)
    picked += [c for c in cands if c not in picked][: max(0, limit - len(picked))]
    return picked
