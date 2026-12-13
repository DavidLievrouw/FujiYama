from datetime import date, time

import pytest

from training.schedule import (
    CANCELLED,
    CHANGED,
    NORMAL,
    REPLACED,
    ClosureData,
    EventData,
    OverrideData,
    ScheduleData,
    SlotData,
    instant,
    is_nonexistent,
    resolve_window,
)
from training.venue import Venue

SENIOREN, JUNIOREN = 1, 2
SCHOOL = Venue("Sporthal", "Dr. Jules Persynplein 5, 9185 Wachtebeke", "")
HALL = Venue("Andere zaal", "Straat 1, 9000 Gent", "")
WED, FRI, SAT = 2, 4, 5
DAY = date(2026, 12, 16)  # a Wednesday


def slot(group, weekday, start, end, **kwargs):
    return SlotData(
        id=kwargs.pop("id", group * 10 + weekday),
        group_id=group,
        weekday=weekday,
        start=start,
        end=end,
        valid_from=kwargs.pop("valid_from", date(2020, 1, 1)),
        valid_until=kwargs.pop("valid_until", None),
        venue=kwargs.pop("venue", None),
    )


def base(**kwargs):
    slots = (
        slot(SENIOREN, WED, time(19, 30), time(21)),
        slot(SENIOREN, FRI, time(20), time(21, 30)),
        slot(JUNIOREN, WED, time(19, 30), time(21)),
        slot(JUNIOREN, SAT, time(10), time(11)),
    )
    return ScheduleData(slots=slots, default_venue=SCHOOL, **kwargs)


def dates(window):
    return [(s.date, s.group_id) for s in window.sessions]


def one_day(data, day=DAY):
    return resolve_window(data, day, day)


def test_recurring_slots_resolve_per_week_and_group():
    window = resolve_window(base(), date(2026, 12, 14), date(2026, 12, 20))
    assert dates(window) == [
        (date(2026, 12, 16), SENIOREN),
        (date(2026, 12, 16), JUNIOREN),
        (date(2026, 12, 18), SENIOREN),
        (date(2026, 12, 19), JUNIOREN),
    ]
    assert {s.location for s in window.sessions} == {SCHOOL}
    assert all(s.status == NORMAL for s in window.sessions)


def test_inverted_range_is_rejected():
    with pytest.raises(ValueError):
        resolve_window(base(), date(2026, 1, 2), date(2026, 1, 1))


def test_single_day_range_includes_both_bounds():
    assert len(one_day(base()).sessions) == 2


def test_slot_validity_is_inclusive():
    data = ScheduleData(
        slots=(
            slot(SENIOREN, WED, time(19, 30), time(21), valid_from=date(2026, 12, 9), valid_until=date(2026, 12, 16)),
        )
    )
    window = resolve_window(data, date(2026, 12, 1), date(2026, 12, 31))
    assert [s.date for s in window.sessions] == [date(2026, 12, 9), date(2026, 12, 16)]


def test_summer_break_removes_sessions_but_stays_in_closure_metadata():
    closure = ClosureData(1, "Zomervakantie", date(2026, 7, 1), date(2026, 8, 31), frozenset({SENIOREN, JUNIOREN}))
    window = resolve_window(base(closures=(closure,)), date(2026, 6, 29), date(2026, 9, 6))
    assert all(s.date < date(2026, 7, 1) or s.date > date(2026, 8, 31) for s in window.sessions)
    assert [c.title for c in window.closures] == ["Zomervakantie"]
    assert window.closures[0].group_ids == (SENIOREN, JUNIOREN)


def test_closure_for_one_group_only_affects_that_group():
    closure = ClosureData(1, "Week af", date(2026, 12, 14), date(2026, 12, 20), frozenset({JUNIOREN}))
    window = resolve_window(base(closures=(closure,)), date(2026, 12, 14), date(2026, 12, 20))
    assert dates(window) == [(date(2026, 12, 16), SENIOREN), (date(2026, 12, 18), SENIOREN)]


def test_closure_outside_the_window_is_not_reported():
    closure = ClosureData(1, "Later", date(2027, 1, 1), date(2027, 1, 7), frozenset({SENIOREN}))
    assert resolve_window(base(closures=(closure,)), date(2026, 12, 1), date(2026, 12, 31)).closures == ()


def test_cancelled_override_is_kept_with_its_status():
    override = OverrideData(1, DAY, frozenset({SENIOREN}), "cancelled", title="Geen training")
    by_group = {s.group_id: s for s in one_day(base(overrides=(override,))).sessions}
    assert by_group[SENIOREN].status == CANCELLED
    assert by_group[JUNIOREN].status == NORMAL
    assert by_group[SENIOREN].override_id == 1


def test_changed_hours_keep_the_original_times():
    override = OverrideData(1, DAY, frozenset({SENIOREN}), "changed", time(18), time(19))
    session = one_day(base(overrides=(override,))).sessions[0]
    assert (session.status, session.start, session.end) == (CHANGED, time(18), time(19))
    assert (session.original_start, session.original_end) == (time(19, 30), time(21))


