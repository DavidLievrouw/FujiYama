"""What the Training page and the home page show, built from the schedule engine (§4.2, R6, R12, R29).

Templates only render these values. Sessions, breaks, restarts and the current/next training all come from
`schedule.resolve_window` and the selectors; nothing here computes hours a second time. The builders take plain
data, so they are tested without a database; `home_hours` and `training_schedule` load that data for a request."""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from . import clock
from .constants import WEEKDAY_NAMES, ActivityCategory, format_date, format_hours, format_short_date
from .schedule import (
    CANCELLED,
    CHANGED,
    REPLACED,
    SOURCE_EVENT,
    SOURCE_OVERRIDE,
    ClosureData,
    ResolvedSession,
    ScheduleData,
    resolve_window,
)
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
LIMITED = "Beperkte training"  # some groups have no training, the others still train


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
    audience: str  # the groups that still train during the break, when there are any
    label: str = "Geen training"
    off: bool = True  # no training at all: shown in red


@dataclass(frozen=True)
class DateBlock:
    number: int
    month: str  # "dec"
    weekday: str  # "za"


@dataclass(frozen=True)
class UpcomingItem:
    day: date
    kind: str  # "closure", "cancelled", "limited", "changed", "replaced" or "hours"
    label: str
    title: str
    lines: tuple[str, ...]
    audience: str = ""  # the groups the item is for, when it is not for everyone
    off: bool = False  # no training at all: shown in red
    map_url: str = ""  # a map of another venue than the club's own
    start: time | None = None  # for sorting in the calendar
    source: str = ""  # "closure", "override" or "event", for a stable sort in the calendar
    source_id: int = 0
    end_day: date | None = None  # the last day of a period (a closure), when it is not `day`

    @property
    def day_number(self) -> int:
        return self.day.day

    @property
    def month(self) -> str:
        return MONTHS[self.day.month - 1]

    @property
    def date_blocks(self) -> tuple[DateBlock, ...]:
        """The date block: one day, or the first and the last day of a period."""
        days = (self.day,) if self.end_day in (None, self.day) else (self.day, self.end_day)
        return tuple(DateBlock(d.day, MONTHS[d.month - 1], WEEKDAY_NAMES[d.weekday()][:2]) for d in days)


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


def _names(groups: list[Group]) -> str:
    return " en ".join(g.name for g in groups)


def _lower_names(groups: list[Group]) -> str:
    return " en ".join(g.name.lower() for g in groups)


def _audience(group_ids, groups: list[Group], among: set[int] | None = None) -> str:
    """The groups an item is for ('Junioren') when it concerns only some of them (R5); empty when it concerns them all.

    Badges always name who an item applies to, never who it leaves out."""
    among = among if among is not None else {g.id for g in groups}
    concerned = [g for g in groups if g.id in group_ids]
    if not concerned or {g.id for g in concerned} >= among:
        return ""
    return _names(concerned)


def _period(start: date, end: date, closed: list[Group] | None = None) -> str:
    who = f" voor de {_lower_names(closed)}" if closed else ""
    if start == end:
        return f"Geen training{who} op {format_date(start)}."
    return f"Geen training{who} van {format_date(start)} tot en met {format_date(end)}."


def _still_training(closure: ClosureData, groups: list[Group], data: ScheduleData) -> list[Group]:
    """The groups outside a break that have at least one training during it."""
    window = resolve_window(data, closure.start_date, closure.end_date)
    training = {s.group_id for s in window.sessions if s.status != CANCELLED and s.group_id not in closure.group_ids}
    return [g for g in groups if g.id in training]


def _closure_texts(closure: ClosureData, groups: list[Group], data: ScheduleData):
    """Label, red or not, badge, period line and restart lines of a break, full or for some groups only."""
    others = _still_training(closure, groups, data)
    if not others:
        period = _period(closure.start_date, closure.end_date)
        return "Geen training", True, "", period, _restart_lines(closure, groups, data)
    closed = [g for g in groups if g.id in closure.group_ids]
    return (
        LIMITED,
        False,
        _names(others),
        _period(closure.start_date, closure.end_date, closed),
        _restart_lines(closure, groups, data, per_group=True),
    )


def _session_line(session: ResolvedSession) -> str:
    """'woensdag 16/12, 19:30 – 21:00', with the title first for a replacement."""
    when = f"{format_short_date(session.date)}, {format_hours(session.start, session.end)}"
    return f"{session.title}, {when}" if session.status == REPLACED and session.title else when


def _restart_lines(
    closure: ClosureData, groups: list[Group], data: ScheduleData, *, per_group: bool = False
) -> tuple[str, ...]:
    """One line when every group restarts together; one line per group otherwise or on request (R6)."""
    with_slots = {s.group_id for s in data.slots}
    concerned = [g for g in groups if g.id in closure.group_ids and g.id in with_slots]
    restarts = {g.id: restart_after(g.id, closure.end_date, data) for g in concerned}
    days = {r.date if r else None for r in restarts.values()}
    if not concerned or (days == {None} and not per_group):
        return (UNKNOWN_NEXT,)
    if len(days) == 1 and not per_group:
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
    notices = []
    for c in active:
        label, off, audience, period, restarts = _closure_texts(c, groups, data)
        notices.append(
            BreakNotice(
                title=c.title,
                period=period,
                message=c.public_message,
                restarts=restarts,
                audience=audience,
                label=label,
                off=off,
            )
        )
    return tuple(notices)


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


