"""The calendar builders over plain data: no database (§9c.4, R3, R32, R33, R51)."""

from dataclasses import replace
from datetime import date, time

from club_calendar.presentation import REGULAR, build_month_calendar, build_upcoming_calendar
from training.constants import format_hours
from training.presentation import Group
from training.schedule import ClosureData, EventData, OverrideData, ScheduleData, SlotData
from training.venue import Venue

SENIOREN, JUNIOREN = 1, 2
GROUPS = [Group(SENIOREN, "Senioren"), Group(JUNIOREN, "Junioren")]
BOTH = frozenset({SENIOREN, JUNIOREN})
CLUB = Venue("Sporthal Sint-Laurens", "Dr. Jules Persynplein 5, 9185 Wachtebeke", "https://maps.example/club")
WOW = Venue("Basisschool Sint-Laurens WOW", "Wachtebeke-Dorp 21, 9185 Lochristi", "https://maps.example/wow")
SLOTS = (
    SlotData(1, SENIOREN, 2, time(19, 30), time(21), date(2026, 1, 7), None),
    SlotData(2, SENIOREN, 4, time(20), time(21, 30), date(2026, 1, 7), None),
    SlotData(3, SENIOREN, 5, time(10), time(11), date(2026, 1, 7), None),
    SlotData(4, JUNIOREN, 2, time(19, 30), time(21), date(2026, 1, 7), None),
    SlotData(5, JUNIOREN, 5, time(10), time(11), date(2026, 1, 7), None),
)


def month_url(year, month):
    return f"/kalender/{year:04d}/{month:02d}/"


def data(**kwargs) -> ScheduleData:
    return ScheduleData(slots=SLOTS, default_venue=CLUB, **kwargs)


def event(id, day, start, title="Activiteit", **kwargs) -> EventData:
    kwargs.setdefault("group_ids", BOTH)
    kwargs.setdefault("end", None)
    kwargs.setdefault("category", "andere")
    return EventData(id=id, date=day, start=start, title=title, **kwargs)


def without_regular(calendar, regular):
    """Most tests are about the other entries: leave out the quiet rows of the trainings that go ahead as planned."""
    if regular:
        return calendar
    months = tuple(replace(m, items=tuple(i for i in m.items if i.kind != REGULAR)) for m in calendar.months)
    return replace(calendar, months=months)


def upcoming(schedule, today, months=1, regular=False):
    return without_regular(build_upcoming_calendar(GROUPS, schedule, today, months, month_url, "/kalender/"), regular)


def month(schedule, today, first, regular=False):
    return without_regular(build_month_calendar(GROUPS, schedule, today, first, month_url), regular)


def titles(calendar):
    return {m.heading: [i.title for i in m.items] for m in calendar.months}


SUMMER = ClosureData(9, "Zomervakantie", date(2027, 6, 20), date(2027, 9, 10), BOTH)


class TestWindow:
    def test_default_runs_from_today_to_the_end_of_next_month_over_the_year_boundary(self):
        calendar = upcoming(data(), date(2026, 12, 15))
        assert [m.heading for m in calendar.months] == ["december 2026", "januari 2027"]
        assert calendar.intro == "Komende activiteiten tot en met zondag 31/01/2027."
        assert calendar.more_url == "/kalender/?maanden=2#maand-2027-02"
        assert all(m.items == () for m in calendar.months)

    def test_toon_meer_stops_at_twelve_months_ahead(self):
        calendar = upcoming(data(), date(2026, 12, 15), months=12)
        assert len(calendar.months) == 13
        assert calendar.months[-1].heading == "december 2027"
        assert calendar.more_url == ""

    def test_past_items_of_the_current_month_are_left_out_of_the_upcoming_view(self):
        schedule = data(events=(event(1, date(2026, 12, 2), time(14)), event(2, date(2026, 12, 20), time(14))))
        assert [i.source_id for i in upcoming(schedule, date(2026, 12, 15)).months[0].items] == [2]
        assert [i.source_id for i in month(schedule, date(2026, 12, 15), date(2026, 12, 1)).months[0].items] == [1, 2]


