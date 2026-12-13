"""The only place that reads the current time, so tests can fix it (R29)."""

from datetime import date, datetime

from django.utils import timezone

from .constants import BRUSSELS


def now() -> datetime:
    """The current instant as an aware datetime."""
    return timezone.now()


def local_date(moment: datetime | None = None) -> date:
    """The calendar date in the club's time zone."""
    return (moment or now()).astimezone(BRUSSELS).date()


def today() -> date:
    return local_date()
