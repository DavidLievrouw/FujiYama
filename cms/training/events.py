"""Visible calendar events for the schedule engine (R4)."""

from datetime import date

from .schedule import EventData


def visible_events_between(from_date: date | None, to_date: date | None) -> tuple[EventData, ...]:
    """Visible calendar events in an inclusive range. The `CalendarEvent` model arrives with M5; until then there
    are no events, so the engine's precedence rule is exercised with explicit `EventData` in the tests."""
    return ()
