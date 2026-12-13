from datetime import date, datetime, time

import pytest
from django.urls import reverse
from wagtail.models import Site

from core.models import ClubInformation
from training import clock
from training.constants import UTC
from training.models import ClosurePeriod, SessionOverride, TrainingGroup, TrainingSlot
from training.schedule import sessions_between

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # Wednesday 16/12/2026, 13:00 in Brussels


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)


@pytest.fixture
def groups(home):
    return {g.name.split()[0]: g for g in TrainingGroup.objects.all()}


@pytest.fixture
def schedule(groups):
    """The mock-up's hours, running since January: Wednesday for both groups, Friday seniors, Saturday juniors."""
    slots = [
        ("Senioren", 2, time(19, 30), time(21)),
        ("Senioren", 4, time(20), time(21, 30)),
        ("Junioren", 2, time(19, 30), time(21)),
        ("Junioren", 5, time(10), time(11)),
    ]
    for name, weekday, start, end in slots:
        slot = TrainingSlot.objects.create(
            group=groups[name], weekday=weekday, start_time=start, end_time=end, valid_from=date(2026, 1, 7)
        )
        slot.save_revision()
    return groups


@pytest.fixture
def club(home):
    site = Site.objects.get(is_default_site=True)
    info, _ = ClubInformation.objects.update_or_create(
        site=site,
        defaults={
            "venue_name": "Sporthal Sint-Laurens",
            "street": "Dr. Jules Persynplein 5",
            "postal_code": "9185",
            "city": "Wachtebeke",
        },
    )
    return info


def closure_post(everyone, **overrides):
    data = {
        "title": "Kerstvakantie",
        "start_date": "2026-12-21",
        "end_date": "2027-01-03",
        "groups": [g.pk for g in everyone.values()],
        "public_message": "",
        "show_on_calendar": "on",
    }
    data.update(overrides)
    return data


def override_post(everyone, **overrides):
    data = {
        "upcoming_date": "",
        "date": "2026-12-23",
        "groups": [g.pk for g in everyone.values()],
        "kind": "cancelled",
        "start_time": "",
        "end_time": "",
        "category": "",
        "title": "",
        "text": "",
        "location_name": "",
        "location_address": "",
        "location_map_url": "",
        "show_on_calendar": "on",
    }
    data.update(overrides)
    return data


def errors(response) -> str:
    form = response.context["form"]
    return " ".join(str(message) for field_errors in form.errors.values() for message in field_errors)


def add_override(client, everyone, **overrides):
    return client.post(reverse("wagtailsnippets_training_sessionoverride:add"), override_post(everyone, **overrides))


