"""Visible calendar events for the schedule engine (R4)."""

from collections import defaultdict
from datetime import date

from .schedule import EventData


def visible_events_between(from_date: date | None, to_date: date | None) -> tuple[EventData, ...]:
    """Visible calendar activities in an inclusive range; open bounds load everything on that side. Cancelled
    activities are included: they stay visible and still win over a matching replacement (R33)."""
    from club_calendar.models import CalendarEvent

    events = CalendarEvent.objects.filter(visible=True)
    if from_date is not None:
        events = events.filter(date__gte=from_date)
    if to_date is not None:
        events = events.filter(date__lte=to_date)
    event_list = list(events)
    field = CalendarEvent._meta.get_field("groups")
    owner, member = field.m2m_field_name(), field.m2m_reverse_field_name()
    rows = field.remote_field.through.objects.filter(**{f"{owner}__in": [e.pk for e in event_list]})
    groups: dict[int, set[int]] = defaultdict(set)
    for event_id, group_id in rows.values_list(f"{owner}_id", f"{member}_id"):
        groups[event_id].add(group_id)
    return tuple(
        EventData(
            id=e.pk,
            date=e.date,
            start=e.start_time,
            end=e.end_time,
            group_ids=frozenset(groups[e.pk]),
            title=e.title,
            category=e.category,
            text=e.description,
            cancelled=e.cancelled,
            venue=e.venue,
        )
        for e in event_list
    )
