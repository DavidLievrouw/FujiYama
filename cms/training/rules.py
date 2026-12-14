"""Validation of the schedule records (R5, R6, R30, R44, §9c.5).

Every function returns a list of `Problem`s with a Dutch message; the forms turn them into field or form errors. The
functions work on the plain data classes of `schedule.py`, so the same rules protect create, edit, delete, restore
and "Wijzig vanaf datum". Nothing here writes to the database."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from . import clock
from .constants import WEEKDAY_NAMES, OverrideKind, format_date, format_time
from .schedule import (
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

CATEGORIES_NEEDED = "Kies het soort activiteit."


@dataclass(frozen=True)
class Problem:
    message: str
    field: str | None = None


def _times(start: time | None, end: time | None, start_field: str, end_field: str) -> list[Problem]:
    if start is not None and end is not None and end <= start:
        return [Problem("Het einde moet later zijn dan het begin.", end_field)]
    return []


def _skipped_hour(weekday: int, at: time | None) -> bool:
    """Sunday 02:00-02:59 does not exist once a year, when the clocks go forward."""
    return weekday == 6 and at is not None and time(2) <= at < time(3)


# --- weekly slots -------------------------------------------------------------------------------------------------


def history(slot: SlotData, now: datetime) -> frozenset:
    """The occurrences of a slot that have started: they are history and may never change (R30)."""
    today = clock.local_date(now)
    last = min(slot.valid_until or today, today)
    day = slot.valid_from + timedelta(days=(slot.weekday - slot.valid_from.weekday()) % 7)
    found = set()
    while day <= last:
        if instant(day, slot.start) <= now:
            found.add((day, slot.group_id, slot.start, slot.end, slot.venue))
        day += timedelta(days=7)
    return frozenset(found)


def has_history(slot: SlotData, now: datetime) -> bool:
    return bool(history(slot, now))


def _overlap(first: SlotData, second: SlotData) -> bool:
    if first.group_id != second.group_id or first.weekday != second.weekday:
        return False
    far = date.max
    return (
        first.valid_from <= (second.valid_until or far)
        and second.valid_from <= (first.valid_until or far)
        and first.start < second.end
        and second.start < first.end
    )


def _eligible(slots: Sequence[SlotData], override: OverrideData) -> bool:
    return any(s.group_id in override.group_ids and s.occurs_on(override.date) for s in slots)


def _dependency_problems(
    before: Sequence[SlotData], after: Sequence[SlotData], overrides: Sequence[OverrideData], today: date
) -> list[Problem]:
    """A future one-off must keep at least one group that trains on its date (R5)."""
    problems = []
    for override in overrides:
        if override.date >= today and _eligible(before, override) and not _eligible(after, override):
            problems.append(
                Problem(
                    f"Er is een wijziging gepland op {format_date(override.date)} die deze aanpassing nodig heeft. "
                    "Verwijder of verplaats die wijziging eerst."
                )
            )
    return problems


def _describe(slot: SlotData) -> str:
    return f"{WEEKDAY_NAMES[slot.weekday]} {format_time(slot.start)}-{format_time(slot.end)}"


def _slot_shape_problems(new: SlotData, old: SlotData | None, others: Sequence[SlotData], now: datetime):
    """Hours, history and overlap of one slot; `old` is the stored version it replaces (None = a new slot)."""
    problems = _times(new.start, new.end, "start_time", "end_time")
    if new.valid_until is not None and new.valid_until < new.valid_from:
        problems.append(Problem("De laatste dag mag niet vóór de eerste dag liggen.", "valid_until"))
    for field, value in (("start_time", new.start), ("end_time", new.end)):
        if _skipped_hour(new.weekday, value):
            problems.append(Problem("Dit uur bestaat één keer per jaar niet (zomertijd). Kies een ander uur.", field))
    if problems:
        return problems

    if old is None:
        if has_history(new, now):
            problems.append(
                Problem(
                    "Een nieuw trainingsuur kan niet met terugwerkende kracht beginnen. "
                    "Kies een eerste dag waarop de training nog niet is begonnen.",
                    "valid_from",
                )
            )
    elif history(new, now) != history(old, now):
        problems.append(
            Problem(
                "Dit trainingsuur heeft al plaatsgevonden en het verleden verandert niet. "
                "Gebruik 'Wijzig vanaf datum' om het uur vanaf een latere datum aan te passen."
            )
        )

    clash = next((other for other in others if _overlap(new, other)), None)
    if clash is not None:
        problems.append(Problem(f"Dit overlapt met een ander trainingsuur van dezelfde groep ({_describe(clash)})."))
    return problems


def slot_problems(
    new: SlotData,
    old: SlotData | None,
    *,
    others: Sequence[SlotData],
    overrides: Sequence[OverrideData],
    now: datetime,
) -> list[Problem]:
    """Problems of saving `new` in place of `old` (None = a new slot). `others` are all other stored slots."""
    problems = _slot_shape_problems(new, old, others, now)
    if problems:
        return problems
    before = [*others, *([old] if old else [])]
    return _dependency_problems(before, [*others, new], overrides, clock.local_date(now))


def slot_deletion_problems(
    old: SlotData, *, others: Sequence[SlotData], overrides: Sequence[OverrideData], now: datetime
) -> list[Problem]:
    if has_history(old, now):
        return [
            Problem(
                "Dit trainingsuur heeft al plaatsgevonden en kan niet verwijderd worden. "
                "Stop het door 'Geldig tot en met' in te vullen, of gebruik 'Wijzig vanaf datum'."
            )
        ]
    return _dependency_problems([*others, old], list(others), overrides, clock.local_date(now))


def change_from_date_problems(
    old: SlotData,
    new: SlotData,
    effective: date,
    *,
    others: Sequence[SlotData],
    overrides: Sequence[OverrideData],
    now: datetime,
) -> list[Problem]:
    """R30: the old hours end the day before `effective`; `new` takes over from that day on."""
    today = clock.local_date(now)
    if effective < today:
        return [Problem("De ingangsdatum mag niet in het verleden liggen.", "effective_date")]
    if effective <= old.valid_from:
        return [
            Problem(
                "Dit trainingsuur is nog niet begonnen. Pas het gewoon aan via 'Trainingsuren'.",
                "effective_date",
            )
        ]
    if old.valid_until is not None and old.valid_until < effective:
        return [Problem("Dit trainingsuur loopt al af vóór die datum.", "effective_date")]
    ended = replace(old, valid_until=effective - timedelta(days=1))
    if history(ended, now) != history(old, now):
        return [
            Problem(
                "Op die datum is de training al begonnen. Kies een latere datum.",
                "effective_date",
            )
        ]
    problems = _slot_shape_problems(new, None, [*others, ended], now)
    if problems:
        return problems
    # The old hours and the new ones together replace the stored slot, so judge the one-offs on both at once.
    return _dependency_problems([*others, old], [*others, ended, new], overrides, today)


# --- closures -----------------------------------------------------------------------------------------------------


def closure_problems(
    new: ClosureData, *, slots: Sequence[SlotData], overrides: Sequence[OverrideData]
) -> list[Problem]:
    problems = []
    if not new.group_ids:
        problems.append(Problem("Kies minstens één groep.", "groups"))
    if new.end_date < new.start_date:
        problems.append(Problem("De laatste dag mag niet vóór de eerste dag liggen.", "end_date"))
    if problems:
        return problems
    for override in overrides:
        if not (new.start_date <= override.date <= new.end_date):
            continue
        shared = override.group_ids & new.group_ids
        if any(s.group_id in shared and s.occurs_on(override.date) for s in slots):
            problems.append(
                Problem(
                    f"Er is al een wijziging van de training op {format_date(override.date)}. "
                    "Verwijder die eerst, of laat die dag buiten de periode."
                )
            )
    return problems


# --- one-off changes ----------------------------------------------------------------------------------------------


def override_problems(
    new: OverrideData,
    *,
    slots: Sequence[SlotData],
    closures: Sequence[ClosureData],
    has_venue: bool,
) -> list[Problem]:
    problems = []
    if not new.group_ids:
        return [Problem("Kies minstens één groep.", "groups")]

    if new.kind == OverrideKind.CANCELLED:
        for field, filled in (
            ("start_time", new.start),
            ("end_time", new.end),
            ("category", new.category),
            ("title", new.title),
        ):
            if filled:
                problems.append(Problem("Dit hoort niet bij een training die niet doorgaat. Maak het leeg.", field))
        if has_venue:
            problems.append(Problem("Een training die niet doorgaat heeft geen andere locatie. Maak die leeg."))
    elif new.kind == OverrideKind.CHANGED:
        if new.start is None:
            problems.append(Problem("Vul het nieuwe begin in.", "start_time"))
        if new.end is None:
            problems.append(Problem("Vul het nieuwe einde in.", "end_time"))
        if new.category:
            problems.append(Problem("Het soort activiteit hoort alleen bij een vervanging. Maak het leeg.", "category"))
    elif new.kind == OverrideKind.REPLACED:
        if (new.start is None) != (new.end is None):
            problems.append(
                Problem("Vul begin én einde in, of laat beide leeg om de gewone uren te houden.", "end_time")
            )
        if not new.category:
            problems.append(Problem(CATEGORIES_NEEDED, "category"))
    if new.kind != OverrideKind.CANCELLED:
        problems += _times(new.start, new.end, "start_time", "end_time")
    for field, value in (("start_time", new.start), ("end_time", new.end)):
        if value is not None and is_nonexistent(new.date, value):
            problems.append(
                Problem("Dit uur bestaat die dag niet (overgang naar zomertijd). Kies een ander uur.", field)
            )
    if problems:
        return problems

    training_groups = {s.group_id for s in slots if s.occurs_on(new.date)}
    chosen = new.group_ids & training_groups
    if not chosen:
        return [Problem("Op deze dag is er geen training voor de gekozen groep.", "date")]
    for closure in closures:
        if any(closure.covers(new.date, group_id) for group_id in chosen):
            return [
                Problem(
                    f"Deze datum valt in een periode zonder training ({closure.title}). "
                    "Voeg een activiteit toe in de kalender.",
                    "date",
                )
            ]
    return []


def training_dates(
    slots: Sequence[SlotData], closures: Sequence[ClosureData], start: date, *, weeks: int = 20
) -> list[tuple[date, frozenset[int]]]:
    """The upcoming days on which at least one group really trains, with those groups (§6b date list)."""
    found = []
    for offset in range(weeks * 7):
        day = start + timedelta(days=offset)
        groups = {
            s.group_id for s in slots if s.occurs_on(day) and not any(c.covers(day, s.group_id) for c in closures)
        }
        if groups:
            found.append((day, frozenset(groups)))
    return found


# --- calendar activities ------------------------------------------------------------------------------------------


def event_problems(new: EventData) -> list[Problem]:
    """One date, a required start and an optional later end on the same date (R40, R43)."""
    if not new.group_ids:
        return [Problem("Kies minstens één groep.", "groups")]
    problems = _times(new.start, new.end, "start_time", "end_time")
    for field, value in (("start_time", new.start), ("end_time", new.end)):
        if value is not None and is_nonexistent(new.date, value):
            problems.append(
                Problem("Dit uur bestaat die dag niet (overgang naar zomertijd). Kies een ander uur.", field)
            )
    return problems


def ambiguous_event_problems(data: ScheduleData, dates: Iterable[date]) -> list[Problem]:
    """§9c.5: at most one visible activity may take over a replaced training for a group (R4). `data` holds the
    state after the change; `dates` are the days the change can affect."""
    plain = replace(data, events=())
    for day in sorted(set(dates)):
        events = [e for e in data.events if e.date == day]
        if len(events) < 2:
            continue
        for session in resolve_window(plain, day, day).sessions:
            if session.status != REPLACED:
                continue
            matching = [e for e in events if e.start == session.start and session.group_id in e.group_ids]
            if len(matching) > 1:
                titles = " en ".join(f"'{e.title}'" for e in sorted(matching, key=lambda e: (e.title, e.id or 0)))
                return [
                    Problem(
                        f"Op {format_date(day)} om {format_time(session.start)} vervangen {titles} dezelfde training. "
                        "Kies een ander beginuur voor één van die activiteiten, of verberg er één."
                    )
                ]
    return []
