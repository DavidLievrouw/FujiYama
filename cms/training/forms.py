"""Admin forms of the training schedule. They run the rules of `rules.py` on the server, so crafted posts, edits,
restores and the "Wijzig vanaf datum" action are all held to the same standard (R30, §9c.5)."""

from dataclasses import replace
from datetime import date, timedelta

from django import forms
from wagtail.admin.forms import WagtailAdminModelForm
from wagtail.admin.widgets import AdminDateInput

from core.widgets import HalfHourTimeInput

from . import clock
from .constants import WEEKDAY_CHOICES, OverrideKind, format_date
from .models import TrainingGroup
from .rules import (
    Problem,
    ambiguous_event_problems,
    change_from_date_problems,
    closure_problems,
    override_problems,
    slot_problems,
    training_dates,
)
from .schedule import ClosureData, OverrideData, ScheduleData, SlotData, load_schedule_data
from .venue import Venue


def report(form: forms.Form, problems: list[Problem]) -> None:
    """Show problems at their field, or at the top of the form when they belong to none."""
    for problem in problems:
        form.add_error(problem.field if problem.field in form.fields else None, problem.message)


def _venue(cleaned: dict) -> Venue | None:
    venue = Venue(
        cleaned.get("location_name", ""), cleaned.get("location_address", ""), cleaned.get("location_map_url", "")
    )
    return venue or None


def _slot_from(cleaned: dict, pk: int | None) -> SlotData:
    return SlotData(
        id=pk,
        group_id=cleaned["group"].pk,
        weekday=int(cleaned["weekday"]),
        start=cleaned["start_time"],
        end=cleaned["end_time"],
        valid_from=cleaned["valid_from"],
        valid_until=cleaned.get("valid_until"),
        venue=_venue(cleaned),
    )


def replaced_dates(data: ScheduleData) -> list[date]:
    """The days on which a weekly-hours change can move a replacement onto the start time of an activity."""
    return [o.date for o in data.overrides if o.kind == OverrideKind.REPLACED]


SLOT_FIELDS = ("group", "weekday", "start_time", "end_time", "valid_from")


class TrainingSlotForm(WagtailAdminModelForm):
    def clean(self):
        cleaned = super().clean()
        if any(field not in cleaned for field in SLOT_FIELDS):
            return cleaned
        pk = self.instance.pk
        data = load_schedule_data()
        others = [s for s in data.slots if s.id != pk]
        old = next((s for s in data.slots if s.id == pk), None)
        new = _slot_from(cleaned, pk)
        problems = slot_problems(new, old, others=others, overrides=data.overrides, now=clock.now())
        if not problems:
            problems = ambiguous_event_problems(replace(data, slots=(*others, new)), replaced_dates(data))
        report(self, problems)
        return cleaned


