"""The Training page and home page view data (§4.2, R6, R12, R29), from plain schedule data without a database."""

from dataclasses import replace
from datetime import date, datetime, time, timedelta

from training.constants import UTC
from training.presentation import Group, build_breaks, build_highlight, build_upcoming, build_weekly_hours
from training.schedule import ClosureData, EventData, OverrideData, ScheduleData, SlotData
from training.selectors import group_statuses
from training.venue import Venue

SENIOREN, JUNIOREN = 1, 2
GROUPS = [Group(SENIOREN, "Senioren", "12+"), Group(JUNIOREN, "Junioren", "6+", "Vanaf het 5de leerjaar.")]
MON, WED, FRI, SAT = 0, 2, 4, 5
TODAY = date(2026, 12, 14)  # a Monday
CLUB = Venue("Sporthal Sint-Laurens", "Dr. Jules Persynplein 5, 9185 Wachtebeke", "")
BOTH = frozenset({SENIOREN, JUNIOREN})


def slot(slot_id, group, weekday, start, end, **kwargs):
    return SlotData(
        id=slot_id,
        group_id=group,
        weekday=weekday,
        start=time.fromisoformat(start),
        end=time.fromisoformat(end),
        valid_from=kwargs.get("valid_from", date(2026, 1, 1)),
        valid_until=kwargs.get("valid_until"),
        venue=kwargs.get("venue"),
    )


SEED_SLOTS = [
    slot(1, SENIOREN, WED, "19:30", "21:00"),
    slot(2, SENIOREN, FRI, "20:00", "21:30"),
    slot(3, SENIOREN, SAT, "10:00", "11:00"),
    slot(4, JUNIOREN, WED, "19:30", "21:00"),
    slot(5, JUNIOREN, SAT, "10:00", "11:00"),
]
CHRISTMAS = ClosureData(
    1, "Kerstvakantie", date(2026, 12, 19), date(2027, 1, 8), BOTH, "Fijne feestdagen en tot in het nieuwe jaar!"
)


def data(*, slots=SEED_SLOTS, closures=(), overrides=(), events=()):
    return ScheduleData(
        slots=tuple(slots),
        closures=tuple(closures),
        overrides=tuple(overrides),
        events=tuple(events),
        default_venue=CLUB,
    )


def brussels(day, hour, minute=0):
    """Brussels wall-clock time in winter (UTC+1) as a UTC instant."""
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC) - timedelta(hours=1)


def highlight(schedule, now, group=SENIOREN):
    (status,) = group_statuses([group], now, data=schedule)
    return build_highlight(status, schedule.default_venue)


def test_weekly_hours_follow_the_slots_valid_today_in_weekday_order():
    later = slot(6, JUNIOREN, MON, "18:00", "19:00", valid_from=TODAY + timedelta(days=7))
    away = slot(7, SENIOREN, MON, "18:00", "19:00", venue=Venue("Sporthal Zelzate", "Zelzate", ""))
    hours = build_weekly_hours(GROUPS, data(slots=[*reversed(SEED_SLOTS), later, away]), TODAY)

    senioren, junioren = hours
    assert [(s.weekday, s.hours) for s in senioren.slots] == [
        ("Maandag", "18:00\u00a0–\u2060\u00a019:00"),
        ("Woensdag", "19:30\u00a0–\u2060\u00a021:00"),
        ("Vrijdag", "20:00\u00a0–\u2060\u00a021:30"),
        ("Zaterdag", "10:00\u00a0–\u2060\u00a011:00"),
    ]
    assert senioren.slots[0].venue == "Sporthal Zelzate, Zelzate"
    assert senioren.slots[1].venue == ""
    assert [s.weekday for s in junioren.slots] == ["Woensdag", "Zaterdag"]
    assert junioren.group.note == "Vanaf het 5de leerjaar."
    assert senioren.highlight is None


