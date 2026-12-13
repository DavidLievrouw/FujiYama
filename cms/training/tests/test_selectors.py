from datetime import date, datetime, time

from training.constants import UTC
from training.schedule import ClosureData, EventData, OverrideData, ScheduleData, SlotData
from training.selectors import current_session, next_session, restart_session
from training.venue import Venue

SENIOREN, JUNIOREN = 1, 2
WED = 2
DAY = date(2026, 12, 16)  # a Wednesday; Brussels is UTC+1 in December


def utc(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def weekly(group=SENIOREN, **kwargs):
    return SlotData(
        id=group,
        group_id=group,
        weekday=kwargs.pop("weekday", WED),
        start=kwargs.pop("start", time(19, 30)),
        end=kwargs.pop("end", time(21)),
        valid_from=kwargs.pop("valid_from", date(2020, 1, 1)),
        valid_until=kwargs.pop("valid_until", None),
    )


def data(*, slots=None, closures=(), overrides=(), events=()):
    return ScheduleData(
        slots=tuple(slots if slots is not None else [weekly()]),
        closures=tuple(closures),
        overrides=tuple(overrides),
        events=tuple(events),
        default_venue=Venue("Sporthal", "", ""),
    )


def test_current_session_boundaries_use_utc_instants():
    schedule = data()
    start = utc(DAY, 18, 30)  # 19:30 Brussels
    assert current_session(SENIOREN, utc(DAY, 18, 29), data=schedule) is None
    assert current_session(SENIOREN, start, data=schedule) is not None
    assert current_session(SENIOREN, utc(DAY, 19, 59), data=schedule) is not None
    assert current_session(SENIOREN, utc(DAY, 20, 0), data=schedule) is None  # 21:00 Brussels: end is exclusive


def test_cancelled_session_is_never_current_or_next():
    cancelled = OverrideData(1, DAY, frozenset({SENIOREN}), "cancelled")
    schedule = data(overrides=[cancelled])
    assert current_session(SENIOREN, utc(DAY, 19, 0), data=schedule) is None
    assert next_session(SENIOREN, utc(DAY, 9, 0), data=schedule).date == date(2026, 12, 23)


def test_next_session_is_strictly_after_now_and_ends_the_current_one_at_its_end():
    schedule = data()
    assert next_session(SENIOREN, utc(DAY, 18, 29), data=schedule).date == DAY
    assert next_session(SENIOREN, utc(DAY, 18, 30), data=schedule).date == date(2026, 12, 23)


def test_session_without_known_end_is_next_at_its_exact_start_and_never_current():
    replaced = OverrideData(1, DAY, frozenset({SENIOREN}), "replaced", title="Clubfeest")
    event = EventData(1, DAY, time(19, 30), None, frozenset({SENIOREN}), "Clubfeest")
    schedule = data(overrides=[replaced], events=[event])
    now = utc(DAY, 18, 30)
    assert current_session(SENIOREN, now, data=schedule) is None
    assert next_session(SENIOREN, now, data=schedule).date == DAY


def test_changed_hours_count_for_current_and_next():
    changed = OverrideData(1, DAY, frozenset({SENIOREN}), "changed", time(18), time(19))
    schedule = data(overrides=[changed])
    assert current_session(SENIOREN, utc(DAY, 17, 30), data=schedule).start == time(18)
    assert current_session(SENIOREN, utc(DAY, 18, 45), data=schedule) is None


def test_next_session_jumps_over_a_long_closure():
    closure = ClosureData(1, "Zomervakantie", date(2026, 7, 1), date(2026, 8, 31), frozenset({SENIOREN}))
    session = next_session(SENIOREN, utc(date(2026, 6, 30), 12), data=data(closures=[closure]))
    assert session.date == date(2026, 9, 2)


def test_next_session_is_none_without_slots_or_after_the_last_valid_day():
    assert next_session(SENIOREN, utc(DAY, 9), data=data(slots=[])) is None
    ended = data(slots=[weekly(valid_until=date(2026, 12, 20))])
    assert next_session(SENIOREN, utc(date(2026, 12, 21), 9), data=ended) is None


def test_next_session_starts_in_the_future_for_a_slot_that_begins_later():
    later = data(slots=[weekly(valid_from=date(2027, 3, 3))])
    assert next_session(SENIOREN, utc(DAY, 9), data=later).date == date(2027, 3, 3)


def test_restart_is_the_first_surviving_session_after_the_break():
    closure = ClosureData(1, "Kerstvakantie", date(2026, 12, 21), date(2027, 1, 3), frozenset({SENIOREN}))
    now = utc(date(2026, 12, 23), 9)
    assert restart_session(SENIOREN, now, data=data(closures=[closure])).date == date(2027, 1, 6)


def test_restart_skips_a_cancelled_first_session():
    closure = ClosureData(1, "Kerstvakantie", date(2026, 12, 21), date(2027, 1, 3), frozenset({SENIOREN}))
    cancelled = OverrideData(1, date(2027, 1, 6), frozenset({SENIOREN}), "cancelled")
    now = utc(date(2026, 12, 23), 9)
    assert restart_session(SENIOREN, now, data=data(closures=[closure], overrides=[cancelled])).date == date(
        2027, 1, 13
    )


def test_restart_keeps_a_changed_session_and_ignores_independent_events():
    closure = ClosureData(1, "Kerstvakantie", date(2026, 12, 21), date(2027, 1, 3), frozenset({SENIOREN}))
    changed = OverrideData(1, date(2027, 1, 6), frozenset({SENIOREN}), "changed", time(18), time(19))
    independent = EventData(9, date(2027, 1, 4), time(14), None, frozenset({SENIOREN}), "Stage")
    schedule = data(closures=[closure], overrides=[changed], events=[independent])
    restart = restart_session(SENIOREN, utc(date(2026, 12, 23), 9), data=schedule)
    assert (restart.date, restart.start) == (date(2027, 1, 6), time(18))


def test_restart_follows_chained_closures_and_is_per_group():
    first = ClosureData(1, "Kerst", date(2026, 12, 21), date(2027, 1, 3), frozenset({SENIOREN}))
    second = ClosureData(2, "Extra week", date(2027, 1, 4), date(2027, 1, 10), frozenset({SENIOREN}))
    schedule = data(slots=[weekly(SENIOREN), weekly(JUNIOREN)], closures=[first, second])
    now = utc(date(2026, 12, 23), 9)
    assert restart_session(SENIOREN, now, data=schedule).date == date(2027, 1, 13)
    assert restart_session(JUNIOREN, now, data=schedule) is None  # no break for this group


def test_restart_is_unknown_when_nothing_follows_the_break():
    closure = ClosureData(1, "Voorgoed dicht", date(2026, 12, 21), date(2027, 1, 3), frozenset({SENIOREN}))
    schedule = data(slots=[weekly(valid_until=date(2026, 12, 30))], closures=[closure])
    assert restart_session(SENIOREN, utc(date(2026, 12, 23), 9), data=schedule) is None