class TestClosures:
    def test_closure_is_saved_with_its_groups_and_a_revision(self, verified_admin_client, frozen, schedule):
        response = verified_admin_client.post(
            reverse("wagtailsnippets_training_closureperiod:add"), closure_post(schedule)
        )
        assert response.status_code == 302
        closure = ClosurePeriod.objects.get()
        assert closure.groups.count() == 2
        assert closure.revisions.count() == 1

    def test_all_groups_are_ticked_by_default(self, verified_admin_client, frozen, schedule):
        response = verified_admin_client.get(reverse("wagtailsnippets_training_closureperiod:add"))
        assert set(response.context["form"].initial["groups"]) == {g.pk for g in schedule.values()}

    def test_closure_cannot_end_before_it_starts(self, verified_admin_client, frozen, schedule):
        response = verified_admin_client.post(
            reverse("wagtailsnippets_training_closureperiod:add"),
            closure_post(schedule, start_date="2026-12-24", end_date="2026-12-21"),
        )
        assert "De laatste dag mag niet vóór de eerste dag liggen." in errors(response)

    def test_closure_over_an_existing_change_is_rejected_and_names_the_date(
        self, verified_admin_client, frozen, schedule
    ):
        add_override(verified_admin_client, schedule)
        response = verified_admin_client.post(
            reverse("wagtailsnippets_training_closureperiod:add"), closure_post(schedule)
        )
        assert "woensdag 23/12/2026" in errors(response)
        assert not ClosurePeriod.objects.exists()
        assert SessionOverride.objects.count() == 1

    def test_closure_for_another_group_does_not_conflict(self, verified_admin_client, frozen, schedule):
        add_override(verified_admin_client, {"Junioren": schedule["Junioren"]}, groups=[schedule["Junioren"].pk])
        response = verified_admin_client.post(
            reverse("wagtailsnippets_training_closureperiod:add"),
            closure_post(schedule, groups=[schedule["Senioren"].pk]),
        )
        assert response.status_code == 302

    def test_past_closures_can_be_corrected_and_removed(self, verified_admin_client, frozen, schedule):
        url = reverse("wagtailsnippets_training_closureperiod:add")
        past = closure_post(schedule, title="Herfstvakantie", start_date="2026-11-02", end_date="2026-11-08")
        assert verified_admin_client.post(url, past).status_code == 302
        closure = ClosurePeriod.objects.get()
        edit = closure_post(schedule, title="Herfstvakantie", start_date="2026-11-02", end_date="2026-11-09")
        assert (
            verified_admin_client.post(
                reverse("wagtailsnippets_training_closureperiod:edit", args=[closure.pk]), edit
            ).status_code
            == 302
        )
        closure.refresh_from_db()
        assert closure.end_date == date(2026, 11, 9)
        delete = verified_admin_client.post(reverse("wagtailsnippets_training_closureperiod:delete", args=[closure.pk]))
        assert delete.status_code == 302
        assert not ClosurePeriod.objects.exists()

    def test_closure_needs_a_group(self, verified_admin_client, frozen, schedule):
        response = verified_admin_client.post(
            reverse("wagtailsnippets_training_closureperiod:add"), closure_post(schedule, groups=[])
        )
        assert response.status_code == 200
        assert ClosurePeriod.objects.count() == 0


