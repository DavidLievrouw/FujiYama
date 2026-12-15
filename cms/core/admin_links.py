"""The "Bekijk op de website" link after saving (§6a): the success message links to the public page showing the item.

Pages keep Wagtail's own live link; this covers snippets and the club information."""

from wagtail.admin import messages
from wagtail.contrib.settings.views import EditView as SettingEditView
from wagtail.snippets.views.snippets import CreateView, EditView

VIEW_ON_SITE_LABEL = "Bekijk op de website"


def public_url(instance) -> str | None:
    from club_calendar.models import CalendarEvent, CalendarPage
    from contact.models import ContactPage
    from training.models import ClosurePeriod, FaqItem, SessionOverride, TrainingGroup, TrainingPage, TrainingSlot

    from .models import AboutPage, ClubInformation, Trainer

    if isinstance(instance, CalendarEvent):
        page = CalendarPage.objects.live().first()
        return page.month_url(instance.date.year, instance.date.month) if page else None
    targets = (
        (TrainingPage, (TrainingSlot, ClosurePeriod, SessionOverride, TrainingGroup, FaqItem)),
        (AboutPage, (Trainer,)),
        (ContactPage, (ClubInformation,)),
    )
    for page_model, models in targets:
        if isinstance(instance, models):
            page = page_model.objects.live().first()
            return page.url if page else None
    return None


def view_on_site_buttons(instance) -> list:
    url = public_url(instance)
    return [messages.button(url, VIEW_ON_SITE_LABEL, new_window=True)] if url else []


class ViewOnSiteMixin:
    def get_success_buttons(self):
        return [*(super().get_success_buttons() or []), *view_on_site_buttons(self.object)]


class ViewOnSiteCreateView(ViewOnSiteMixin, CreateView):
    pass


class ViewOnSiteEditView(ViewOnSiteMixin, EditView):
    pass


class ClubInformationEditView(ViewOnSiteMixin, SettingEditView):
    pass
