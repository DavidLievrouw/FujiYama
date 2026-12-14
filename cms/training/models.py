from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from modelcluster.fields import ParentalManyToManyField
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, MultiFieldPanel
from wagtail.models import Orderable, RevisionMixin

from core.models import CorePage, HeroFields

from . import clock
from .constants import WEEKDAY_CHOICES, ActivityCategory, OverrideKind, format_date, format_time
from .venue import Venue, club_venue


class TrainingGroup(models.Model):
    """One of the two fixed groups (R50). Editors change only the age label, note and order."""

    name = models.CharField("naam", max_length=60, unique=True)
    age_label = models.CharField("leeftijd", max_length=40, blank=True)
    note = models.CharField("opmerking", max_length=200, blank=True)
    order = models.PositiveSmallIntegerField("volgorde", default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "groep"
        verbose_name_plural = "groepen"

    def __str__(self):
        return self.name

    @property
    def short_name(self) -> str:
        """The name without its age part: 'Senioren (12+)' becomes 'Senioren'."""
        return self.name.split(" (")[0]


class ExplicitVenue(models.Model):
    """An optional venue that differs from the club's default. Empty means: use the default."""

    location_name = models.CharField("Andere locatie: naam", max_length=100, blank=True)
    location_address = models.CharField("Andere locatie: adres", max_length=200, blank=True)
    location_map_url = models.URLField("Andere locatie: kaartlink", max_length=500, blank=True)

    class Meta:
        abstract = True

    @property
    def explicit_venue(self) -> Venue | None:
        venue = Venue(self.location_name, self.location_address, self.location_map_url)
        return venue or None


class TrainingSlot(RevisionMixin, ExplicitVenue):
    """A recurring weekly training. Past occurrences are history and are never rewritten (R30)."""

    group = models.ForeignKey(TrainingGroup, verbose_name="Groep", on_delete=models.PROTECT, related_name="slots")
    weekday = models.PositiveSmallIntegerField("Dag", choices=WEEKDAY_CHOICES)
    start_time = models.TimeField("Begint om")
    end_time = models.TimeField("Eindigt om")
    valid_from = models.DateField(
        "Geldig vanaf",
        default=clock.today,
        help_text="Een nieuw trainingsuur kan niet in het verleden beginnen.",
    )
    valid_until = models.DateField(
        "Geldig tot en met",
        null=True,
        blank=True,
        help_text="Laat leeg als dit uur blijft doorlopen.",
    )

    class Meta:
        ordering = ["group__order", "weekday", "start_time"]
        verbose_name = "trainingsuur"
        verbose_name_plural = "trainingsuren"
        constraints = [
            models.CheckConstraint(condition=Q(end_time__gt=F("start_time")), name="training_slot_end_after_start"),
            models.CheckConstraint(
                condition=Q(valid_until__isnull=True) | Q(valid_until__gte=F("valid_from")),
                name="training_slot_valid_range",
            ),
        ]

    def __str__(self):
        hours = f"{format_time(self.start_time)}-{format_time(self.end_time)}"
        return f"{self.group} – {hours} ({self.get_weekday_display().lower()})"


class ClosurePeriod(RevisionMixin, ClusterableModel):
    """No training for a range of dates: summer break, a week off, a single day (R5, R6)."""

    title = models.CharField("Reden", max_length=120, help_text="Bijvoorbeeld: Zomervakantie.")
    start_date = models.DateField("Eerste dag zonder training")
    end_date = models.DateField("Laatste dag zonder training")
    groups = ParentalManyToManyField(TrainingGroup, verbose_name="Voor wie?", related_name="closures")
    public_message = models.CharField(
        "Bericht voor de bezoekers",
        max_length=300,
        blank=True,
        help_text="Optioneel. Wordt bij de onderbreking getoond.",
    )
    show_on_calendar = models.BooleanField("Tonen in de kalender", default=True)

    class Meta:
        ordering = ["start_date", "title"]
        verbose_name = "periode zonder training"
        verbose_name_plural = "perioden zonder training"
        constraints = [
            models.CheckConstraint(condition=Q(end_date__gte=F("start_date")), name="closure_period_not_inverted")
        ]

    def __str__(self):
        if self.start_date == self.end_date:
            return f"{self.title} ({self.start_date:%d/%m/%Y})"
        return f"{self.title} ({self.start_date:%d/%m/%Y} – {self.end_date:%d/%m/%Y})"


class SessionOverride(RevisionMixin, ExplicitVenue, ClusterableModel):
    """A change for one date: no training, another time or a replacement activity (R4, R5, R44)."""

    date = models.DateField(
        "Datum",
        unique=True,
        error_messages={
            "unique": "Er is al een wijziging voor deze datum. Pas die aan in plaats van een nieuwe te maken."
        },
    )
    groups = ParentalManyToManyField(TrainingGroup, verbose_name="Voor wie?", related_name="overrides")
    kind = models.CharField("Wat verandert er?", max_length=12, choices=OverrideKind.choices)
    start_time = models.TimeField("Nieuw begin", null=True, blank=True)
    end_time = models.TimeField("Nieuw einde", null=True, blank=True)
    category = models.CharField("Soort activiteit", max_length=20, choices=ActivityCategory.choices, blank=True)
    title = models.CharField("Titel", max_length=120, blank=True)
    text = models.TextField("Uitleg", max_length=500, blank=True)
    show_on_calendar = models.BooleanField("Tonen in de kalender", default=True)
    snapshot_name = models.CharField(max_length=100, blank=True, editable=False)
    snapshot_address = models.CharField(max_length=200, blank=True, editable=False)
    snapshot_map_url = models.URLField(max_length=500, blank=True, editable=False)

    class Meta:
        ordering = ["date"]
        verbose_name = "wijziging van een training"
        verbose_name_plural = "wijzigingen van trainingen"

    def __str__(self):
        return f"{format_date(self.date)} – {self.get_kind_display().lower()}"

    def save(self, *args, **kwargs):
        # The club's venue at the time of creation is kept, so a later change of the default never rewrites this
        # one-off (R45).
        if self._state.adding and not self.snapshot_venue:
            venue = club_venue()
            self.snapshot_name, self.snapshot_address, self.snapshot_map_url = venue.name, venue.address, venue.map_url
        super().save(*args, **kwargs)

    @property
    def snapshot_venue(self) -> Venue:
        return Venue(self.snapshot_name, self.snapshot_address, self.snapshot_map_url)

    def clean(self):
        super().clean()
        if self.kind == OverrideKind.REPLACED and not self.title:
            raise ValidationError({"title": "Geef de activiteit een titel, bijvoorbeeld: Gordelexamen."})


class FaqItem(Orderable):
    """One question and answer on the Training page. The list can grow or shrink; the order is set by dragging."""

    question = models.CharField("Vraag", max_length=200)
    answer = models.TextField("Antwoord", max_length=1000)

    panels = [FieldPanel("question"), FieldPanel("answer")]

    class Meta(Orderable.Meta):
        verbose_name = "veelgestelde vraag"
        verbose_name_plural = "veelgestelde vragen"

    def __str__(self):
        return self.question


class TrainingPage(CorePage, HeroFields):
    template = "training/training_page.html"

    trial_kicker = models.CharField("Proefles: kleine titel", max_length=80)
    trial_heading = models.CharField("Proefles: kop", max_length=120)
    trial_text = models.TextField("Proefles: tekst", max_length=500, blank=True)
    trial_button_label = models.CharField("Proefles: tekst op de knop", max_length=60)
    location_kicker = models.CharField("Locatie: kleine titel", max_length=80)
    faq_kicker = models.CharField("Veelgestelde vragen: kleine titel", max_length=80)
    faq_heading = models.CharField("Veelgestelde vragen: kop", max_length=120)

    content_panels = [
        FieldPanel("title", heading="Naam van de pagina in het beheer"),
        *HeroFields.hero_panels,
        MultiFieldPanel(
            [
                FieldPanel("trial_kicker"),
                FieldPanel("trial_heading"),
                FieldPanel("trial_text"),
                FieldPanel("trial_button_label"),
                FieldPanel("location_kicker"),
            ],
            heading="Nieuw lid? (de knop opent de pagina die je bij Instellingen → Contactgegevens kiest)",
        ),
        MultiFieldPanel(
            [FieldPanel("faq_kicker"), FieldPanel("faq_heading")],
            heading="Veelgestelde vragen (de vragen zelf beheer je onder Veelgestelde vragen)",
        ),
    ]

    class Meta:
        verbose_name = "Training"
        verbose_name_plural = "Training"

    def get_context(self, request, *args, **kwargs):
        from .presentation import training_schedule

        context = super().get_context(request, *args, **kwargs)
        context["faq_items"] = FaqItem.objects.all()
        context["schedule"] = training_schedule()
        return context
