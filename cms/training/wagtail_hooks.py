"""The training admin: weekly hours, breaks, one-off changes and the two fixed groups (R5, R6, R30, R38, R50)."""

from django import forms
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import path, reverse
from wagtail import hooks
from wagtail.admin.panels import FieldPanel, FieldRowPanel, HelpPanel, MultiFieldPanel, ObjectList
from wagtail.admin.ui.components import Component
from wagtail.admin.ui.tables import Column
from wagtail.admin.widgets.button import ListingButton
from wagtail.permission_policies import ModelPermissionPolicy
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet, SnippetViewSetGroup

from core.admin_links import ViewOnSiteEditView

from . import clock
from .forms import ClosurePeriodForm, SessionOverrideForm, TrainingSlotForm
from .models import ClosurePeriod, SessionOverride, TrainingGroup, TrainingSlot
from .rules import slot_deletion_problems
from .schedule import load_schedule_data
from .selectors import group_statuses
from .views import LockedCreateView, LockedDeleteView, LockedEditView, change_from_date_view


def _date(value) -> str:
    return f"{value:%d/%m/%Y}" if value else "—"


def _groups(instance) -> str:
    return ", ".join(group.name for group in instance.groups.all())


VENUE_PANEL = MultiFieldPanel(
    [FieldPanel("location_name"), FieldPanel("location_address"), FieldPanel("location_map_url")],
    heading="Andere locatie (alleen invullen als de training niet in de gewone zaal is)",
)


class ScheduleViewSet(SnippetViewSet):
    add_view_class = LockedCreateView
    edit_view_class = LockedEditView
    delete_view_class = LockedDeleteView
    copy_view_enabled = False
    inspect_view_enabled = False


class TrainingSlotViewSet(ScheduleViewSet):
    model = TrainingSlot
    icon = "time"
    menu_label = "Trainingsuren"
    menu_name = "trainingsuren"
    # The first column links to the edit page and carries the row buttons.
    list_display = [
        "__str__",
        Column("from", label="Geldig vanaf", accessor=lambda s: _date(s.valid_from)),
        Column("until", label="Geldig tot en met", accessor=lambda s: _date(s.valid_until)),
    ]
    list_per_page = 50

    def get_queryset(self, request):
        return TrainingSlot.objects.select_related("group")

    edit_handler = ObjectList(
        [
            HelpPanel(
                content=(
                    "Wil je een trainingsuur blijvend aanpassen? Gebruik dan de knop 'Wijzig vanaf datum' in het "
                    "overzicht. Uren die al hebben plaatsgevonden kunnen niet meer gewijzigd worden."
                )
            ),
            FieldPanel("group", widget=forms.Select),  # two fixed groups: a dropdown, not a chooser dialog
            FieldRowPanel([FieldPanel("weekday"), FieldPanel("start_time"), FieldPanel("end_time")]),
            FieldRowPanel([FieldPanel("valid_from"), FieldPanel("valid_until")]),
            VENUE_PANEL,
        ],
        base_form_class=TrainingSlotForm,
    )


class ClosurePeriodViewSet(ScheduleViewSet):
    model = ClosurePeriod
    icon = "date"
    menu_label = "Geen training"
    menu_name = "geen-training"
    list_display = [
        "title",
        Column("from", label="Van", accessor=lambda c: _date(c.start_date)),
        Column("until", label="Tot en met", accessor=lambda c: _date(c.end_date)),
        Column("who", label="Voor wie?", accessor=_groups),
    ]
    list_per_page = 50

    def get_queryset(self, request):
        return ClosurePeriod.objects.prefetch_related("groups")

    edit_handler = ObjectList(
        [
            FieldPanel("title"),
            FieldRowPanel([FieldPanel("start_date"), FieldPanel("end_date")]),
            FieldPanel("groups", widget=forms.CheckboxSelectMultiple),
            FieldPanel("public_message"),
            FieldPanel("show_on_calendar"),
        ],
        base_form_class=ClosurePeriodForm,
    )


class SessionOverrideViewSet(ScheduleViewSet):
    model = SessionOverride
    icon = "edit"
    menu_label = "Training verplaatsen of vervangen"
    menu_name = "training-verplaatsen"
    list_display = [
        "__str__",
        Column("who", label="Voor wie?", accessor=_groups),
        "title",
    ]
    list_per_page = 50

    def get_queryset(self, request):
        return SessionOverride.objects.prefetch_related("groups")

    edit_handler = ObjectList(
        [
            FieldPanel("upcoming_date"),
            FieldPanel("date"),
            FieldPanel("groups", widget=forms.CheckboxSelectMultiple),
            FieldPanel("kind"),
            FieldRowPanel([FieldPanel("start_time"), FieldPanel("end_time")]),
            FieldPanel("category"),
            FieldPanel("title"),
            FieldPanel("text"),
            VENUE_PANEL,
            FieldPanel("show_on_calendar"),
        ],
        base_form_class=SessionOverrideForm,
    )


