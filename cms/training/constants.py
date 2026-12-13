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


def format_time(value: time) -> str:
    return f"{value:%H:%M}"
