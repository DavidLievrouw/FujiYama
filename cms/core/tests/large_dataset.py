"""A club-sized-for-years dataset for the query-count and engine-timing tests (M8, R62). Test database only."""

import hashlib
from datetime import date, datetime, time, timedelta

from club_calendar.models import CalendarEvent
from contact.models import ContactMessage
from core.models import Trainer
from training.constants import UTC, ActivityCategory, OverrideKind
from training.models import ClosurePeriod, FaqItem, SessionOverride, TrainingGroup, TrainingSlot

FIRST_DAY = date(2024, 1, 1)
EVENTS = 600
CLOSURES = 60
OVERRIDES = 200
FAQ_ITEMS = 30
TRAINERS = 20
MESSAGES = 5000
SPAN_DAYS = 5 * 365


def build_large_dataset():
    """Five years of activities, closures and one-off changes around the training hours, plus the long lists."""
    groups = list(TrainingGroup.objects.all())
    for group in groups:
        for weekday, start, end in ((2, time(19, 30), time(21)), (4, time(20), time(21, 30))):
            TrainingSlot.objects.create(
                group=group, weekday=weekday, start_time=start, end_time=end, valid_from=FIRST_DAY
            )

    categories = [category.value for category in ActivityCategory]
    events = [
        CalendarEvent(
            title=f"Activiteit {index}",
            category=categories[index % len(categories)],
            date=FIRST_DAY + timedelta(days=(index * SPAN_DAYS) // EVENTS),
            start_time=time(10 + index % 8),
            description="Een korte uitleg bij deze activiteit.",
        )
        for index in range(EVENTS)
    ]
    CalendarEvent.objects.bulk_create(events)
    through = CalendarEvent.groups.through
    through.objects.bulk_create(
        through(calendarevent_id=event.pk, traininggroup_id=group.pk)
        for event in CalendarEvent.objects.filter(title__startswith="Activiteit ")
        for group in groups
    )

    for index in range(CLOSURES):
        start = FIRST_DAY + timedelta(days=(index * SPAN_DAYS) // CLOSURES)
        closure = ClosurePeriod(title=f"Vakantie {index}", start_date=start, end_date=start + timedelta(days=6))
        closure.save()
        closure.groups.add(*groups[: 1 + index % len(groups)])
        closure.save()

    for index in range(OVERRIDES):
        override = SessionOverride(
            date=FIRST_DAY + timedelta(days=(index * SPAN_DAYS) // OVERRIDES),
            kind=OverrideKind.CANCELLED if index % 2 else OverrideKind.CHANGED,
            start_time=None if index % 2 else time(20),
            end_time=None if index % 2 else time(21),
        )
        override.save()
        override.groups.add(groups[index % len(groups)])
        override.save()

    FaqItem.objects.bulk_create(
        FaqItem(question=f"Vraag {index}?", answer="Een antwoord.", sort_order=index) for index in range(FAQ_ITEMS)
    )
    Trainer.objects.bulk_create(
        Trainer(name=f"Trainer {index}", role="Trainer", sort_order=index) for index in range(TRAINERS)
    )
    received = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    ContactMessage.objects.bulk_create(
        ContactMessage(
            received_at=received - timedelta(hours=index),
            name=f"Bezoeker {index}",
            email=f"bezoeker{index}@example.test",
            message="Een bericht.",
            submission_key=hashlib.sha256(str(index).encode()).hexdigest(),
            payload_hash=hashlib.sha256(f"p{index}".encode()).hexdigest(),
            notification_status=ContactMessage.Notification.SENT,
        )
        for index in range(MESSAGES)
    )
