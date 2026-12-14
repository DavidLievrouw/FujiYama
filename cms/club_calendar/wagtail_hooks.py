"""The Kalender admin: single-day activities with revisions, edited under the schedule lock (R31, R33, R40, §9c.5)."""

from django import forms
from wagtail.admin.panels import FieldPanel, FieldRowPanel, HelpPanel, MultiFieldPanel, ObjectList
from wagtail.admin.ui.tables import Column
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet

from training.views import LockedCreateView, LockedDeleteView, LockedEditView

from .forms import CalendarEventForm
from .models import CalendarEvent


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
