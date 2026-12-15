"""What the Kalender shows, built from the schedule engine (§5, §9c.4, R3, R32, R33, R51).

Entries come from visible activities, visible closures and visible one-off changes, plus a quiet entry per day for the
trainings that go ahead as planned (owner decision, M5 review). The builders take plain data, so they are tested
without a database; `upcoming_calendar` and `month_calendar` load that data for a request."""

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time

from training import clock
from training.constants import BRUSSELS, format_date, format_hours
from training.presentation import (
    CATEGORY_LABELS,
    Group,
    UpcomingItem,
    _audience,
    _capital,
    _other_venue,
    _overlaps,
    _venue_text,
    closure_item,
    load_groups,
    session_items,
)
from training.schedule import (
    CANCELLED,
    NORMAL,
    SOURCE_EVENT,
    SOURCE_OVERRIDE,
    ClosureData,
    EventData,
    ResolvedSession,
    ScheduleData,
    resolve_window,
)

from .models import from_index, month_index

MAX_MONTHS = 12  # "Toon meer" stops at the end of the 12th month after the current one (R3)
MONTH_NAMES = (
    "januari",
    "februari",
    "maart",
    "april",
    "mei",
    "juni",
    "juli",
    "augustus",
    "september",
    "oktober",
    "november",
    "december",
)
SOURCE_ORDER = {SOURCE_EVENT: 0, SOURCE_OVERRIDE: 1}
CANCELLED_LABEL = "Geannuleerd"
REGULAR = "regular"  # the kind of a quiet entry for the trainings that go ahead as planned


@dataclass(frozen=True)
class CalendarMonth:
    year: int
    month: int
    heading: str  # "december 2026"
    items: tuple[UpcomingItem, ...]

    @property
    def anchor(self) -> str:
        return f"maand-{self.year:04d}-{self.month:02d}"


@dataclass(frozen=True)
class MonthOption:
    value: str  # "2026-12", the value of the month selector
    label: str
    selected: bool = False


@dataclass(frozen=True)
class NavLink:
    url: str
    label: str


@dataclass(frozen=True)
class Calendar:
    upcoming: bool  # the default view, not one month
    intro: str
    months: tuple[CalendarMonth, ...]
    options: tuple[MonthOption, ...]
    previous: NavLink | None = None
    next: NavLink | None = None
    more_url: str = ""  # "Toon meer", empty at the maximum
    events: tuple[dict, ...] = ()  # schema.org data of the activities shown


def month_name(year: int, month: int) -> str:
    return f"{MONTH_NAMES[month - 1]} {year}"


def last_day(year: int, month: int) -> date:
    return date(year, month, monthrange(year, month)[1])


def event_item(event: EventData, groups: list[Group], data: ScheduleData) -> UpcomingItem:
    """An activity: always says where it is; the full address and a map only for another venue than the club's."""
    venue = event.venue or data.default_venue
    other = bool(event.venue) and event.venue != data.default_venue
    lines = [f"{_capital(format_date(event.date))}, {format_hours(event.start, event.end)}."]
    place = _venue_text(venue) if other else venue.name
    if place:
        lines.append(f"Locatie: {place}.")
    lines += [line.strip() for line in event.text.splitlines() if line.strip()]
    return UpcomingItem(
        day=event.date,
        kind="event",
        label=CANCELLED_LABEL if event.cancelled else CATEGORY_LABELS.get(event.category, "Activiteit"),
        title=event.title,
        lines=tuple(lines),
        audience=_audience(event.group_ids, groups),
        off=event.cancelled,
        map_url=venue.map_url if other else "",
        start=event.start,
        source=SOURCE_EVENT,
        source_id=event.id,
    )


def month_closures(data: ScheduleData, first: date, last: date) -> list[ClosureData]:
    """The visible closures that overlap [first, last], by start date, then title and ID (R51)."""
    return sorted(
        (
            c
            for c in data.closures
            if c.show_on_calendar and c.group_ids and c.start_date <= last and c.end_date >= first
        ),
        key=lambda c: (c.start_date, c.title, c.id or 0),
    )


