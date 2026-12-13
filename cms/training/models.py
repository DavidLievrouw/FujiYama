from django.db import models
from wagtail.admin.panels import FieldPanel, MultiFieldPanel
from wagtail.models import Orderable

from core.models import CorePage, HeroFields


class TrainingGroup(models.Model):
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
        context = super().get_context(request, *args, **kwargs)
        context["faq_items"] = FaqItem.objects.all()
        return context
