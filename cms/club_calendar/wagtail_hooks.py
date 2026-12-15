"""The Kalender admin: single-day activities with revisions, edited under the schedule lock (R31, R33, R40, §9c.5)."""

from datetime import timedelta

from django import forms
from django.urls import reverse
from wagtail import hooks
from wagtail.admin.panels import FieldPanel, FieldRowPanel, HelpPanel, MultiFieldPanel, ObjectList
from wagtail.admin.ui.tables import Column
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet

from core.dashboard import DashboardNotice
from training import clock
from training.views import LockedCreateView, LockedDeleteView, LockedEditView

from .forms import CalendarEventForm
from .models import CalendarEvent
from .presentation import last_day


def _status(event: CalendarEvent) -> str:
    if not event.visible:
        return "Verborgen"
    return "Geannuleerd" if event.cancelled else "Op de website"


def _groups(event: CalendarEvent) -> str:
    return ", ".join(group.short_name for group in event.groups.all())


class CalendarEventViewSet(SnippetViewSet):
    model = CalendarEvent
    add_view_class = LockedCreateView
    edit_view_class = LockedEditView
    delete_view_class = LockedDeleteView
    copy_view_enabled = False
    inspect_view_enabled = False
    icon = "date"
    menu_label = "Kalender"
    menu_name = "kalender"
    menu_order = 160
    add_to_admin_menu = True
    ordering = ["-date", "-start_time"]
    search_fields = ["title", "description"]
    # The first column links to the edit page and carries the row buttons.
    list_display = [
        "__str__",
        Column("who", label="Voor wie?", accessor=_groups),
        Column("status", label="Status", accessor=_status),
    ]
    list_per_page = 50

    def get_queryset(self, request):
        return CalendarEvent.objects.prefetch_related("groups")

    edit_handler = ObjectList(
        [
            HelpPanel(
                content=(
                    "Een activiteit heeft één datum en een beginuur. Een periode zonder training voeg je toe onder "
                    "Training → Geen training; die verschijnt vanzelf in de kalender."
                )
            ),
            FieldPanel("title"),
            FieldPanel("category"),
            FieldRowPanel([FieldPanel("date"), FieldPanel("start_time"), FieldPanel("end_time")]),
            FieldPanel("groups", widget=forms.CheckboxSelectMultiple),
            MultiFieldPanel(
                [FieldPanel("location_name"), FieldPanel("location_address"), FieldPanel("location_map_url")],
                heading="Locatie (standaard de gewone zaal; pas aan als de activiteit elders is)",
            ),
            FieldPanel("description"),
            FieldPanel("visible"),
            FieldPanel("cancelled"),
        ],
        base_form_class=CalendarEventForm,
    )


register_snippet(CalendarEventViewSet)


def has_upcoming_activities() -> bool:
    """Whether the default calendar window (today until the end of next month, R35) shows any activity."""
    today = clock.today()
    next_month = today.replace(day=1) + timedelta(days=32)
    return CalendarEvent.objects.filter(
        visible=True,
        cancelled=False,
        date__gte=today,
        date__lte=last_day(next_month.year, next_month.month),
    ).exists()


@hooks.register("construct_homepage_panels")
def add_no_activities_notice(request, panels):
    if request.user.has_perm("club_calendar.add_calendarevent") and not has_upcoming_activities():
        panels.append(
            DashboardNotice(
                "no-activities",
                "Er staan geen activiteiten gepland",
                "Tot het einde van volgende maand staat er geen activiteit in de kalender. Klopt dat niet, "
                "voeg dan een activiteit toe.",
                reverse("wagtailsnippets_club_calendar_calendarevent:add"),
                "Activiteit toevoegen",
                order=15,
            )
        )
