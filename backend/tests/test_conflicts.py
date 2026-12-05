from datetime import datetime, timezone

import pytest

from app.services.conflicts import Interval, find_conflicts, overlaps
from app.services.timeutil import resolve_tz, to_utc

IST = "Asia/Kolkata"


def ist(h: int, m: int = 0, day: int = 7) -> datetime:
    return to_utc(datetime(2026, 12, day, h, m), IST)


def iv(id_: str, start: datetime, end: datetime, owner: str = "User A") -> Interval:
    return Interval(id=id_, title=f"evt-{id_}", start=start, end=end,
                    owner_email=f"{owner.lower().replace(' ', '')}@gmail.com", owner_name=owner)


def test_back_to_back_not_conflict():
    existing = [iv("a", ist(14), ist(15))]
    assert find_conflicts(ist(15), ist(16), existing) == []
    assert find_conflicts(ist(13), ist(14), existing) == []


def test_brief_example():
    # User A holds 14:30-15:30 IST; User B requests 14:00-15:00 IST
    existing = [iv("a", ist(14, 30), ist(15, 30), "User A")]
    conflicts = find_conflicts(ist(14), ist(15), existing)
    assert len(conflicts) == 1
    assert conflicts[0].owner_name == "User A"


def test_containment():
    existing = [iv("a", ist(10), ist(17))]
    assert len(find_conflicts(ist(12), ist(13), existing)) == 1
    existing = [iv("a", ist(12), ist(13))]
    assert len(find_conflicts(ist(10), ist(17), existing)) == 1


def test_ist_vs_utc():
    # 09:00-10:00 UTC == 14:30-15:30 IST
    utc_event = iv("a", datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc),
                   datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc))
    assert len(find_conflicts(ist(14, 30), ist(15, 30), [utc_event])) == 1
    assert find_conflicts(ist(15, 30), ist(16, 30), [utc_event]) == []


def test_naive_string_uses_tz():
    assert to_utc("2026-12-06T15:00", "IST") == datetime(2026, 12, 6, 9, 30, tzinfo=timezone.utc)
    assert to_utc("2026-12-06T15:00:00", "UTC") == datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)


def test_aware_string_keeps_offset():
    assert to_utc("2026-12-06T15:00:00+05:30", "UTC") == datetime(2026, 12, 6, 9, 30, tzinfo=timezone.utc)
    assert to_utc("2026-12-06T09:30:00Z", IST) == datetime(2026, 12, 6, 9, 30, tzinfo=timezone.utc)


def test_exclude_self():
    existing = [iv("a", ist(14), ist(15)), iv("b", ist(16), ist(17))]
    assert find_conflicts(ist(14), ist(15), existing, exclude_id="a") == []
    assert len(find_conflicts(ist(14), ist(16, 30), existing, exclude_id="a")) == 1


def test_overlaps_primitive():
    assert overlaps(ist(14), ist(15), ist(14, 59), ist(16))
    assert not overlaps(ist(14), ist(15), ist(15), ist(16))


def test_unknown_tz_raises():
    with pytest.raises(ValueError):
        resolve_tz("Mars/Olympus")


def test_tz_aliases():
    assert resolve_tz("IST").key == IST
    assert resolve_tz(None).key == IST
    assert resolve_tz("utc").key == "UTC"