class TestClosures:
    def test_a_summer_break_appears_once_in_every_month_it_overlaps_with_its_full_range(self):
        schedule = data(closures=(SUMMER,))
        for first in (date(2027, 6, 1), date(2027, 7, 1), date(2027, 8, 1), date(2027, 9, 1)):
            (item,) = month(schedule, date(2027, 5, 1), first).months[0].items
            assert item.day == date(2027, 6, 20)
            assert item.lines[0] == "Geen training van zondag 20/06/2027 tot en met vrijdag 10/09/2027."
        assert month(schedule, date(2027, 5, 1), date(2027, 10, 1)).months[0].items == ()

    def test_the_default_view_shows_a_break_once_in_the_first_visible_month(self):
        calendar = upcoming(data(closures=(SUMMER,)), date(2027, 7, 14), months=3)
        assert titles(calendar) == {
            "juli 2027": ["Zomervakantie"],
            "augustus 2027": [],
            "september 2027": [],
            "oktober 2027": [],
        }
        (item,) = calendar.months[0].items
        assert item.lines[-1] == "Hervatting op zaterdag 11/09/2027."
        assert [(b.weekday, b.number, b.month) for b in item.date_blocks] == [("zo", 20, "jun"), ("vr", 10, "sep")]

    def test_an_activity_has_one_date_block_with_its_weekday(self):
        schedule = data(events=(event(1, date(2026, 12, 18), time(19, 30)),))
        (item,) = upcoming(schedule, date(2026, 12, 15)).months[0].items
        assert [(b.weekday, b.number, b.month) for b in item.date_blocks] == [("vr", 18, "dec")]

    def test_closures_sort_by_their_start_date_and_hidden_ones_are_left_out(self):
        hidden = ClosureData(10, "Verborgen", date(2027, 7, 1), date(2027, 7, 2), BOTH, show_on_calendar=False)
        schedule = data(closures=(SUMMER, hidden), events=(event(1, date(2027, 7, 1), time(14), "Barbecue"),))
        assert titles(month(schedule, date(2027, 5, 1), date(2027, 7, 1))) == {
            "juli 2027": ["Zomervakantie", "Barbecue"]
        }

    def test_a_break_comes_after_earlier_entries_and_first_on_its_own_start_day(self):
        kerst = ClosureData(11, "Kerstvakantie", date(2026, 12, 19), date(2027, 1, 2), BOTH)
        events = (event(1, date(2026, 12, 18), time(19, 30), "Gordelexamen"), event(2, date(2026, 12, 19), time(9)))
        assert titles(upcoming(data(closures=(kerst,), events=events), date(2026, 12, 15)))["december 2026"] == [
            "Gordelexamen",
            "Kerstvakantie",
            "Activiteit",
        ]


class TestRegularTrainings:
    def test_each_training_day_gets_one_quiet_entry_naming_the_groups_only_when_not_everyone_trains(self):
        items = upcoming(data(), date(2026, 12, 15), regular=True).months[0].items
        assert all(i.kind == REGULAR for i in items)
        assert [(i.day.day, i.lines) for i in items[:3]] == [
            (16, (f"Training {format_hours(time(19, 30), time(21))}",)),
            (18, (f"Training {format_hours(time(20), time(21, 30))} (senioren)",)),
            (19, (f"Training {format_hours(time(10), time(11))}",)),
        ]

    def test_breaks_and_one_off_changes_replace_the_quiet_entry(self):
        kerst = ClosureData(11, "Kerstvakantie", date(2026, 12, 19), date(2027, 1, 2), BOTH)
        overrides = (
            OverrideData(1, date(2027, 1, 6), frozenset({JUNIOREN}), "cancelled"),
            OverrideData(2, date(2027, 1, 8), frozenset({SENIOREN}), "cancelled", show_on_calendar=False),
            OverrideData(3, date(2027, 1, 9), BOTH, "replaced", category="open_training", title="Vriendjestraining"),
        )
        calendar = upcoming(data(closures=(kerst,), overrides=overrides), date(2026, 12, 15), regular=True)
        december, january = ([(i.day.day, i.title) for i in m.items] for m in calendar.months)
        assert december == [(16, "Training"), (18, "Training"), (19, "Kerstvakantie")]
        assert january[:3] == [(6, "Training voor de senioren"), (9, "Vriendjestraining"), (13, "Training")]

    def test_a_training_at_another_venue_says_where(self):
        slots = (SlotData(1, SENIOREN, 2, time(19, 30), time(21), date(2026, 1, 7), None, venue=WOW),)
        schedule = ScheduleData(slots=slots, default_venue=CLUB)
        item = upcoming(schedule, date(2026, 12, 15), regular=True).months[0].items[0]
        assert item.lines == (f"Training {format_hours(time(19, 30), time(21))} (senioren), {WOW.name}, {WOW.address}",)


