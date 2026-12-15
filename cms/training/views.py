"""Admin views of the training schedule: serialized writes and the "Wijzig vanaf datum" action (R30, §9c.5)."""

from contextlib import contextmanager
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from wagtail.admin import messages as admin_messages
from wagtail.models import Site
from wagtail.snippets.views.snippets import DeleteView

from core.admin_links import ViewOnSiteCreateView, ViewOnSiteEditView, view_on_site_buttons

from .forms import ChangeFromDateForm
from .models import TrainingSlot


@contextmanager
def serialized_changes():
    """One schedule change at a time: validation and save run under a lock on the default site row, so two editors
    cannot each pass validation against a state the other is about to change."""
    with transaction.atomic():
        list(Site.objects.select_for_update().filter(is_default_site=True))
        yield


class SerializedPostMixin:
    """Mixin for the snippet add, edit, restore and delete views of the schedule models."""

    def dispatch(self, request, *args, **kwargs):
        if request.method != "POST":
            return super().dispatch(request, *args, **kwargs)
        with serialized_changes():
            return super().dispatch(request, *args, **kwargs)


class LockedCreateView(SerializedPostMixin, ViewOnSiteCreateView):
    pass


class LockedEditView(SerializedPostMixin, ViewOnSiteEditView):
    pass


class LockedDeleteView(SerializedPostMixin, DeleteView):
    pass


def apply_change_from_date(slot: TrainingSlot, cleaned: dict, user) -> TrainingSlot:
    """End the old hours the day before the effective date and start the new ones on it, in one transaction."""
    effective = cleaned["effective_date"]
    new = TrainingSlot(
        group=slot.group,
        weekday=cleaned["weekday"],
        start_time=cleaned["start_time"],
        end_time=cleaned["end_time"],
        valid_from=effective,
        valid_until=slot.valid_until,
        location_name=slot.location_name,
        location_address=slot.location_address,
        location_map_url=slot.location_map_url,
    )
    slot.valid_until = effective - timedelta(days=1)
    slot.save()
    slot.save_revision(user=user)
    new.save()
    new.save_revision(user=user)
    return new


def change_from_date_view(request, pk):
    user = request.user
    if not user.has_perm("training.change_trainingslot") or not user.has_perm("training.add_trainingslot"):
        raise PermissionDenied
    index_url = reverse("wagtailsnippets_training_trainingslot:list")
    try:
        slot = TrainingSlot.objects.select_related("group").get(pk=pk)
    except TrainingSlot.DoesNotExist:
        raise Http404 from None

    if request.method == "POST":
        with serialized_changes():
            # Reload under the lock: another editor may have changed the slot since the form was shown.
            slot = TrainingSlot.objects.select_related("group").select_for_update().filter(pk=pk).first()
            if slot is None:
                raise Http404
            form = ChangeFromDateForm(slot, request.POST)
            if form.is_valid():
                new = apply_change_from_date(slot, form.cleaned_data, user)
                admin_messages.success(
                    request, "De nieuwe trainingsuren zijn opgeslagen.", buttons=view_on_site_buttons(new)
                )
                return redirect(index_url)
    else:
        form = ChangeFromDateForm(slot)

    return TemplateResponse(
        request,
        "training/change_from_date.html",
        {"slot": slot, "form": form, "index_url": index_url, "page_title": "Wijzig vanaf datum"},
    )
