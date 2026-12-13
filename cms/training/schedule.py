"""The schedule engine: one resolver for the weekly hours, closures, one-off changes and events (R4-R6, §4.2, §9c.4).

`sessions_between` is the single source of truth. Everything else (Training page, home page, calendar) calls it or
the selectors in `selectors.py`; nothing computes hours itself. The resolver is a pure function over plain data
(`resolve_window`), so it is tested without a database; `load_schedule_data` fills that data from the models."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from .constants import BRUSSELS, UTC, OverrideKind
from .venue import Venue, club_venue

NORMAL, CANCELLED, CHANGED, REPLACED = "normal", "cancelled", "changed", "replaced"
SOURCE_NONE, SOURCE_OVERRIDE, SOURCE_EVENT = "none", "override", "event"


@dataclass(frozen=True)
class SlotData:
    id: int | None
    group_id: int
    weekday: int
    start: time
    end: time
    valid_from: date
    valid_until: date | None
    venue: Venue | None = None  # explicit venue; None follows the club default

    def occurs_on(self, value: date) -> bool:
        return (
            value.weekday() == self.weekday
            and self.valid_from <= value
            and (self.valid_until is None or value <= self.valid_until)
        )


@dataclass(frozen=True)
class ClosureData:
    id: int | None
    title: str
    start_date: date
    end_date: date
    group_ids: frozenset[int]
    public_message: str = ""
    show_on_calendar: bool = True

    def covers(self, value: date, group_id: int) -> bool:
        return self.start_date <= value <= self.end_date and group_id in self.group_ids


@dataclass(frozen=True)
class OverrideData:
    id: int | None
    date: date
    group_ids: frozenset[int]
    kind: str
    start: time | None = None
    end: time | None = None
    category: str = ""
    title: str = ""
    text: str = ""
    venue: Venue | None = None  # explicitly changed venue
    snapshot: Venue = Venue()  # club default when the change was created (R45)
    show_on_calendar: bool = True


@dataclass(frozen=True)
class EventData:
    """A visible calendar event. The `CalendarEvent` model (M5) feeds this through `events.visible_events_between`."""

    id: int
    date: date
    start: time
    end: time | None
    group_ids: frozenset[int]
    title: str
    category: str = ""
    text: str = ""
    cancelled: bool = False
    venue: Venue | None = None


@dataclass(frozen=True)
class ScheduleData:
    slots: tuple[SlotData, ...] = ()
    closures: tuple[ClosureData, ...] = ()
    overrides: tuple[OverrideData, ...] = ()
    events: tuple[EventData, ...] = ()
    default_venue: Venue = Venue()


@dataclass(frozen=True)
class ResolvedSession:
    slot_id: int | None
    group_id: int
    date: date
    original_start: time
    original_end: time
    start: time
    end: time | None
    location: Venue
    status: str
    title: str = ""
    category: str | None = None
    note: str = ""
    override_id: int | None = None
    winning_event_id: int | None = None
    show_on_calendar: bool = False
    calendar_source: str = SOURCE_NONE

    @property
    def start_instant(self) -> datetime:
        return instant(self.date, self.start)

    @property
    def end_instant(self) -> datetime | None:
        return instant(self.date, self.end) if self.end is not None else None

    @property
    def is_cancelled(self) -> bool:
        return self.status == CANCELLED


@dataclass(frozen=True)
class ClosureSummary:
    id: int | None
    start_date: date
    end_date: date
    group_ids: tuple[int, ...]
    title: str
    public_message: str
    show_on_calendar: bool


@dataclass(frozen=True)
class ScheduleWindow:
    sessions: tuple[ResolvedSession, ...]
    closures: tuple[ClosureSummary, ...]


def instant(value: date, at: time) -> datetime:
    """The UTC instant of a local date and time. An ambiguous autumn time is its first occurrence (fold=0)."""
    return datetime.combine(value, at, tzinfo=BRUSSELS).astimezone(UTC)


def is_nonexistent(value: date, at: time) -> bool:
    """True for a local time that is skipped when the clocks go forward in spring."""
    naive = datetime.combine(value, at)
    return instant(value, at).astimezone(BRUSSELS).replace(tzinfo=None) != naive


def _days(from_date: date, to_date: date) -> Iterable[date]:
    for offset in range((to_date - from_date).days + 1):
        yield from_date + timedelta(days=offset)


def _apply_override(session: ResolvedSession, override: OverrideData, slot: SlotData, data: ScheduleData):
    # A one-off keeps the venue it was announced with: its own, the slot's explicit one, or the creation snapshot.
    location = override.venue or slot.venue or override.snapshot or data.default_venue
    source = SOURCE_OVERRIDE if override.show_on_calendar else SOURCE_NONE
    common = {
        "location": location,
        "override_id": override.id,
        "show_on_calendar": override.show_on_calendar,
        "calendar_source": source,
        "title": override.title,
        "note": override.text,
    }
    if override.kind == OverrideKind.CANCELLED:
        return replace(session, status=CANCELLED, **common)
    start, end = (override.start, override.end) if override.start and override.end else (session.start, session.end)
    if override.kind == OverrideKind.CHANGED:
        return replace(session, status=CHANGED, start=start, end=end, **common)
    return replace(session, status=REPLACED, start=start, end=end, category=override.category or None, **common)


def _apply_event(session: ResolvedSession, events: Sequence[EventData]) -> ResolvedSession:
    """R4: an event on the same date and start time wins, for the groups it covers only."""
    matching = [e for e in events if e.start == session.start and session.group_id in e.group_ids]
    if not matching:
        return session
    event = min(matching, key=lambda candidate: candidate.id)
    return replace(
        session,
        status=CANCELLED if event.cancelled else REPLACED,
        start=event.start,
        end=event.end,
        location=event.venue or session.location,
        title=event.title,
        category=event.category or None,
        note=event.text,
        winning_event_id=event.id,
        calendar_source=SOURCE_EVENT,
    )


def resolve_window(data: ScheduleData, from_date: date, to_date: date) -> ScheduleWindow:
    """Steps 1-5 of §4.2 for an inclusive date range, over plain data."""
    if to_date < from_date:
        raise ValueError("The end of the range is before its start.")
    slots_by_weekday: dict[int, list[SlotData]] = defaultdict(list)
    for slot in data.slots:
        slots_by_weekday[slot.weekday].append(slot)
    overrides = {o.date: o for o in data.overrides if from_date <= o.date <= to_date}
    events_by_date: dict[date, list[EventData]] = defaultdict(list)
    for event in data.events:
        events_by_date[event.date].append(event)

    sessions = []
    for day in _days(from_date, to_date):
        override = overrides.get(day)
        for slot in slots_by_weekday.get(day.weekday(), ()):
            if not slot.occurs_on(day):
                continue
            if any(closure.covers(day, slot.group_id) for closure in data.closures):
                continue
            session = ResolvedSession(
                slot_id=slot.id,
                group_id=slot.group_id,
                date=day,
                original_start=slot.start,
                original_end=slot.end,
                start=slot.start,
                end=slot.end,
                location=slot.venue or data.default_venue,
                status=NORMAL,
            )
            if override is not None and slot.group_id in override.group_ids:
                session = _apply_override(session, override, slot, data)
                if session.status == REPLACED:
                    session = _apply_event(session, events_by_date.get(day, ()))
            sessions.append(session)
    sessions.sort(key=lambda s: (s.date, s.start, s.group_id, s.slot_id or 0))

    closures = sorted(
        (
            ClosureSummary(
                id=c.id,
                start_date=c.start_date,
                end_date=c.end_date,
                group_ids=tuple(sorted(c.group_ids)),
                title=c.title,
                public_message=c.public_message,
                show_on_calendar=c.show_on_calendar,
            )
            for c in data.closures
            if c.start_date <= to_date and c.end_date >= from_date
        ),
        key=lambda c: (c.start_date, c.title, c.id or 0),
    )
    return ScheduleWindow(sessions=tuple(sessions), closures=tuple(closures))


def load_schedule_data(
    from_date: date | None = None, to_date: date | None = None, events: Sequence[EventData] | None = None
) -> ScheduleData:
    """The stored schedule as plain data. Bounds are optional: without them everything is loaded."""
    from .events import visible_events_between
    from .models import ClosurePeriod, SessionOverride, TrainingSlot

    slots = TrainingSlot.objects.all()
    closures = ClosurePeriod.objects.all()
    overrides = SessionOverride.objects.all()
    if to_date is not None:
        slots = slots.filter(valid_from__lte=to_date)
        closures = closures.filter(start_date__lte=to_date)
        overrides = overrides.filter(date__lte=to_date)
    if from_date is not None:
        slots = slots.exclude(valid_until__lt=from_date)
        closures = closures.filter(end_date__gte=from_date)
        overrides = overrides.filter(date__gte=from_date)

    def members(model, instances):
        field = model._meta.get_field("groups")
        through = field.remote_field.through
        rows = through.objects.filter(**{f"{field.m2m_field_name()}__in": [i.pk for i in instances]}).values_list(
            f"{field.m2m_field_name()}_id", f"{field.m2m_reverse_field_name()}_id"
        )
        grouped: dict[int, set[int]] = defaultdict(set)
        for owner, group in rows:
            grouped[owner].add(group)
        return grouped

    closure_list = list(closures)
    override_list = list(overrides)
    closure_groups = members(ClosurePeriod, closure_list)
    override_groups = members(SessionOverride, override_list)
    if events is None:
        events = visible_events_between(from_date, to_date)
    return ScheduleData(
        slots=tuple(
            SlotData(
                id=s.pk,
                group_id=s.group_id,
                weekday=s.weekday,
                start=s.start_time,
                end=s.end_time,
                valid_from=s.valid_from,
                valid_until=s.valid_until,
                venue=s.explicit_venue,
            )
            for s in slots
        ),
        closures=tuple(
            ClosureData(
                id=c.pk,
                title=c.title,
                start_date=c.start_date,
                end_date=c.end_date,
                group_ids=frozenset(closure_groups[c.pk]),
                public_message=c.public_message,
                show_on_calendar=c.show_on_calendar,
            )
            for c in closure_list
        ),
        overrides=tuple(
            OverrideData(
                id=o.pk,
                date=o.date,
                group_ids=frozenset(override_groups[o.pk]),
                kind=o.kind,
                start=o.start_time,
                end=o.end_time,
                category=o.category,
                title=o.title,
                text=o.text,
                venue=o.explicit_venue,
                snapshot=o.snapshot_venue,
                show_on_calendar=o.show_on_calendar,
            )
            for o in override_list
        ),
        events=tuple(events),
        default_venue=club_venue(),
    )


def sessions_between(from_date: date, to_date: date, *, events: Sequence[EventData] | None = None) -> ScheduleWindow:
    """Resolved sessions and overlapping closures for an inclusive date range."""
    if to_date < from_date:
        raise ValueError("The end of the range is before its start.")
    return resolve_window(load_schedule_data(from_date, to_date, events), from_date, to_date)