class FixedGroupPermissionPolicy(ModelPermissionPolicy):
    """The two training groups are fixed (R50): nobody, administrators included, can add or delete one."""

    FORBIDDEN = {"add", "delete"}

    def user_has_permission(self, user, action):
        return action not in self.FORBIDDEN and super().user_has_permission(user, action)

    def user_has_any_permission(self, user, actions):
        return super().user_has_any_permission(user, [a for a in actions if a not in self.FORBIDDEN])

    def user_has_permission_for_instance(self, user, action, instance):
        return action not in self.FORBIDDEN and super().user_has_permission_for_instance(user, action, instance)

    def user_has_any_permission_for_instance(self, user, actions, instance):
        return super().user_has_any_permission_for_instance(
            user, [a for a in actions if a not in self.FORBIDDEN], instance
        )


class TrainingGroupViewSet(SnippetViewSet):
    model = TrainingGroup
    icon = "group"
    menu_label = "Groepen"
    menu_name = "groepen"
    edit_view_class = ViewOnSiteEditView
    copy_view_enabled = False
    inspect_view_enabled = False
    list_display = ["name", "age_label", "note", "order"]
    edit_handler = ObjectList(
        [
            FieldPanel("name", read_only=True),
            FieldPanel("age_label"),
            FieldPanel("note"),
            FieldPanel("order"),
        ]
    )

    @property
    def permission_policy(self):
        return FixedGroupPermissionPolicy(self.model)


class TrainingViewSetGroup(SnippetViewSetGroup):
    items = (TrainingSlotViewSet, ClosurePeriodViewSet, SessionOverrideViewSet, TrainingGroupViewSet)
    menu_icon = "time"
    menu_label = "Training"
    menu_name = "training"
    menu_order = 150


register_snippet(TrainingViewSetGroup)


@hooks.register("register_admin_urls")
def register_change_from_date_url():
    return [path("training/uren/<int:pk>/wijzig-vanaf-datum/", change_from_date_view, name="training_change_from_date")]


@hooks.register("register_snippet_listing_buttons")
def change_from_date_button(snippet, user, next_url=None):
    if isinstance(snippet, TrainingSlot) and user.has_perm("training.change_trainingslot"):
        yield ListingButton(
            "Wijzig vanaf datum",
            reverse("training_change_from_date", args=[snippet.pk]),
            icon_name="time",
            priority=5,
        )


def _protect_slots(request, instances):
    """History must survive every delete path (R30): single, bulk and restore all stop here."""
    slots = [i for i in instances if isinstance(i, TrainingSlot)]
    if not slots:
        return None
    data = load_schedule_data()
    now = clock.now()
    for slot in slots:
        others = [s for s in data.slots if s.id != slot.pk and s.id not in {i.pk for i in slots}]
        old = next((s for s in data.slots if s.id == slot.pk), None)
        if old is None:
            continue
        problems = slot_deletion_problems(old, others=others, overrides=data.overrides, now=now)
        if problems:
            messages.error(request, problems[0].message)
            return redirect(reverse("wagtailsnippets_training_trainingslot:list"))
    return None


@hooks.register("before_delete_snippet")
def protect_slot_deletion(request, instances):
    return _protect_slots(request, instances)


@hooks.register("before_bulk_action")
def protect_bulk_deletion(request, action_type, objects, action_class_instance):
    if action_type != "delete":
        return None
    if any(isinstance(obj, TrainingGroup) for obj in objects):
        messages.error(request, "De groepen Senioren en Junioren kunnen niet verwijderd worden.")
        return redirect(reverse("wagtailsnippets_training_traininggroup:list"))
    return _protect_slots(request, objects)


class TrainingWarningsPanel(Component):
    """A group without a known next training is something an editor should notice (R6)."""

    name = "training_warnings"
    template_name = "training/dashboard_warnings.html"
    order = 20

    def get_context_data(self, parent_context):
        groups = list(TrainingGroup.objects.all())
        warnings = []
        for group, status in zip(groups, group_statuses([g.pk for g in groups]), strict=True):
            if status.next is not None:
                continue
            if status.closure is not None:
                warnings.append(f"{group.name}: na '{status.closure.title}' is er nog geen training gepland.")
            else:
                warnings.append(f"{group.name}: er is geen volgende training bekend.")
        return {"warnings": warnings, "slots_url": reverse("wagtailsnippets_training_trainingslot:list")}


@hooks.register("construct_homepage_panels")
def add_training_warnings(request, panels):
    if request.user.has_perm("training.view_trainingslot") or request.user.has_perm("training.change_trainingslot"):
        panels.append(TrainingWarningsPanel())