def _overlaps(session: ResolvedSession, start, end) -> bool:
    if session.end is None or end is None:
        return session.start == start
    return session.start < end and start < session.end


def _limited_item(day, when, title, note, cancelled, still, groups) -> UpcomingItem:
    """A training that some groups miss while the others train at that time: named after who still trains."""
    remaining = [g for g in groups if g.id in {s.group_id for s in still}]
    hours = {(s.start, s.end) for s in still}
    lines = [f"{when}, {format_hours(*next(iter(hours)))}." if len(hours) == 1 else f"{when}."]
    lines.append(f"Geen training voor de {_lower_names([g for g in groups if g.id in cancelled])}.")
    if note:
        lines.append(note)
    return UpcomingItem(
        day=day,
        kind="limited",
        label=LIMITED,
        title=title or f"Training voor de {_lower_names(remaining)}",
        lines=tuple(lines),
        audience=_names(remaining),
    )


def session_items(groups: list[Group], data: ScheduleData, sessions, include=None) -> list[UpcomingItem]:
    """Cancelled, changed and replaced trainings; identical ones of several groups become one item.

    `include` limits which sessions get an item (the calendar shows only visible one-off changes); all sessions still
    count to know which groups train that day."""
    training_groups: dict[date, set[int]] = defaultdict(set)
    held: dict[date, list[ResolvedSession]] = defaultdict(list)
    merged: dict[tuple, set[int]] = {}
    for session in sessions:
        training_groups[session.date].add(session.group_id)
        if session.status != CANCELLED:
            held[session.date].append(session)
        if session.status not in (CANCELLED, CHANGED, REPLACED) or (include is not None and not include(session)):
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
            still = [s for s in held[day] if s.group_id not in group_ids and _overlaps(s, original_start, original_end)]
            if still:
                items.append(
                    replace(
                        _limited_item(day, when, title, note, group_ids, still, groups),
                        start=original_start,
                        source=SOURCE_OVERRIDE,
                        source_id=key[10] or 0,
                    )
                )
                continue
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
                off=status == CANCELLED,
                map_url=location.map_url if venue and status != CANCELLED else "",
                start=original_start if status == CANCELLED else start,
                source=SOURCE_EVENT if winning_event else SOURCE_OVERRIDE,
                source_id=(key[11] if winning_event else key[10]) or 0,
            )
        )
    return items


def closure_item(closure: ClosureData, groups: list[Group], data: ScheduleData) -> UpcomingItem:
    label, off, audience, period, restarts = _closure_texts(closure, groups, data)
    message = (closure.public_message,) if closure.public_message else ()
    return UpcomingItem(
        day=closure.start_date,
        kind="closure",
        label=label,
        title=closure.title,
        lines=(period, *message, *restarts),
        audience=audience,
        off=off,
        source="closure",
        source_id=closure.id or 0,
        end_day=closure.end_date,
    )


def build_upcoming(groups: list[Group], data: ScheduleData, today: date) -> tuple[UpcomingItem, ...]:
    """Only what deviates in the coming 42 days: breaks that start later, one-off changes and new hours (§4.2b).

    A break that is already running is shown in the banner instead."""
    last = today + timedelta(days=UPCOMING_DAYS - 1)
    window = resolve_window(data, today, last)
    closures = [c for c in data.closures if today < c.start_date <= last and c.group_ids]
    items = [closure_item(c, groups, data) for c in closures]
    items += session_items(groups, data, window.sessions)
    items += _hours_changes(groups, data, today, last)
    order = {"closure": 0, "hours": 1}
    return tuple(sorted(items, key=lambda i: (i.day, order.get(i.kind, 2), i.title, i.lines)))


def load_groups() -> list[Group]:
    from .models import TrainingGroup

    return [Group(g.pk, g.short_name, g.age_label, g.note) for g in TrainingGroup.objects.all()]


def home_hours(now: datetime | None = None) -> tuple[GroupHours, ...]:
    """The home page's weekly table with the current, next or restart line per group."""
    now = now or clock.now()
    groups = load_groups()
    data = load_for_search(now)
    statuses = {s.group_id: s for s in group_statuses([g.id for g in groups], now, data=data)}
    return build_weekly_hours(groups, data, clock.local_date(now), statuses)


def training_schedule(now: datetime | None = None) -> TrainingSchedule:
    """Everything the Training page shows about the schedule, from one load of the data."""
    now = now or clock.now()
    today = clock.local_date(now)
    groups = load_groups()
    data = load_for_search(now)
    return TrainingSchedule(
        hours=build_weekly_hours(groups, data, today),
        breaks=build_breaks(groups, data, today),
        upcoming=build_upcoming(groups, data, today),
        upcoming_until=format_date(today + timedelta(days=UPCOMING_DAYS - 1)),
    )