class TestOverrides:
    def test_cancellation_is_saved_and_the_engine_reflects_it(self, verified_admin_client, frozen, schedule, club):
        response = add_override(verified_admin_client, schedule)
        assert response.status_code == 302
        sessions = sessions_between(date(2026, 12, 23), date(2026, 12, 23)).sessions
        assert {s.status for s in sessions} == {"cancelled"}

    def test_date_can_be_picked_from_the_upcoming_training_dates(self, verified_admin_client, frozen, schedule, club):
        page = verified_admin_client.get(reverse("wagtailsnippets_training_sessionoverride:add"))
        choices = dict(page.context["form"].fields["upcoming_date"].choices)
        assert "2026-12-16" in choices and "2026-12-18" in choices
        assert "2026-12-17" not in choices  # nobody trains on Thursday
        assert choices["2026-12-18"] == "vrijdag 18/12/2026 (Senioren (12+))"
        response = add_override(verified_admin_client, schedule, upcoming_date="2026-12-18", date="")
        assert response.status_code == 302
        assert SessionOverride.objects.get().date == date(2026, 12, 18)

    def test_dates_inside_a_closure_are_not_offered(self, verified_admin_client, frozen, schedule):
        verified_admin_client.post(reverse("wagtailsnippets_training_closureperiod:add"), closure_post(schedule))
        page = verified_admin_client.get(reverse("wagtailsnippets_training_sessionoverride:add"))
        assert "2026-12-23" not in dict(page.context["form"].fields["upcoming_date"].choices)

    def test_all_groups_are_ticked_by_default(self, verified_admin_client, frozen, schedule):
        page = verified_admin_client.get(reverse("wagtailsnippets_training_sessionoverride:add"))
        assert set(page.context["form"].initial["groups"]) == {g.pk for g in schedule.values()}

    def test_a_date_is_required(self, verified_admin_client, frozen, schedule):
        response = add_override(verified_admin_client, schedule, date="")
        assert "Kies een dag uit de lijst of vul een andere datum in." in errors(response)

    def test_date_without_training_for_the_chosen_group_is_rejected(self, verified_admin_client, frozen, schedule):
        response = add_override(verified_admin_client, schedule, date="2026-12-22")  # a Tuesday
        assert "Op deze dag is er geen training voor de gekozen groep" in errors(response)
        friday_juniors = add_override(
            verified_admin_client, schedule, date="2026-12-18", groups=[schedule["Junioren"].pk]
        )
        assert "geen training voor de gekozen groep" in errors(friday_juniors)

    def test_date_inside_a_closure_is_rejected_with_its_title(self, verified_admin_client, frozen, schedule):
        verified_admin_client.post(reverse("wagtailsnippets_training_closureperiod:add"), closure_post(schedule))
        response = add_override(verified_admin_client, schedule)
        assert (
            "Deze datum valt in een periode zonder training (Kerstvakantie). Voeg een activiteit toe in de kalender."
            in errors(response)
        )

    def test_one_change_per_date(self, verified_admin_client, frozen, schedule):
        add_override(verified_admin_client, schedule)
        response = add_override(verified_admin_client, schedule)
        assert "Er is al een wijziging voor deze datum" in errors(response)

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            ({"kind": "cancelled", "start_time": "19:00", "end_time": "20:00"}, "Maak het leeg."),
            ({"kind": "cancelled", "category": "clubfeest"}, "Maak het leeg."),
            ({"kind": "cancelled", "location_name": "Elders"}, "andere locatie"),
            ({"kind": "changed"}, "Vul het nieuwe begin in."),
            ({"kind": "changed", "start_time": "19:00"}, "Vul het nieuwe einde in."),
            ({"kind": "changed", "start_time": "20:00", "end_time": "19:00"}, "Het einde moet later zijn"),
            (
                {"kind": "changed", "start_time": "19:00", "end_time": "20:00", "category": "clubfeest"},
                "Maak het leeg.",
            ),
            (
                {"kind": "replaced", "title": "Gordelexamen", "category": "gordelexamen", "start_time": "19:00"},
                "begin én einde",
            ),
            ({"kind": "replaced", "title": "Gordelexamen"}, "Kies het soort activiteit."),
            ({"kind": "replaced", "category": "gordelexamen"}, "Geef de activiteit een titel"),
        ],
    )
    def test_inapplicable_or_missing_fields_are_rejected(
        self, verified_admin_client, frozen, schedule, fields, expected
    ):
        response = add_override(verified_admin_client, schedule, **fields)
        assert response.status_code == 200
        assert expected.lower() in errors(response).lower()
        assert not SessionOverride.objects.exists()

    def test_replacement_without_hours_keeps_the_normal_hours(self, verified_admin_client, frozen, schedule, club):
        response = add_override(
            verified_admin_client, schedule, kind="replaced", title="Gordelexamen", category="gordelexamen"
        )
        assert response.status_code == 302
        session = sessions_between(date(2026, 12, 23), date(2026, 12, 23)).sessions[0]
        assert (session.status, session.start, session.end) == ("replaced", time(19, 30), time(21))

    def test_changed_hours_are_applied(self, verified_admin_client, frozen, schedule, club):
        add_override(verified_admin_client, schedule, kind="changed", start_time="18:30", end_time="20:00")
        session = sessions_between(date(2026, 12, 23), date(2026, 12, 23)).sessions[0]
        assert (session.status, session.start, session.end) == ("changed", time(18, 30), time(20))
        assert (session.original_start, session.original_end) == (time(19, 30), time(21))

    def test_past_changes_can_be_added_corrected_and_removed(self, verified_admin_client, frozen, schedule):
        assert add_override(verified_admin_client, schedule, date="2026-12-09").status_code == 302
        override = SessionOverride.objects.get()
        edit_url = reverse("wagtailsnippets_training_sessionoverride:edit", args=[override.pk])
        corrected = override_post(schedule, date="2026-12-09", kind="changed", start_time="19:00", end_time="20:30")
        assert verified_admin_client.post(edit_url, corrected).status_code == 302
        override.refresh_from_db()
        assert override.kind == "changed"
        delete_url = reverse("wagtailsnippets_training_sessionoverride:delete", args=[override.pk])
        assert verified_admin_client.post(delete_url).status_code == 302
        assert not SessionOverride.objects.exists()

    def test_editing_keeps_the_date_of_the_change_itself_valid(self, verified_admin_client, frozen, schedule):
        add_override(verified_admin_client, schedule)
        override = SessionOverride.objects.get()
        edit_url = reverse("wagtailsnippets_training_sessionoverride:edit", args=[override.pk])
        response = verified_admin_client.post(edit_url, override_post(schedule, text="Wegens het kerstfeest."))
        assert response.status_code == 302

    def test_venue_at_creation_is_kept_when_the_club_default_changes(
        self, verified_admin_client, frozen, schedule, club
    ):
        add_override(verified_admin_client, schedule, kind="changed", start_time="18:30", end_time="20:00")
        club.venue_name, club.street = "Nieuwe zaal", "Nieuwstraat 1"
        club.save()
        changed = sessions_between(date(2026, 12, 23), date(2026, 12, 23)).sessions
        assert {s.location.name for s in changed} == {"Sporthal Sint-Laurens"}
        untouched = sessions_between(date(2026, 12, 30), date(2026, 12, 30)).sessions
        assert {s.location.name for s in untouched} == {"Nieuwe zaal"}

    def test_explicit_venue_of_a_change_wins(self, verified_admin_client, frozen, schedule, club):
        add_override(
            verified_admin_client,
            schedule,
            kind="changed",
            start_time="18:30",
            end_time="20:00",
            location_name="Sporthal Lochristi",
            location_address="Sportlaan 2, 9080 Lochristi",
        )
        session = sessions_between(date(2026, 12, 23), date(2026, 12, 23)).sessions[0]
        assert session.location.name == "Sporthal Lochristi"

    def test_restoring_an_old_revision_brings_back_its_groups_and_is_validated(
        self, verified_admin_client, frozen, schedule
    ):
        add_override(verified_admin_client, schedule)
        override = SessionOverride.objects.get()
        first = override.revisions.get()
        edit_url = reverse("wagtailsnippets_training_sessionoverride:edit", args=[override.pk])
        only_juniors = override_post(schedule, groups=[schedule["Junioren"].pk])
        assert verified_admin_client.post(edit_url, only_juniors).status_code == 302
        override.refresh_from_db()
        assert [g.name for g in override.groups.all()] == ["Junioren (6+)"]

        revert_url = reverse("wagtailsnippets_training_sessionoverride:revisions_revert", args=[override.pk, first.pk])
        page = verified_admin_client.get(revert_url)
        assert {g.pk for g in page.context["form"].instance.groups.all()} == {g.pk for g in schedule.values()}
        assert verified_admin_client.post(revert_url, override_post(schedule)).status_code == 302
        override.refresh_from_db()
        assert override.groups.count() == 2

        # A restore that would now conflict is refused: the same validation applies.
        verified_admin_client.post(
            reverse("wagtailsnippets_training_closureperiod:add"),
            closure_post(schedule, start_date="2026-12-28", end_date="2027-01-03"),
        )
        bad = verified_admin_client.post(revert_url, override_post(schedule, date="2026-12-30"))
        assert bad.status_code == 200


