"""The Kalender: single-day activities (R40, R43) and the calendar page with its month routes (§5, R3, R32)."""

import re
from datetime import date

from django.db import models
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from modelcluster.fields import ParentalManyToManyField
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel
from wagtail.contrib.routable_page.models import RoutablePageMixin, path, re_path
from wagtail.models import RevisionMixin

from core.models import CorePage, HeroFields
from training.constants import ActivityCategory, format_date, format_time
from training.models import TrainingGroup
from training.venue import Venue

MONTH_VALUE = re.compile(r"(?P<year>[0-9]{4})-(?P<month>[0-9]{2})")
MONTHS_VALUE = re.compile(r"[0-9]{1,2}")


class CalendarEvent(RevisionMixin, ClusterableModel):
    """One activity on one date, with a required start and an optional end on that same date (R40, R43).

    Past activities stay editable for corrections (R31). The venue is stored with the activity, so a later change of
    the club's default venue never rewrites it (R45)."""

    title = models.CharField("Titel", max_length=120, help_text="Bijvoorbeeld: Gordelexamen.")
    category = models.CharField("Soort activiteit", max_length=20, choices=ActivityCategory.choices)
    date = models.DateField("Datum")
    start_time = models.TimeField("Begint om")
    end_time = models.TimeField(
        "Eindigt om",
        null=True,
        blank=True,
        help_text="Optioneel. Laat leeg als het einde niet vastligt; anders later dan het begin, op dezelfde dag.",
    )
    groups = ParentalManyToManyField(TrainingGroup, verbose_name="Voor wie?", related_name="events")
    location_name = models.CharField("Locatie: naam", max_length=100, blank=True)
    location_address = models.CharField("Locatie: adres", max_length=200, blank=True)
    location_map_url = models.URLField("Locatie: kaartlink", max_length=500, blank=True)
    description = models.TextField("Uitleg", max_length=1000, blank=True)
    visible = models.BooleanField(
        "Zichtbaar op de website",
        default=True,
        help_text="Haal het vinkje weg om de activiteit te verbergen zonder ze te verwijderen.",
    )
    cancelled = models.BooleanField(
        "Geannuleerd",
        default=False,
        help_text="De activiteit blijft zichtbaar met het label 'Geannuleerd'. Leg in de uitleg uit waarom.",
    )

    class Meta:
        ordering = ["date", "start_time", "title"]
        verbose_name = "activiteit"
        verbose_name_plural = "activiteiten"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_time__isnull=True) | Q(end_time__gt=F("start_time")),
                name="calendar_event_end_after_start",
                violation_error_message="Het einde moet later zijn dan het begin.",
            )
        ]

    def __str__(self):
        return f"{self.title} ({format_date(self.date)}, {format_time(self.start_time)})"

    @property
    def venue(self) -> Venue | None:
        venue = Venue(self.location_name, self.location_address, self.location_map_url)
        return venue or None


def month_index(year: int, month: int) -> int:
    """Months as one counter, so month arithmetic crosses year boundaries without string comparisons."""
    return year * 12 + month - 1


def from_index(index: int) -> tuple[int, int]:
    return index // 12, index % 12 + 1


class CalendarPage(RoutablePageMixin, CorePage, HeroFields):
    template = "club_calendar/calendar_page.html"

    content_panels = [FieldPanel("title", heading="Naam van de pagina in het beheer"), *HeroFields.hero_panels]

    class Meta:
        verbose_name = "Kalender"
        verbose_name_plural = "Kalender"

    def month_url(self, year: int, month: int) -> str:
        return f"{self.url}{year:04d}/{month:02d}/"

    def _bad_request(self, request, message: str):
        return TemplateResponse(
            request, "club_calendar/bad_request.html", {"page": self, "message": message}, status=400
        )

    @path("")
    def upcoming(self, request):
        """Today through the end of next month; `?maanden=N` shows N months after the current one (R3)."""
        from .presentation import upcoming_calendar

        chosen = request.GET.get("maand")
        if chosen is not None:
            match = MONTH_VALUE.fullmatch(chosen)
            if match is None or not 1 <= int(match["month"]) <= 12 or int(match["year"]) < 1:
                return self._bad_request(request, "Deze maand bestaat niet. Kies een maand uit de lijst.")
            return redirect(self.month_url(int(match["year"]), int(match["month"])))
        months = 1
        raw = request.GET.get("maanden")
        if raw is not None:
            if MONTHS_VALUE.fullmatch(raw) is None or not 1 <= int(raw) <= 12:
                return self._bad_request(request, "De kalender toont 1 tot 12 maanden vooruit.")
            months = int(raw)
        return self.render(request, context_overrides={"calendar": upcoming_calendar(self, months)})

    @re_path(r"^(?P<year>[0-9]{4})/(?P<month>[0-9]{2})/$")
    def month(self, request, year, month):
        """One month, also in the past (archive). A month that does not exist is a 404."""
        from .presentation import month_calendar

        year, month = int(year), int(month)
        if not 1 <= month <= 12 or year < 1:
            raise Http404
        return self.render(request, context_overrides={"calendar": month_calendar(self, date(year, month, 1))})