def test_group_without_slots_has_an_empty_table_and_no_known_next_training():
    schedule = data(slots=[s for s in SEED_SLOTS if s.group_id == SENIOREN])
    statuses = {s.group_id: s for s in group_statuses([SENIOREN, JUNIOREN], brussels(TODAY, 12), data=schedule)}
    (_, junioren) = build_weekly_hours(GROUPS, schedule, TODAY, statuses)
    assert junioren.slots == ()
    assert (junioren.highlight.state, junioren.highlight.text) == ("unknown", "Nog geen volgende training bekend.")


def test_highlight_before_at_during_and_at_the_end_of_a_session():
    schedule = data()
    wednesday = date(2026, 12, 16)

    before = highlight(schedule, brussels(wednesday, 19, 29))
    assert (before.state, before.label, before.text) == (
        "next",
        "Volgende training",
        "Woensdag 16/12, 19:30\u00a0–\u2060\u00a021:00",
    )

    for moment in (brussels(wednesday, 19, 30), brussels(wednesday, 20, 59)):
        now = highlight(schedule, moment)
        assert (now.state, now.label, now.text) == ("now", "Nu training", "Tot 21:00")

    after = highlight(schedule, brussels(wednesday, 21))
    assert (after.state, after.text) == ("next", "Vrijdag 18/12, 20:00\u00a0–\u2060\u00a021:30")


def test_highlight_uses_changed_hours_and_skips_cancelled_sessions():
    wednesday = date(2026, 12, 16)
    changed = OverrideData(1, wednesday, BOTH, "changed", time(18), time(19, 30))
    result = highlight(data(overrides=[changed]), brussels(TODAY, 12))
    assert result.text == "Woensdag 16/12, 18:00\u00a0–\u2060\u00a019:30"
    assert result.detail == "Ander uur dan normaal."

    cancelled = OverrideData(1, wednesday, frozenset({JUNIOREN}), "cancelled")
    assert (
        highlight(data(overrides=[cancelled]), brussels(TODAY, 12), JUNIOREN).text
        == "Zaterdag 19/12, 10:00\u00a0–\u2060\u00a011:00"
    )


def test_highlight_of_a_replacement_keeps_its_title_and_an_unknown_end():
    saturday = date(2026, 12, 19)
    exam = OverrideData(
        1, saturday, BOTH, "replaced", category="gordelexamen", title="Gordelexamen", venue=Venue("Turnzaal", "", "")
    )
    schedule = data(overrides=[exam])
    result = highlight(schedule, brussels(date(2026, 12, 18), 22))
    assert result.text == "Gordelexamen, zaterdag 19/12, 10:00\u00a0–\u2060\u00a011:00"
    assert result.detail == "Locatie: Turnzaal."
    assert highlight(schedule, brussels(saturday, 10, 30)).text == "Gordelexamen, tot 11:00"

    party = EventData(9, saturday, time(10), None, BOTH, "Clubfeest", category="clubfeest")
    with_event = data(overrides=[exam], events=[party])
    friday_night = brussels(date(2026, 12, 18), 22)
    assert highlight(with_event, friday_night, JUNIOREN).text == "Clubfeest, zaterdag 19/12, 10:00"
    # Without a known end the event is never "Nu training" (§9c.4).
    during = highlight(with_event, brussels(saturday, 10, 30), JUNIOREN)
    assert (during.state, during.text) == ("next", "Woensdag 23/12, 19:30\u00a0–\u2060\u00a021:00")


def test_highlight_during_a_break_names_the_restart():
    schedule = data(closures=[CHRISTMAS])
    for group in (SENIOREN, JUNIOREN):
        result = highlight(schedule, brussels(date(2026, 12, 24), 12), group)
        assert (result.state, result.label) == ("break", "Geen training")
        assert result.text == "Kerstvakantie. Hervatting op zaterdag 09/01, 10:00\u00a0–\u2060\u00a011:00."


