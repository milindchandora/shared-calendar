from datetime import datetime, timedelta, date

from app.services.conflicts import Interval, overlaps
from app.services.slots import free_slots, suggest_slots
from app.services.timeutil import to_utc, resolve_tz

IST = "Asia/Kolkata"
HOUR = timedelta(hours=1)


def ist(h: int, m: int = 0, day: int = 7) -> datetime:
    return to_utc(datetime(2026, 12, day, h, m), IST)


def busy(start: datetime, end: datetime, id_: str = "a") -> Interval:
    return Interval(id=id_, title="busy", start=start, end=end, owner_email="a@gmail.com", owner_name="User A")


EARLY = ist(0, 0)  # "now" well before the working day


def local_hm(dt: datetime) -> tuple[int, int]:
    loc = dt.astimezone(resolve_tz(IST))
    return loc.hour, loc.minute


def test_brief_example_gives_two_plus():
    a = busy(ist(14, 30), ist(15, 30))
    slots = suggest_slots(ist(14), HOUR, [a], IST, now=EARLY)
    assert len(slots) >= 2
    for s, e in slots:
        assert e - s == HOUR
        assert not overlaps(s, e, a.start, a.end)
        assert ist(9) <= s and e <= ist(18)


def test_nearest_first():
    a = busy(ist(14, 30), ist(15, 30))
    slots = suggest_slots(ist(14), HOUR, [a], IST, now=EARLY)
    assert slots[0] == (ist(13, 30), ist(14, 30))  # 30 min away, the closest


def test_offers_both_earlier_and_later_options():
    # B wants 14:00-15:00, A holds 14:30-15:30: free 13:30 (before) and 15:30 (after) must both be offered
    a = busy(ist(14, 30), ist(15, 30))
    slots = suggest_slots(ist(14), HOUR, [a], IST, now=EARLY)
    assert (ist(15, 30), ist(16, 30)) in slots
    assert any(s < ist(14) for s, _ in slots) and any(s > ist(14) for s, _ in slots)
    assert len(slots) == 3 and len(set(slots)) == 3


def test_one_sided_when_only_later_free():
    slots = suggest_slots(ist(10), HOUR, [busy(ist(9), ist(11))], IST, now=EARLY)
    assert slots[0] == (ist(11), ist(12)) and all(s >= ist(11) for s, _ in slots)


def test_late_day_stays_in_hours():
    a = busy(ist(17, 30), ist(18))
    slots = suggest_slots(ist(17, 30), HOUR, [a], IST, now=EARLY)
    assert slots
    for s, e in slots:
        assert e <= ist(18)
        assert s >= ist(9)


def test_excludes_past():
    now = ist(12, 0)
    slots = suggest_slots(ist(12), HOUR, [busy(ist(12), ist(13))], IST, now=now)
    assert slots
    assert all(s >= now for s, _ in slots)


def test_past_rounds_up_to_step():
    now = ist(12, 10)
    slots = free_slots(date(2026, 12, 7), HOUR, [], IST, now=now)
    assert local_hm(slots[0][0]) == (12, 30)


def test_full_day_returns_empty():
    assert suggest_slots(ist(10), HOUR, [busy(ist(9), ist(18))], IST, now=EARLY) == []


def test_merges_overlapping_busy():
    b = [busy(ist(9), ist(12), "x"), busy(ist(11), ist(16), "y"), busy(ist(16), ist(17, 30), "z")]
    slots = free_slots(date(2026, 12, 7), timedelta(minutes=30), b, IST, now=EARLY)
    assert slots == [(ist(17, 30), ist(18))]


def test_limit_and_duration_respected():
    slots = suggest_slots(ist(10), timedelta(minutes=90), [], IST, now=EARLY, limit=3)
    assert len(slots) == 3
    assert all(e - s == timedelta(minutes=90) for s, e in slots)
