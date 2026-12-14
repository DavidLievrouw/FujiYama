"""What the Training page and the home page show, built from the schedule engine (§4.2, R6, R12, R29).

Templates only render these values. Sessions, breaks, restarts and the current/next training all come from
`schedule.resolve_window` and the selectors; nothing here computes hours a second time. The builders take plain
data, so they are tested without a database; `home_hours` and `training_schedule` load that data for a request."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import clock
from .constants import WEEKDAY_NAMES, ActivityCategory, format_date, format_hours, format_short_date
from .schedule import CANCELLED, CHANGED, REPLACED, ClosureData, ResolvedSession, ScheduleData, resolve_window
from .selectors import GroupStatus, group_statuses, load_for_search, restart_after, weekly_slots
from .venue import Venue

UPCOMING_DAYS = 42  # today through today + 41 (§4.2)
MONTHS = ("jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec")
CATEGORY_LABELS = {
    ActivityCategory.GORDELEXAMEN.value: "Gordelexamen",
    ActivityCategory.OPEN_TRAINING.value: "Open training",
    ActivityCategory.CLUBFEEST.value: "Clubfeest",
    ActivityCategory.ANDERE.value: "Activiteit",
}
UNKNOWN_NEXT = "Nog geen volgende training bekend."


@dataclass(frozen=True)
class Group:
    id: int
    name: str  # without the age part, e.g. "Senioren"
    age_label: str = ""
    note: str = ""


@dataclass(frozen=True)
class WeeklySlot:
    weekday: str
    hours: str
    venue: str = ""  # only when the slot is not at the club's venue


@dataclass(frozen=True)
class Highlight:
    """The "Volgende training" line of one group on the home page (R12, R29)."""

    state: str  # "now", "next", "break" or "unknown"
    label: str
    text: str
    detail: str = ""


@dataclass(frozen=True)
class GroupHours:
    group: Group
    slots: tuple[WeeklySlot, ...]
    highlight: Highlight | None = None


@dataclass(frozen=True)
class BreakNotice:
    title: str
    period: str
    message: str
    restarts: tuple[str, ...]
    audience: str


@dataclass(frozen=True)
class UpcomingItem:
    day: date
    kind: str  # "closure", "cancelled", "changed", "replaced" or "hours"
    label: str
    title: str
    lines: tuple[str, ...]
    audience: str = ""

    @property
    def day_number(self) -> int:
        return self.day.day

    @property
    def month(self) -> str:
        return MONTHS[self.day.month - 1]


@dataclass(frozen=True)
class TrainingSchedule:
    hours: tuple[GroupHours, ...]
    breaks: tuple[BreakNotice, ...]
    upcoming: tuple[UpcomingItem, ...]
    upcoming_until: str


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _venue_text(venue: Venue) -> str:
    return ", ".join(part for part in (venue.name, venue.address) if part)


def _other_venue(location: Venue, default: Venue) -> str:
    return _venue_text(location) if location and location != default else ""


def _audience(group_ids, groups: list[Group], among: set[int] | None = None) -> str:
    """'Alleen senioren' when an item concerns only some of the groups (R5); empty when it concerns them all."""
    among = among if among is not None else {g.id for g in groups}
    concerned = [g for g in groups if g.id in group_ids]
    if not concerned or {g.id for g in concerned} >= among:
        return ""
    return "Alleen " + " en ".join(g.name.lower() for g in concerned)


def _period(start: date, end: date) -> str:
    if start == end:
        return f"Geen training op {format_date(start)}."
    return f"Geen training van {format_date(start)} tot en met {format_date(end)}."


def _session_line(session: ResolvedSession) -> str:
    """'woensdag 16/12, 19:30 – 21:00', with the title first for a replacement."""
    when = f"{format_short_date(session.date)}, {format_hours(session.start, session.end)}"
    return f"{session.title}, {when}" if session.status == REPLACED and session.title else when


def _restart_lines(closure: ClosureData, groups: list[Group], data: ScheduleData) -> tuple[str, ...]:
    """One line when every group restarts together; one line per group otherwise (R6)."""
    with_slots = {s.group_id for s in data.slots}
    concerned = [g for g in groups if g.id in closure.group_ids and g.id in with_slots]
    restarts = {g.id: restart_after(g.id, closure.end_date, data) for g in concerned}
    days = {r.date if r else None for r in restarts.values()}
    if not concerned or days == {None}:
        return (UNKNOWN_NEXT,)
    if len(days) == 1:
        (day,) = days
        return (f"Hervatting op {format_date(day)}.",)
    lines = []
    for group in concerned:
        restart = restarts[group.id]
        text = f"hervatting op {format_date(restart.date)}." if restart else UNKNOWN_NEXT.lower()
        lines.append(f"{group.name}: {text}")
    return tuple(lines)


def build_weekly_hours(
    groups: list[Group], data: ScheduleData, today: date, statuses: dict[int, GroupStatus] | None = None
) -> tuple[GroupHours, ...]:
    """The normal weekly table per group, from the slots valid today (§4.2)."""
    result = []
    for group in groups:
        slots = tuple(
            WeeklySlot(
                weekday=_capital(WEEKDAY_NAMES[s.weekday]),
                hours=format_hours(s.start, s.end),
                venue=_other_venue(s.venue or Venue(), data.default_venue),
            )
            for s in weekly_slots(data, group.id, today)
        )
        highlight = build_highlight(statuses[group.id], data.default_venue) if statuses is not None else None
        result.append(GroupHours(group=group, slots=slots, highlight=highlight))
    return tuple(result)


def build_highlight(status: GroupStatus, default_venue: Venue) -> Highlight:
    """Now training, the break and its restart, or the next training of one group (R12, R29)."""
    if status.current is not None:
        session = status.current
        until = f"tot {session.end:%H:%M}"
        text = f"{session.title}, {until}" if session.status == REPLACED and session.title else _capital(until)
        return Highlight("now", "Nu training", text, _other_venue(session.location, default_venue))
    if status.closure is not None:
        if status.restart is None:
            return Highlight("break", "Geen training", f"{status.closure.title}. {UNKNOWN_NEXT}")
        return Highlight(
            "break",
            "Geen training",
            f"{status.closure.title}. Hervatting op {_session_line(status.restart)}.",
            _session_detail(status.restart, default_venue),
        )
    if status.next is None:
        return Highlight("unknown", "Volgende training", UNKNOWN_NEXT)
    return Highlight(
        "next",
        "Volgende training",
        _capital(_session_line(status.next)),
        _session_detail(status.next, default_venue),
    )


def _session_detail(session: ResolvedSession, default_venue: Venue) -> str:
    parts = []
    if session.status == CHANGED:
        parts.append("Ander uur dan normaal.")
    venue = _other_venue(session.location, default_venue)
    if venue:
        parts.append(f"Locatie: {venue}.")
    return " ".join(parts)


def build_breaks(groups: list[Group], data: ScheduleData, today: date) -> tuple[BreakNotice, ...]:
    """A banner for every break that covers today for at least one group (§4.2c)."""
    active = [c for c in data.closures if c.start_date <= today <= c.end_date and c.group_ids]
    active.sort(key=lambda c: (c.start_date, c.end_date, c.title, c.id or 0))
    return tuple(
        BreakNotice(
            title=c.title,
            period=_period(c.start_date, c.end_date),
            message=c.public_message,
            restarts=_restart_lines(c, groups, data),
            audience=_audience(c.group_ids, groups),
        )
        for c in active
    )


def _hours_changes(groups: list[Group], data: ScheduleData, today: date, last: date) -> list[UpcomingItem]:
    """Effective-dated changes of the weekly hours within the window (R30)."""
    boundaries = {s.valid_from for s in data.slots if today < s.valid_from <= last}
    boundaries |= {
        s.valid_until + timedelta(days=1) for s in data.slots if s.valid_until and today <= s.valid_until < last
    }
    items = []
    for day in sorted(boundaries):
        changed: dict[tuple, set[int]] = defaultdict(set)
        for group in groups:

            def signature(on: date, group_id: int = group.id):
                return tuple((s.weekday, s.start, s.end, s.venue) for s in weekly_slots(data, group_id, on))

            after = signature(day)
            if after != signature(day - timedelta(days=1)):
                changed[after].add(group.id)
        for after, group_ids in changed.items():
            lines = [f"Vanaf {format_date(day)}:"]
            lines += [
                f"{_capital(WEEKDAY_NAMES[weekday])} {format_hours(start, end)}"
                for weekday, start, end, _venue in after
            ]
            if not after:
                lines.append("Geen vaste trainingen meer.")
            items.append(
                UpcomingItem(
                    day=day,
                    kind="hours",
                    label="Nieuwe uren",
                    title="Nieuwe trainingsuren",
                    lines=tuple(lines),
                    audience=_audience(group_ids, groups),
                )
            )
    return items


def _session_items(groups: list[Group], data: ScheduleData, sessions) -> list[UpcomingItem]:
    """Cancelled, changed and replaced trainings; identical ones of several groups become one item."""
    training_groups: dict[date, set[int]] = defaultdict(set)
    merged: dict[tuple, set[int]] = {}
    for session in sessions:
        training_groups[session.date].add(session.group_id)
        if session.status not in (CANCELLED, CHANGED, REPLACED):
            continue
        key = (
            session.date,
            session.status,
            session.start,
            session.end,
            session.original_start,
            session.original_end,
            session.title,
            session.category,
            session.note,
            session.location,
            session.override_id,
            session.winning_event_id,
        )
        merged.setdefault(key, set()).add(session.group_id)

    items = []
    for key, group_ids in merged.items():
        day, status, start, end, original_start, original_end, title, category, note, location = key[:10]
        winning_event = key[11] is not None
        when = _capital(format_date(day))
        venue = _other_venue(location, data.default_venue)
        if status == CANCELLED:
            label = "Geannuleerd" if winning_event else "Geen training"
            lines = [f"{when}, normaal {format_hours(original_start, original_end)}."]
            heading = title or "Training gaat niet door"
        elif status == CHANGED:
            label = "Ander uur"
            lines = [f"{when}: {format_hours(start, end)} in plaats van {format_hours(original_start, original_end)}."]
            heading = title or "Training op een ander uur"
        else:
            label = CATEGORY_LABELS.get(category, "Activiteit")
            lines = [f"{when}, {format_hours(start, end)}, in plaats van de gewone training."]
            heading = title or "Activiteit"
        if venue and status != CANCELLED:
            lines.append(f"Locatie: {venue}.")
        if note:
            lines.append(note)
        items.append(
            UpcomingItem(
                day=day,
                kind=status,
                label=label,
                title=heading,
                lines=tuple(lines),
                audience=_audience(group_ids, groups, among=training_groups[day]),
            )
        )
    return items


def build_upcoming(groups: list[Group], data: ScheduleData, today: date) -> tuple[UpcomingItem, ...]:
    """Only what deviates in the coming 42 days: breaks that start later, one-off changes and new hours (§4.2b).

    A break that is already running is shown in the banner instead."""
    last = today + timedelta(days=UPCOMING_DAYS - 1)
    window = resolve_window(data, today, last)
    closures = [c for c in data.closures if today < c.start_date <= last and c.group_ids]
    items = [
        UpcomingItem(
            day=c.start_date,
            kind="closure",
            label="Geen training",
            title=c.title,
            lines=(_period(c.start_date, c.end_date), *([c.public_message] if c.public_message else ()))
            + _restart_lines(c, groups, data),
            audience=_audience(c.group_ids, groups),
        )
        for c in closures
    ]
    items += _session_items(groups, data, window.sessions)
    items += _hours_changes(groups, data, today, last)
    order = {"closure": 0, "hours": 1}
    return tuple(sorted(items, key=lambda i: (i.day, order.get(i.kind, 2), i.title, i.lines)))


def _groups() -> list[Group]:
    from .models import TrainingGroup

    return [Group(g.pk, g.short_name, g.age_label, g.note) for g in TrainingGroup.objects.all()]


def home_hours(now: datetime | None = None) -> tuple[GroupHours, ...]:
    """The home page's weekly table with the current, next or restart line per group."""
    now = now or clock.now()
    groups = _groups()
    data = load_for_search(now)
    statuses = {s.group_id: s for s in group_statuses([g.id for g in groups], now, data=data)}
    return build_weekly_hours(groups, data, clock.local_date(now), statuses)


def training_schedule(now: datetime | None = None) -> TrainingSchedule:
    """Everything the Training page shows about the schedule, from one load of the data."""
    now = now or clock.now()
    today = clock.local_date(now)
    groups = _groups()
    data = load_for_search(now)
    return TrainingSchedule(
        hours=build_weekly_hours(groups, data, today),
        breaks=build_breaks(groups, data, today),
        upcoming=build_upcoming(groups, data, today),
        upcoming_until=format_date(today + timedelta(days=UPCOMING_DAYS - 1)),
    )