def test_highlight_during_a_break_without_a_known_restart():
    ending = [slot(1, SENIOREN, WED, "19:30", "21:00", valid_until=date(2027, 1, 1))]
    result = highlight(data(slots=ending, closures=[CHRISTMAS]), brussels(date(2026, 12, 24), 12))
    assert result.text == "Kerstvakantie. Nog geen volgende training bekend."


def test_break_banner_shows_one_restart_when_all_groups_restart_together():
    (notice,) = build_breaks(GROUPS, data(closures=[CHRISTMAS]), date(2026, 12, 19))
    assert notice.title == "Kerstvakantie"
    assert notice.period == "Geen training van zaterdag 19/12/2026 tot en met vrijdag 08/01/2027."
    assert notice.message == "Fijne feestdagen en tot in het nieuwe jaar!"
    assert notice.restarts == ("Hervatting op zaterdag 09/01/2027.",)
    assert notice.audience == ""
    assert build_breaks(GROUPS, data(closures=[CHRISTMAS]), date(2026, 12, 18)) == ()
    assert build_breaks(GROUPS, data(closures=[CHRISTMAS]), date(2027, 1, 9)) == ()


def test_break_banner_shows_the_restart_per_group_when_they_differ():
    cancelled = OverrideData(1, date(2027, 1, 9), frozenset({JUNIOREN}), "cancelled")
    (notice,) = build_breaks(GROUPS, data(closures=[CHRISTMAS], overrides=[cancelled]), date(2027, 1, 8))
    assert notice.restarts == (
        "Senioren: hervatting op zaterdag 09/01/2027.",
        "Junioren: hervatting op woensdag 13/01/2027.",
    )


def test_break_banner_for_one_group_and_one_day_names_who_still_trains():
    day_off = ClosureData(2, "Pedagogische studiedag", date(2026, 12, 16), date(2026, 12, 16), frozenset({JUNIOREN}))
    (notice,) = build_breaks(GROUPS, data(closures=[day_off]), date(2026, 12, 16))
    assert (notice.label, notice.off, notice.audience) == ("Beperkte training", False, "Senioren")
    assert notice.period == "Geen training voor de junioren op woensdag 16/12/2026."
    assert notice.restarts == ("Junioren: hervatting op zaterdag 19/12/2026.",)


def test_break_of_one_group_while_the_others_have_no_training_either_stays_red():
    day_off = ClosureData(2, "Pedagogische studiedag", date(2026, 12, 16), date(2026, 12, 16), frozenset({JUNIOREN}))
    seniors_off = OverrideData(1, date(2026, 12, 16), frozenset({SENIOREN}), "cancelled")
    (notice,) = build_breaks(GROUPS, data(closures=[day_off], overrides=[seniors_off]), date(2026, 12, 16))
    assert (notice.label, notice.off, notice.audience) == ("Geen training", True, "")
    assert notice.period == "Geen training op woensdag 16/12/2026."


def test_upcoming_partial_cancellation_is_limited_training_for_the_groups_that_still_train():
    wednesday = date(2027, 1, 6)
    juniors_off = OverrideData(1, wednesday, frozenset({JUNIOREN}), "cancelled", text="De junioren starten op 09/01.")
    (item,) = build_upcoming(GROUPS, data(overrides=[juniors_off]), TODAY)
    assert (item.kind, item.label, item.off, item.audience) == ("limited", "Beperkte training", False, "Senioren")
    assert item.title == "Training voor de senioren"
    assert item.lines == (
        "Woensdag 06/01/2027, 19:30\u00a0–\u2060\u00a021:00.",
        "Geen training voor de junioren.",
        "De junioren starten op 09/01.",
    )

    friday_off = OverrideData(1, date(2026, 12, 18), frozenset({SENIOREN}), "cancelled")
    (only_group,) = build_upcoming(GROUPS, data(overrides=[friday_off]), TODAY)
    assert (only_group.label, only_group.off, only_group.audience) == ("Geen training", True, "")


