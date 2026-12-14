"""Admin form of a calendar activity. The shared rules run on the server under the schedule lock, so crafted posts and
revision restores are held to the same standard (R40, R43, §9c.5)."""

from dataclasses import replace

from wagtail.admin.forms import WagtailAdminModelForm

from training.forms import report
from training.models import TrainingGroup
from training.rules import ambiguous_event_problems, event_problems
from training.schedule import EventData, load_schedule_data
from training.venue import Venue, club_venue

REQUIRED = ("title", "category", "date", "start_time", "groups")


class CalendarEventForm(WagtailAdminModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk is None and not self.is_bound:
            # A new activity is for everyone at the club's venue until the editor says otherwise (R5, R45).
            self.initial["groups"] = list(TrainingGroup.objects.values_list("pk", flat=True))
            venue = club_venue()
            self.initial.setdefault("location_name", venue.name)
            self.initial.setdefault("location_address", venue.address)
            self.initial.setdefault("location_map_url", venue.map_url)

    def clean(self):
        cleaned = super().clean()
        if any(field not in cleaned for field in REQUIRED):
            return cleaned
        venue = Venue(
            cleaned.get("location_name", ""), cleaned.get("location_address", ""), cleaned.get("location_map_url", "")
        )
        new = EventData(
            id=self.instance.pk,
            date=cleaned["date"],
            start=cleaned["start_time"],
            end=cleaned.get("end_time"),
            group_ids=frozenset(g.pk for g in cleaned["groups"]),
            title=cleaned["title"],
            category=cleaned["category"],
            text=cleaned.get("description", ""),
            cancelled=cleaned.get("cancelled", False),
            venue=venue or None,
        )
        problems = event_problems(new)
        if not problems:
            data = load_schedule_data()
            events = tuple(e for e in data.events if e.id != new.id)
            if cleaned.get("visible"):
                events = (*events, new)
            problems = ambiguous_event_problems(replace(data, events=events), [new.date])
        report(self, problems)
        return cleaned