class ClosurePeriodForm(WagtailAdminModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk is None and not self.is_bound:
            self.initial["groups"] = list(TrainingGroup.objects.values_list("pk", flat=True))

    def clean(self):
        cleaned = super().clean()
        if any(field not in cleaned for field in ("title", "start_date", "end_date", "groups")):
            return cleaned
        data = load_schedule_data()
        new = ClosureData(
            id=self.instance.pk,
            title=cleaned["title"],
            start_date=cleaned["start_date"],
            end_date=cleaned["end_date"],
            group_ids=frozenset(g.pk for g in cleaned["groups"]),
        )
        report(self, closure_problems(new, slots=data.slots, overrides=data.overrides))
        return cleaned


class SessionOverrideForm(WagtailAdminModelForm):
    upcoming_date = forms.ChoiceField(
        label="Datum van de training",
        required=False,
        help_text=(
            "Kies een dag waarop er training is. Een andere dag, of een dag in het verleden, vul je hieronder in "
            "bij 'Datum'. Een datum uit deze lijst gaat voor."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].required = False
        self.fields["date"].label = "Andere datum"
        data = load_schedule_data()
        taken = {o.date for o in data.overrides if o.id != self.instance.pk}
        names = dict(TrainingGroup.objects.values_list("pk", "name"))
        choices = [("", "— Kies een dag —")]
        for day, group_ids in training_dates(data.slots, data.closures, clock.today()):
            if day not in taken:
                who = ", ".join(names[g] for g in sorted(group_ids, key=lambda g: names[g]))
                choices.append((day.isoformat(), f"{format_date(day)} ({who})"))
        self.fields["upcoming_date"].choices = choices
        if self.instance.pk is None and not self.is_bound:
            self.initial["groups"] = list(names)

    def clean(self):
        cleaned = super().clean()
        chosen = cleaned.get("upcoming_date")
        if chosen:
            cleaned["date"] = date.fromisoformat(chosen)
        if not cleaned.get("date"):
            if "date" not in self.errors:
                self.add_error("upcoming_date", "Kies een dag uit de lijst of vul een andere datum in.")
            return cleaned
        if any(field not in cleaned for field in ("groups", "kind")):
            return cleaned
        data = load_schedule_data()
        new = OverrideData(
            id=self.instance.pk,
            date=cleaned["date"],
            group_ids=frozenset(g.pk for g in cleaned["groups"]),
            kind=cleaned["kind"],
            start=cleaned.get("start_time"),
            end=cleaned.get("end_time"),
            category=cleaned.get("category", ""),
            title=cleaned.get("title", ""),
        )
        problems = override_problems(
            new, slots=data.slots, closures=data.closures, has_venue=_venue(cleaned) is not None
        )
        if not problems:
            others = tuple(o for o in data.overrides if o.id != new.id)
            problems = ambiguous_event_problems(replace(data, overrides=(*others, new)), [new.date])
        report(self, problems)
        return cleaned


class ChangeFromDateForm(forms.Form):
    """The "Wijzig vanaf datum" action: new hours that apply from a date on, the old hours stay in force before it."""

    effective_date = forms.DateField(
        widget=AdminDateInput,
        label="Gaat in op",
        help_text="De nieuwe uren gelden vanaf deze dag. Daarvoor blijven de huidige uren gelden.",
    )
    weekday = forms.TypedChoiceField(label="Dag", coerce=int)
    start_time = forms.TimeField(label="Begint om", widget=HalfHourTimeInput)
    end_time = forms.TimeField(label="Eindigt om", widget=HalfHourTimeInput)

    def __init__(self, slot, *args, **kwargs):
        self.slot = slot
        kwargs.setdefault(
            "initial", {"weekday": slot.weekday, "start_time": slot.start_time, "end_time": slot.end_time}
        )
        super().__init__(*args, **kwargs)
        self.fields["weekday"].choices = WEEKDAY_CHOICES

    def clean(self):
        cleaned = super().clean()
        if any(field not in cleaned for field in ("effective_date", "weekday", "start_time", "end_time")):
            return cleaned
        data = load_schedule_data()
        old = next((s for s in data.slots if s.id == self.slot.pk), None)
        if old is None:
            raise forms.ValidationError("Dit trainingsuur bestaat niet meer.")
        new = SlotData(
            id=None,
            group_id=old.group_id,
            weekday=cleaned["weekday"],
            start=cleaned["start_time"],
            end=cleaned["end_time"],
            valid_from=cleaned["effective_date"],
            valid_until=old.valid_until,
            venue=old.venue,
        )
        others = [s for s in data.slots if s.id != old.id]
        effective = cleaned["effective_date"]
        problems = change_from_date_problems(
            old, new, effective, others=others, overrides=data.overrides, now=clock.now()
        )
        if not problems:
            ended = replace(old, valid_until=effective - timedelta(days=1))
            problems = ambiguous_event_problems(replace(data, slots=(*others, ended, new)), replaced_dates(data))
        report(self, problems)
        return cleaned