def regular_items(groups: list[Group], data: ScheduleData, sessions) -> list[UpcomingItem]:
    """One quiet entry per day for the trainings that go ahead as planned. A training that a "Beperkte training" entry
    already names (another group's training at that time is cancelled) is left out, so nothing is shown twice."""
    shown_cancellations = [s for s in sessions if s.status == CANCELLED and s.calendar_source == SOURCE_OVERRIDE]

    def named_elsewhere(session: ResolvedSession) -> bool:
        return any(
            c.date == session.date
            and c.group_id != session.group_id
            and _overlaps(session, c.original_start, c.original_end)
            for c in shown_cancellations
        )

    days: dict[date, dict[tuple, set[int]]] = defaultdict(dict)
    for session in sessions:
        if session.status == NORMAL and not named_elsewhere(session):
            days[session.date].setdefault((session.start, session.end, session.location), set()).add(session.group_id)
    items = []
    for day, trainings in days.items():
        lines = []
        for (start, end, location), group_ids in sorted(trainings.items(), key=lambda t: (t[0][0], t[0][1])):
            audience = _audience(group_ids, groups)
            venue = _other_venue(location, data.default_venue)
            lines.append(
                f"Training {format_hours(start, end)}"
                + (f" ({audience.lower()})" if audience else "")
                + (f", {venue}" if venue else "")
            )
        items.append(
            UpcomingItem(
                day=day,
                kind=REGULAR,
                label="Training",
                title="Training",
                lines=tuple(lines),
                start=min(start for start, _end, _location in trainings),
                source="training",
            )
        )
    return items


def month_items(
    groups: list[Group], data: ScheduleData, first: date, last: date, closures: list[ClosureData] | None = None
) -> tuple[UpcomingItem, ...]:
    """The entries of one month, clipped to [first, last], by date (owner decision, M5 review; replaces R51's
    "closures first"): a closure on its start day before that day's other entries, a closure that started earlier at
    the top; then by start, title and source. `closures` overrides which closures are shown."""
    if closures is None:
        closures = month_closures(data, first, last)
    window = resolve_window(data, first, last)
    items = [closure_item(c, groups, data) for c in closures]
    items += [event_item(e, groups, data) for e in data.events if first <= e.date <= last]
    items += session_items(groups, data, window.sessions, include=lambda s: s.calendar_source == SOURCE_OVERRIDE)
    items += regular_items(groups, data, window.sessions)
    items.sort(
        key=lambda i: (
            i.day,
            i.kind != "closure",
            i.start or time.min,
            i.title,
            SOURCE_ORDER.get(i.source, 9),
            i.source_id,
        )
    )
    return tuple(items)


def _json_ld(event: EventData, data: ScheduleData) -> dict:
    venue = event.venue or data.default_venue
    entry = {
        "@context": "https://schema.org",
        "@type": "Event",
        "name": event.title,
        "startDate": _iso(event.date, event.start),
        "eventStatus": "https://schema.org/EventCancelled" if event.cancelled else "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "location": {"@type": "Place", "name": venue.name or venue.address, "address": venue.address},
    }
    if event.end is not None:
        entry["endDate"] = _iso(event.date, event.end)
    if event.text:
        entry["description"] = event.text
    return entry


def _iso(day: date, at: time) -> str:
    """With the Brussels offset of that day, so summer and winter time are both right."""
    return datetime.combine(day, at, tzinfo=BRUSSELS).isoformat()


def _earliest_month(data: ScheduleData, current: int) -> int:
    days = [e.date for e in data.events]
    days += [c.start_date for c in data.closures if c.show_on_calendar and c.group_ids]
    days += [o.date for o in data.overrides if o.show_on_calendar]
    return min([current, *(month_index(d.year, d.month) for d in days)])