def test_replacement_without_times_inherits_the_normal_hours():
    override = OverrideData(1, DAY, frozenset({SENIOREN}), "replaced", category="gordelexamen", title="Gordelexamen")
    session = one_day(base(overrides=(override,))).sessions[0]
    assert session.status == REPLACED
    assert (session.start, session.end) == (time(19, 30), time(21))
    assert session.category == "gordelexamen"


def test_override_venue_precedence_and_snapshot():
    snapshot = Venue("Oude zaal", "Oud 1, 9185 Wachtebeke", "")
    plain = OverrideData(1, DAY, frozenset({SENIOREN}), "changed", time(18), time(19), snapshot=snapshot)
    assert one_day(base(overrides=(plain,))).sessions[0].location == snapshot
    explicit = OverrideData(1, DAY, frozenset({SENIOREN}), "changed", time(18), time(19), venue=HALL, snapshot=snapshot)
    assert one_day(base(overrides=(explicit,))).sessions[0].location == HALL
    data = ScheduleData(
        slots=(slot(SENIOREN, WED, time(19, 30), time(21), venue=HALL),), overrides=(plain,), default_venue=SCHOOL
    )
    assert one_day(data).sessions[0].location == HALL


def test_normal_session_follows_the_current_default_venue_unless_explicit():
    data = ScheduleData(slots=(slot(SENIOREN, WED, time(19, 30), time(21)),), default_venue=HALL)
    assert one_day(data).sessions[0].location == HALL


def event(**kwargs):
    defaults = {
        "id": 1,
        "date": DAY,
        "start": time(19, 30),
        "end": time(21),
        "group_ids": frozenset({SENIOREN, JUNIOREN}),
        "title": "Clubfeest",
    }
    return EventData(**{**defaults, **kwargs})


def replaced_override():
    return OverrideData(1, DAY, frozenset({SENIOREN, JUNIOREN}), "replaced", title="Vervanging")


def test_event_wins_over_a_replaced_session_with_the_same_start():
    session = one_day(base(overrides=(replaced_override(),), events=(event(),))).sessions[0]
    assert (session.title, session.winning_event_id, session.calendar_source) == ("Clubfeest", 1, "event")


def test_event_does_not_override_a_normal_or_changed_session():
    assert all(s.winning_event_id is None for s in one_day(base(events=(event(),))).sessions)
    changed = OverrideData(1, DAY, frozenset({SENIOREN}), "changed", time(19, 30), time(20))
    assert all(s.winning_event_id is None for s in one_day(base(overrides=(changed,), events=(event(),))).sessions)


def test_event_wins_only_for_the_groups_it_covers():
    data = base(overrides=(replaced_override(),), events=(event(group_ids=frozenset({JUNIOREN})),))
    by_group = {s.group_id: s for s in one_day(data).sessions}
    assert by_group[JUNIOREN].winning_event_id == 1
    assert by_group[SENIOREN].winning_event_id is None


def test_event_with_another_start_time_does_not_win():
    data = base(overrides=(replaced_override(),), events=(event(start=time(20)),))
    assert all(s.winning_event_id is None for s in one_day(data).sessions)


def test_winning_cancelled_event_cancels_and_never_restores_the_training():
    session = one_day(base(overrides=(replaced_override(),), events=(event(cancelled=True),))).sessions[0]
    assert session.status == CANCELLED


def test_event_without_end_time_keeps_an_unknown_end():
    session = one_day(base(overrides=(replaced_override(),), events=(event(end=None),))).sessions[0]
    assert session.end is None
    assert session.end_instant is None


def test_lowest_event_id_wins_when_several_match():
    data = base(overrides=(replaced_override(),), events=(event(id=7, title="B"), event(id=3, title="A")))
    assert one_day(data).sessions[0].title == "A"


def test_year_boundary():
    window = resolve_window(base(), date(2026, 12, 28), date(2027, 1, 3))
    assert [s.date for s in window.sessions if s.group_id == SENIOREN] == [date(2026, 12, 30), date(2027, 1, 1)]


def test_start_instant_is_utc_and_follows_dst():
    # The clocks went forward on Sunday 29/03/2026: Wednesday 25/03 is CET and Wednesday 01/04 is CEST.
    data = ScheduleData(slots=(slot(SENIOREN, WED, time(19, 30), time(21)),))
    first, second = resolve_window(data, date(2026, 3, 25), date(2026, 4, 1)).sessions
    assert first.start_instant.hour == 18 and second.start_instant.hour == 17


def test_nonexistent_and_ambiguous_local_times():
    assert is_nonexistent(date(2026, 3, 29), time(2, 30))
    assert not is_nonexistent(date(2026, 3, 29), time(3, 30))
    assert not is_nonexistent(date(2026, 10, 25), time(1, 30))
    assert instant(date(2026, 10, 25), time(2, 30)).hour == 0  # the first (summer-time) occurrence
