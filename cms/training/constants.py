"""Shared vocabulary of the training schedule: weekdays, categories, Dutch date formatting."""

from datetime import date, time
from zoneinfo import ZoneInfo

from django.db import models

BRUSSELS = ZoneInfo("Europe/Brussels")
UTC = ZoneInfo("UTC")

WEEKDAY_NAMES = ("maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag")
WEEKDAY_CHOICES = [(index, name.capitalize()) for index, name in enumerate(WEEKDAY_NAMES)]


class ActivityCategory(models.TextChoices):
    """The four manual activity categories (R41). "No training" is never a category."""

    GORDELEXAMEN = "gordelexamen", "Gordelexamen"
    OPEN_TRAINING = "open_training", "Open training of vriendjestraining"
    CLUBFEEST = "clubfeest", "Clubfeest"
    ANDERE = "andere", "Andere"


class OverrideKind(models.TextChoices):
    CANCELLED = "cancelled", "Geen training"
    CHANGED = "changed", "Ander uur"
    REPLACED = "replaced", "Vervangen door een activiteit"


def format_date(value: date) -> str:
    """'woensdag 16/12/2026'"""
    return f"{WEEKDAY_NAMES[value.weekday()]} {value:%d/%m/%Y}"


def format_short_date(value: date) -> str:
    """'woensdag 16/12', for dates in the coming weeks (R12)."""
    return f"{WEEKDAY_NAMES[value.weekday()]} {value:%d/%m}"


def format_time(value: time) -> str:
    return f"{value:%H:%M}"


def format_hours(start: time, end: time | None) -> str:
    """'19:30 – 21:00', or only the start when the end is unknown (R43).

    No-break spaces and a word joiner keep a range on one line: browsers may break after a dash before a no-break space.
    """
    return f"{format_time(start)}\u00a0–\u2060\u00a0{format_time(end)}" if end is not None else format_time(start)
