from wagtail.admin.panels import FieldPanel

from core.models import CorePage, HeroFields


class CalendarPage(CorePage, HeroFields):
    template = "club_calendar/calendar_page.html"

    content_panels = [FieldPanel("title", heading="Naam van de pagina in het beheer"), *HeroFields.hero_panels]

    class Meta:
        verbose_name = "Kalender"
        verbose_name_plural = "Kalender"
