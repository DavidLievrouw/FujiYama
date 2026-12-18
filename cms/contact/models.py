from django.db import models
from django.utils import timezone
from wagtail.admin.panels import FieldPanel, MultiFieldPanel, PageChooserPanel
from wagtail.contrib.routable_page.models import RoutablePageMixin, path
from wagtail.fields import RichTextField

from core.models import CORE_PAGE_MODELS, PROSE_FEATURES, CorePage, HeroFields

MAX_NAME_LENGTH = 120
MAX_MESSAGE_LENGTH = 5000
MAX_EMAIL_LENGTH = 254
MAX_DISPATCHES_PER_CYCLE = 4  # one initial attempt plus three retries


class ContactPage(RoutablePageMixin, CorePage, HeroFields):
    template = "contact/contact_page.html"

    form_heading = models.CharField("Formulier: kop", max_length=120)
    thank_you_heading = models.CharField("Bedankt-bericht: kop", max_length=120)
    thank_you_text = models.TextField(
        "Bedankt-bericht: tekst",
        max_length=500,
        help_text="Verschijnt nadat iemand het formulier heeft verstuurd.",
    )
    privacy_text = RichTextField(
        "Privacytekst onder het formulier",
        features=PROSE_FEATURES,
        help_text="Vermeld hoe lang berichten bewaard worden. Dat staat bij Instellingen → Technische instellingen.",
    )
    privacy_link = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Link naar een privacypagina (niet verplicht)",
    )
    contact_heading = models.CharField("Contactgegevens: kop", max_length=120)
    location_heading = models.CharField("Locatie: kop", max_length=120)

    content_panels = [
        FieldPanel("title", heading="Naam van de pagina in het beheer"),
        *HeroFields.hero_panels,
        MultiFieldPanel(
            [
                FieldPanel("form_heading"),
                FieldPanel("thank_you_heading"),
                FieldPanel("thank_you_text"),
                FieldPanel("privacy_text"),
                PageChooserPanel("privacy_link", CORE_PAGE_MODELS),
            ],
            heading="Contactformulier",
        ),
        MultiFieldPanel(
            [FieldPanel("contact_heading"), FieldPanel("location_heading")],
            heading="Contactgegevens en locatie (de gegevens staan bij Instellingen → Contactgegevens)",
        ),
    ]

    class Meta:
        verbose_name = "Contact"
        verbose_name_plural = "Contact"

    @path("", name="form")
    def form_view(self, request):
        from .views import handle_contact

        return handle_contact(request, self)

    @path("uitdaging/", name="challenge")
    def challenge_view(self, request):
        from .views import challenge_response

        return challenge_response(request, self)


class ContactMessage(models.Model):
    """A message sent through the contact form, kept for the retention period (default 12 months)."""

    class Status(models.TextChoices):
        NEW = "new", "Nieuw"
        ANSWERED = "answered", "Beantwoord"

    class Notification(models.TextChoices):
        DISABLED = "disabled", "Niet verstuurd (e-mail staat uit)"
        PENDING = "pending", "Wordt verstuurd"
        SENT = "sent", "Verstuurd"
        FAILED = "failed", "Mislukt"

    received_at = models.DateTimeField("Ontvangen op", default=timezone.now, db_index=True)
    name = models.CharField("Naam", max_length=MAX_NAME_LENGTH)
    email = models.EmailField("E-mailadres", max_length=MAX_EMAIL_LENGTH)
    message = models.TextField("Bericht", max_length=MAX_MESSAGE_LENGTH)
    status = models.CharField("Status", max_length=10, choices=Status, default=Status.NEW, db_index=True)

    submission_key = models.CharField(max_length=64, unique=True, editable=False)
    payload_hash = models.CharField(max_length=64, editable=False)

    notification_status = models.CharField(
        "E-mailmelding", max_length=10, choices=Notification, default=Notification.PENDING, db_index=True
    )
    notification_attempts = models.PositiveSmallIntegerField("Pogingen in totaal", default=0)
    cycle_attempts = models.PositiveSmallIntegerField("Pogingen in deze ronde", default=0)
    last_attempt_at = models.DateTimeField("Laatste poging", null=True, blank=True)
    next_attempt_at = models.DateTimeField("Volgende poging", null=True, blank=True)
    notified_at = models.DateTimeField("Verstuurd op", null=True, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True, editable=False)
    notification_error = models.CharField("Foutcode", max_length=60, blank=True)

    class Meta:
        ordering = ["-received_at", "-pk"]
        verbose_name = "bericht"
        verbose_name_plural = "berichten"
        indexes = [models.Index(fields=["notification_status", "next_attempt_at"], name="msg_notify_due")]

    def __str__(self):
        return f"{self.name} · {timezone.localtime(self.received_at):%d/%m/%Y %H:%M}"

    @property
    def can_retry(self) -> bool:
        return self.notification_status == self.Notification.FAILED