def _options(earliest: int, current: int, selected: int | None) -> tuple[MonthOption, ...]:
    """Earliest item month (or the current month) through 12 months ahead, plus a requested month outside that."""
    indexes = set(range(earliest, current + MAX_MONTHS + 1))
    if selected is not None:
        indexes.add(selected)
    options = []
    for index in sorted(indexes):
        year, month = from_index(index)
        options.append(MonthOption(f"{year:04d}-{month:02d}", month_name(year, month), index == selected))
    return tuple(options)


def _months(groups, data, first: date, last: date, once: bool = False) -> tuple[CalendarMonth, ...]:
    """With `once` (the default view, several months), a closure is shown only in the first month where it appears,
    with its full period (owner decision, M5 review; replaces R32's entry per month there)."""
    months, shown = [], set()
    for index in range(month_index(first.year, first.month), month_index(last.year, last.month) + 1):
        year, month = from_index(index)
        start, end = max(first, date(year, month, 1)), min(last, last_day(year, month))
        closures = [c for c in month_closures(data, start, end) if c not in shown]
        if once:
            shown.update(closures)
        items = month_items(groups, data, start, end, closures)
        months.append(CalendarMonth(year, month, month_name(year, month), items))
    return tuple(months)


def _events(data: ScheduleData, first: date, last: date) -> tuple[dict, ...]:
    shown = sorted((e for e in data.events if first <= e.date <= last), key=lambda e: (e.date, e.start, e.id))
    return tuple(_json_ld(e, data) for e in shown)


def _more_url(base_url: str, current: int, months: int) -> str:
    """One month more per click, landing on the added month; none beyond the maximum (R3)."""
    if months >= MAX_MONTHS:
        return ""
    year, month = from_index(current + months + 1)
    return f"{base_url}?maanden={months + 1}#maand-{year:04d}-{month:02d}"


def build_upcoming_calendar(
    groups: list[Group], data: ScheduleData, today: date, months: int, month_url, base_url: str
) -> Calendar:
    """Today through the end of the month `months` after the current one (R3)."""
    current = month_index(today.year, today.month)
    last = last_day(*from_index(current + months))
    earliest = _earliest_month(data, current)
    previous = None
    if earliest < current:
        year, month = from_index(current - 1)
        previous = NavLink(month_url(year, month), month_name(year, month))
    return Calendar(
        upcoming=True,
        intro=f"Komende activiteiten tot en met {format_date(last)}.",
        months=_months(groups, data, today, last, once=True),
        options=_options(earliest, current, None),
        previous=previous,
        more_url=_more_url(base_url, current, months),
        events=_events(data, today, last),
    )


def build_month_calendar(groups: list[Group], data: ScheduleData, today: date, first: date, month_url) -> Calendar:
    """One whole month, also in the past (archive) or beyond the selector's range when asked for directly."""
    selected = month_index(first.year, first.month)
    current = month_index(today.year, today.month)
    last = last_day(first.year, first.month)
    low, high = _earliest_month(data, current), current + MAX_MONTHS

    def link(index: int) -> NavLink | None:
        if not low <= index <= high:
            return None
        year, month = from_index(index)
        return NavLink(month_url(year, month), month_name(year, month))

    return Calendar(
        upcoming=False,
        intro=f"Alle activiteiten in {month_name(first.year, first.month)}.",
        months=_months(groups, data, first, last),
        options=_options(low, current, selected),
        previous=link(selected - 1),
        next=link(selected + 1),
        events=_events(data, first, last),
    )


def _load() -> tuple[list[Group], ScheduleData]:
    """Everything: closures that started long ago and later changes both matter for the texts (R32, R51)."""
    from training.schedule import load_schedule_data

    return load_groups(), load_schedule_data()


def upcoming_calendar(page, months: int) -> Calendar:
    groups, data = _load()
    return build_upcoming_calendar(groups, data, clock.today(), months, page.month_url, page.url)


def month_calendar(page, first: date) -> Calendar:
    groups, data = _load()
    return build_month_calendar(groups, data, clock.today(), first, page.month_url)
