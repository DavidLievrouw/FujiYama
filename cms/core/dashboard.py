"""Dashboard panels for a non-technical editor (§6a): "Snel aan de slag" and short notices."""

from dataclasses import dataclass

from django.urls import reverse
from wagtail.admin.ui.components import Component


@dataclass(frozen=True)
class QuickAction:
    label: str
    icon: str
    url_name: str
    permission: str
    url_args: tuple = ()


QUICK_ACTIONS = (
    QuickAction(
        "Periode zonder training toevoegen",
        "calendar-check",
        "wagtailsnippets_training_closureperiod:add",
        "training.add_closureperiod",
    ),
    QuickAction(
        "Activiteit toevoegen",
        "date",
        "wagtailsnippets_club_calendar_calendarevent:add",
        "club_calendar.add_calendarevent",
    ),
    QuickAction(
        "Training verplaatsen of vervangen",
        "time",
        "wagtailsnippets_training_sessionoverride:add",
        "training.add_sessionoverride",
    ),
    QuickAction(
        "Contactgegevens wijzigen",
        "home",
        "wagtailsettings:edit",
        "core.change_clubinformation",
        ("core", "clubinformation"),
    ),
)


class QuickStartPanel(Component):
    name = "quick_start"
    template_name = "core/admin/quick_start.html"
    order = 30

    def __init__(self, user):
        self.actions = [
            {"label": action.label, "icon": action.icon, "url": reverse(action.url_name, args=action.url_args)}
            for action in QUICK_ACTIONS
            if user.has_perm(action.permission)
        ]

    def get_context_data(self, parent_context):
        return {"actions": self.actions, "guide_url": reverse("handleiding")}


class DashboardNotice(Component):
    """One short notice with an optional link, placed by its order among the other panels."""

    template_name = "core/admin/dashboard_notice.html"

    def __init__(self, name: str, heading: str, text: str, url: str = "", link_label: str = "", order: int = 10):
        self.name = name
        self.order = order
        self.context = {"name": name, "heading": heading, "text": text, "url": url, "link_label": link_label}

    def get_context_data(self, parent_context):
        return self.context