def test_upcoming_lists_only_deviations_merged_per_group_and_in_date_order():
    wednesday, saturday = date(2026, 12, 16), date(2027, 1, 16)
    cancelled = OverrideData(1, wednesday, BOTH, "cancelled", text="De sporthal is bezet.")
    exam = OverrideData(2, saturday, frozenset({JUNIOREN}), "replaced", category="gordelexamen", title="Gordelexamen")
    changed = OverrideData(3, date(2027, 1, 15), frozenset({SENIOREN}), "changed", time(19), time(20, 30))
    items = build_upcoming(GROUPS, data(closures=[CHRISTMAS], overrides=[cancelled, exam, changed]), TODAY)

    assert [(i.day, i.kind, i.label, i.audience) for i in items] == [
        (wednesday, "cancelled", "Geen training", ""),
        (date(2026, 12, 19), "closure", "Geen training", ""),
        (date(2027, 1, 15), "changed", "Ander uur", ""),
        (saturday, "replaced", "Gordelexamen", "Junioren"),
    ]
    assert [i.off for i in items] == [True, True, False, False]
    assert items[0].title == "Training gaat niet door"
    assert items[0].lines == ("Woensdag 16/12/2026, normaal 19:30\u00a0–\u2060\u00a021:00.", "De sporthal is bezet.")
    assert (items[0].day_number, items[0].month) == (16, "dec")
    assert items[1].lines == (
        "Geen training van zaterdag 19/12/2026 tot en met vrijdag 08/01/2027.",
        "Fijne feestdagen en tot in het nieuwe jaar!",
        "Hervatting op zaterdag 09/01/2027.",
    )
    assert items[2].lines == (
        "Vrijdag 15/01/2027: 19:00\u00a0–\u2060\u00a020:30 in plaats van 20:00\u00a0–\u2060\u00a021:30.",
    )
    assert items[3].title == "Gordelexamen"
    assert items[3].lines == ("Zaterdag 16/01/2027, 10:00\u00a0–\u2060\u00a011:00, in plaats van de gewone training.",)


def test_upcoming_covers_42_days_and_leaves_out_the_running_break():
    last = TODAY + timedelta(days=41)  # Sunday 24/01/2027
    inside = OverrideData(1, last - timedelta(days=1), BOTH, "cancelled")
    outside = OverrideData(2, last + timedelta(days=3), BOTH, "cancelled")
    items = build_upcoming(GROUPS, data(overrides=[inside, outside]), TODAY)
    assert [i.day for i in items] == [date(2027, 1, 23)]

    assert build_upcoming(GROUPS, data(closures=[CHRISTMAS]), date(2026, 12, 20)) == ()
    assert build_upcoming(GROUPS, data(), TODAY) == ()


def test_upcoming_announces_new_weekly_hours_per_group():
    switch = date(2027, 1, 11)
    slots = [
        *[s for s in SEED_SLOTS if s.id != 2],
        slot(2, SENIOREN, FRI, "20:00", "21:30", valid_until=switch - timedelta(days=1)),
        slot(6, SENIOREN, FRI, "19:00", "20:30", valid_from=switch),
    ]
    (item,) = build_upcoming(GROUPS, data(slots=slots), TODAY)
    assert (item.day, item.kind, item.label, item.title) == (switch, "hours", "Nieuwe uren", "Nieuwe trainingsuren")
    assert item.audience == "Senioren"
    assert item.lines == (
        "Vanaf maandag 11/01/2027:",
        "Woensdag 19:30\u00a0–\u2060\u00a021:00",
        "Vrijdag 19:00\u00a0–\u2060\u00a020:30",
        "Zaterdag 10:00\u00a0–\u2060\u00a011:00",
    )


def test_upcoming_announces_when_a_group_stops_training():
    slots = [s if s.group_id == SENIOREN else replace(s, valid_until=TODAY) for s in SEED_SLOTS]
    (item,) = build_upcoming(GROUPS, data(slots=slots), TODAY)
    assert item.lines == ("Vanaf dinsdag 15/12/2026:", "Geen vaste trainingen meer.")
    assert item.audience == "Junioren"