class TestEntries:
    def test_an_activity_says_when_and_where_and_names_the_groups_it_is_for(self):
        exam = event(
            1,
            date(2026, 12, 18),
            time(19, 30),
            "Gordelexamen",
            category="gordelexamen",
            group_ids=frozenset({SENIOREN}),
            venue=WOW,
            text="Kom vanaf 19:30.\n\nSupporters welkom.",
        )
        receptie = event(2, date(2027, 1, 9), time(11), "Nieuwjaarsreceptie", category="clubfeest", venue=CLUB)
        calendar = upcoming(data(events=(exam, receptie)), date(2026, 12, 15))
        first, second = calendar.months[0].items[0], calendar.months[1].items[0]
        assert (first.label, first.audience, first.off) == ("Gordelexamen", "Senioren", False)
        assert first.lines == (
            "Vrijdag 18/12/2026, 19:30.",
            "Locatie: Basisschool Sint-Laurens WOW, Wachtebeke-Dorp 21, 9185 Lochristi.",
            "Kom vanaf 19:30.",
            "Supporters welkom.",
        )
        assert first.map_url == WOW.map_url
        assert second.lines == ("Zaterdag 09/01/2027, 11:00.", "Locatie: Sporthal Sint-Laurens.")
        assert (second.audience, second.map_url) == ("", "")

    def test_a_cancelled_activity_stays_with_a_text_label(self):
        schedule = data(events=(event(1, date(2026, 12, 20), time(14), "Stage", cancelled=True),))
        (item,) = upcoming(schedule, date(2026, 12, 15)).months[0].items
        assert (item.label, item.off) == ("Geannuleerd", True)

    def test_one_off_changes_are_shown_coalesced_and_ordinary_trainings_never(self):
        overrides = (
            OverrideData(1, date(2027, 2, 20), BOTH, "replaced", category="open_training", title="Vriendjestraining"),
            OverrideData(2, date(2027, 2, 24), BOTH, "cancelled", show_on_calendar=False),
        )
        (item,) = month(data(overrides=overrides), date(2026, 12, 15), date(2027, 2, 1)).months[0].items
        assert (item.title, item.label, item.audience) == ("Vriendjestraining", "Open training", "")
        assert item.lines[0] == "Zaterdag 20/02/2027, 10:00\u00a0–\u2060\u00a011:00, in plaats van de gewone training."

    def test_a_winning_activity_is_shown_instead_of_the_replacement_it_takes_over(self):
        override = OverrideData(
            1,
            date(2026, 12, 18),
            frozenset({SENIOREN}),
            "replaced",
            start=time(19, 30),
            end=time(21, 30),
            title="Examen",
        )
        exam = event(7, date(2026, 12, 18), time(19, 30), "Gordelexamen", category="gordelexamen")
        (item,) = upcoming(data(overrides=(override,), events=(exam,)), date(2026, 12, 15)).months[0].items
        assert (item.title, item.source, item.source_id) == ("Gordelexamen", "event", 7)

    def test_entries_are_sorted_by_date_start_title_and_source(self):
        # Another hour, not a replacement: the activity at 10:00 does not take it over.
        override = OverrideData(
            1, date(2026, 12, 19), BOTH, "changed", start=time(10), end=time(11), title="Open training"
        )
        events = (
            event(5, date(2026, 12, 19), time(14), "B"),
            event(4, date(2026, 12, 19), time(14), "A"),
            event(3, date(2026, 12, 19), time(9), "Z"),
            event(2, date(2026, 12, 19), time(10), "Open training"),
        )
        items = upcoming(data(overrides=(override,), events=events), date(2026, 12, 15)).months[0].items
        assert [(i.title, i.source) for i in items] == [
            ("Z", "event"),
            ("Open training", "event"),
            ("Open training", "override"),
            ("A", "event"),
            ("B", "event"),
        ]


class TestNavigation:
    def test_the_selector_runs_from_the_earliest_item_to_twelve_months_ahead(self):
        schedule = data(events=(event(1, date(2025, 11, 9), time(14)),))
        calendar = upcoming(schedule, date(2026, 12, 15))
        assert (calendar.options[0].value, calendar.options[-1].value) == ("2025-11", "2027-12")
        assert len(calendar.options) == 26
        assert calendar.previous.url == "/kalender/2026/11/"

    def test_without_older_items_there_is_no_previous_month(self):
        calendar = upcoming(data(), date(2026, 12, 15))
        assert calendar.options[0].value == "2026-12"
        assert calendar.previous is None

    def test_a_requested_month_outside_the_range_is_added_and_selected(self):
        calendar = month(data(), date(2026, 12, 15), date(2030, 5, 1))
        assert calendar.options[-1].value == "2030-05" and calendar.options[-1].selected
        assert calendar.previous is None and calendar.next is None
        assert calendar.months[0].items == ()

    def test_month_links_stay_within_the_range(self):
        calendar = month(data(), date(2026, 12, 15), date(2027, 12, 1))
        assert calendar.previous.url == "/kalender/2027/11/"
        assert calendar.next is None
        assert calendar.intro == "Alle activiteiten in december 2027."

    def test_schema_org_dates_carry_the_brussels_offset_of_that_day(self):
        schedule = data(
            events=(
                event(1, date(2027, 1, 9), time(11), end=time(13)),
                event(2, date(2027, 7, 3), time(11), cancelled=True),
            )
        )
        calendar = upcoming(schedule, date(2026, 12, 15), months=7)
        winter, summer = calendar.events
        assert (winter["startDate"], winter["endDate"]) == ("2027-01-09T11:00:00+01:00", "2027-01-09T13:00:00+01:00")
        assert summer["startDate"] == "2027-07-03T11:00:00+02:00"
        assert summer["eventStatus"] == "https://schema.org/EventCancelled"
