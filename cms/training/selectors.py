"""What consumers of the schedule ask: the current session, the next one, the restart after a break (R12, R29, R6).

All of them resolve through `schedule.resolve_window`; the request time is passed in once and compared as UTC
instants, never as wall-clock times."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import clock
from .schedule import ClosureSummary, ResolvedSession, ScheduleData, SlotData, load_schedule_data, resolve_window

CHUNK_DAYS = 56
MAX_CHUNKS = 400  # about 60 years; a guard against pathological data, never reached by real schedules


@dataclass(frozen=True)
class GroupStatus:
    """What the home page and the Training page show for one group at one moment."""

    group_id: int
    current: ResolvedSession | None
    next: ResolvedSession | None
    closure: ClosureSummary | None  # a break that covers today for this group
    restart: ResolvedSession | None  # first surviving session after the break; None = not known yet

    @property
    def restart_unknown(self) -> bool:
        return self.closure is not None and self.restart is None


def _is_current(session: ResolvedSession, now: datetime) -> bool:
    """Only with a known end; a session without an end time is never "in progress" (§9c.4)."""
    end = session.end_instant
    return not session.is_cancelled and end is not None and session.start_instant <= now < end


def _is_upcoming(session: ResolvedSession, now: datetime) -> bool:
    """Strictly after now; at the exact start it is still "next" only when it has no known end to be current by."""
    if session.is_cancelled:
        return False
    start = session.start_instant
    return start > now or (start == now and session.end_instant is None)


def _scan(data: ScheduleData, group_id: int, from_date: date, accept, *, to_date: date | None = None):
    """The first resolved session of a group on or after `from_date` that `accept` approves.

    Searches through the stored data, not a fixed number of weeks: it jumps over closures that block the group and
    stops once no stored date can influence the result any more."""
    slots = [s for s in data.slots if s.group_id == group_id]
    if not slots:
        return None
    closures = [c for c in data.closures if group_id in c.group_ids]
    last_influence = max(
        [from_date]
        + [o.date for o in data.overrides if group_id in o.group_ids]
        + [c.end_date for c in closures]
        + [s.valid_from for s in slots]
    )
    last_valid = None if any(s.valid_until is None for s in slots) else max(s.valid_until for s in slots)
    cursor = from_date
    for _ in range(MAX_CHUNKS):
        blocking = [c for c in closures if c.start_date <= cursor <= c.end_date]
        while blocking:
            cursor = max(c.end_date for c in blocking) + timedelta(days=1)
            blocking = [c for c in closures if c.start_date <= cursor <= c.end_date]
        if (last_valid is not None and cursor > last_valid) or (to_date is not None and cursor > to_date):
            return None
        window_end = min(cursor + timedelta(days=CHUNK_DAYS - 1), date.max - timedelta(days=1))
        if to_date is not None:
            window_end = min(window_end, to_date)
        window = resolve_window(data, cursor, window_end)
        for session in window.sessions:
            if session.group_id == group_id and accept(session):
                return session
        if window_end >= last_influence + timedelta(days=8) or window_end >= date.max - timedelta(days=1):
            return None
        cursor = window_end + timedelta(days=1)
    return None


def load_for_search(now: datetime) -> ScheduleData:
    return load_schedule_data(clock.local_date(now), None)


def current_session(group_id: int, now: datetime, *, data: ScheduleData | None = None) -> ResolvedSession | None:
    """The session in progress for a group (R29), using effective times after overrides and events."""
    data = data or load_for_search(now)
    today = clock.local_date(now)
    window = resolve_window(data, today - timedelta(days=1), today + timedelta(days=1))
    for session in window.sessions:
        if session.group_id == group_id and _is_current(session, now):
            return session
    return None


def next_session(group_id: int, now: datetime, *, data: ScheduleData | None = None) -> ResolvedSession | None:
    """The next non-cancelled session after now, which may be a replacement or an event-won session."""
    data = data or load_for_search(now)
    return _scan(data, group_id, clock.local_date(now), lambda s: _is_upcoming(s, now))


def _active_closure(data: ScheduleData, group_id: int, today: date) -> ClosureSummary | None:
    candidates = [c for c in data.closures if c.covers(today, group_id)]
    if not candidates:
        return None
    chosen = max(candidates, key=lambda c: (c.end_date, c.id or 0))
    return ClosureSummary(
        id=chosen.id,
        start_date=chosen.start_date,
        end_date=chosen.end_date,
        group_ids=tuple(sorted(chosen.group_ids)),
        title=chosen.title,
        public_message=chosen.public_message,
        show_on_calendar=chosen.show_on_calendar,
    )


def restart_session(group_id: int, now: datetime, *, data: ScheduleData | None = None) -> ResolvedSession | None:
    """The first surviving session after the break that covers today (R6): later or overlapping closures and
    cancellations are skipped, changed and replaced sessions count and independent events do not."""
    data = data or load_for_search(now)
    today = clock.local_date(now)
    closure = _active_closure(data, group_id, today)
    if closure is None:
        return None
    return restart_after(group_id, closure.end_date, data)


def restart_after(group_id: int, last_closed_day: date, data: ScheduleData) -> ResolvedSession | None:
    """The first surviving session after a break that ends on `last_closed_day` (R6), also for a future break."""
    return _scan(data, group_id, last_closed_day + timedelta(days=1), lambda s: not s.is_cancelled)


def weekly_slots(data: ScheduleData, group_id: int, on: date) -> list[SlotData]:
    """The recurring slots of a group that are valid on a date, in weekday and time order."""
    valid = [
        s
        for s in data.slots
        if s.group_id == group_id and s.valid_from <= on and (s.valid_until is None or on <= s.valid_until)
    ]
    return sorted(valid, key=lambda s: (s.weekday, s.start, s.end, s.id or 0))


def group_statuses(
    group_ids: list[int], now: datetime | None = None, *, data: ScheduleData | None = None
) -> list[GroupStatus]:
    """Current, next and restart for every group, from one load of the data and one captured time."""
    now = now or clock.now()
    data = data or load_for_search(now)
    today = clock.local_date(now)
    statuses = []
    for group_id in group_ids:
        closure = _active_closure(data, group_id, today)
        statuses.append(
            GroupStatus(
                group_id=group_id,
                current=current_session(group_id, now, data=data),
                next=next_session(group_id, now, data=data),
                closure=closure,
                restart=restart_session(group_id, now, data=data) if closure else None,
            )
        )
    return statuses