class TestSlotDependencies:
    def test_future_change_keeps_its_slot(self, verified_admin_client, frozen, groups):
        slot = TrainingSlot.objects.create(
            group=groups["Senioren"],
            weekday=2,
            start_time=time(19, 30),
            end_time=time(21),
            valid_from=date(2026, 12, 23),
        )
        slot.save_revision()
        add_override(verified_admin_client, {"Senioren": groups["Senioren"]}, groups=[groups["Senioren"].pk])
        assert SessionOverride.objects.count() == 1

        delete = verified_admin_client.post(reverse("wagtailsnippets_training_trainingslot:delete", args=[slot.pk]))
        assert TrainingSlot.objects.filter(pk=slot.pk).exists()
        assert delete.status_code == 302

        moved = verified_admin_client.post(
            reverse("wagtailsnippets_training_trainingslot:edit", args=[slot.pk]),
            {
                "group": groups["Senioren"].pk,
                "weekday": 3,
                "start_time": "19:30",
                "end_time": "21:00",
                "valid_from": "2026-12-23",
                "valid_until": "",
                "location_name": "",
                "location_address": "",
                "location_map_url": "",
            },
        )
        assert "woensdag 23/12/2026" in errors(moved)
        slot.refresh_from_db()
        assert slot.weekday == 2
