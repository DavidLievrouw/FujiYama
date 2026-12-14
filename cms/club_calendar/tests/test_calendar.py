"""The Kalender page, its month routes and the activity admin (§5, §9c.4, §9c.5, R3, R31, R33, R40, R43)."""

import re
from datetime import date, datetime, time

import pytest
from django.urls import reverse

from club_calendar.models import CalendarEvent
from core import seed
from training import clock
from training.constants import UTC
from training.models import SessionOverride, TrainingGroup, TrainingSlot
from training.schedule import CANCELLED, REPLACED, sessions_between

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # Wednesday 16/12/2026, 13:00 in Brussels


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)


@pytest.fixture
def groups(home):
    return {g.short_name: g for g in TrainingGroup.objects.all()}


@pytest.fixture
def hours(groups):
    for name, weekday, start, end in (
        ("Senioren", 2, time(19, 30), time(21)),
        ("Senioren", 4, time(20), time(21, 30)),
        ("Junioren", 2, time(19, 30), time(21)),
        ("Junioren", 5, time(10), time(11)),
    ):
        TrainingSlot.objects.create(
            group=groups[name], weekday=weekday, start_time=start, end_time=end, valid_from=date(2026, 9, 1)
        )
    return groups


def make_event(groups, day, start, title="Clubstage", **fields):
    event = CalendarEvent.objects.create(title=title, category="andere", date=day, start_time=start, **fields)
    event.groups.add(*groups)
    event.save()
    return event


def text(body):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).replace("\u2060", "")


class TestCalendarPage:
    def test_empty_months_say_so_and_toon_meer_adds_a_month(self, client, home, frozen):
        body = client.get("/kalender/").content.decode()
        assert body.count("Geen activiteiten gepland.") == 2
        assert '<h2 id="maand-2027-01-titel">Januari 2027</h2>' in body
        assert 'href="/kalender/?maanden=2#maand-2027-02"' in body
        assert re.search(r'<link rel="canonical" href="[^"?]*/kalender/" />', body)

    def test_twelve_months_is_the_end(self, client, home, frozen):
        body = client.get("/kalender/?maanden=12").content.decode()
        assert body.count('class="calendar-month"') == 13
        assert "Toon meer" not in body
        assert re.search(r'<link rel="canonical" href="[^"?]*/kalender/" />', body)

    @pytest.mark.parametrize("value", ["0", "13", "abc", "1.5", "-1", ""])
    def test_an_invalid_number_of_months_is_a_dutch_400_with_a_way_back(self, client, home, frozen, value):
        response = client.get("/kalender/", {"maanden": value})
        assert response.status_code == 400
        body = response.content.decode()
        assert "De kalender toont 1 tot 12 maanden vooruit." in body
        assert '<a class="btn" href="/kalender/">Naar de kalender</a>' in body

    def test_the_month_selector_works_without_javascript(self, client, home, frozen):
        assert client.get("/kalender/", {"maand": "2027-01"})["Location"] == "/kalender/2027/01/"
        assert client.get("/kalender/", {"maand": "2027-13"}).status_code == 400
        body = client.get("/kalender/2027/01/").content.decode()
        assert '<option value="2027-01" selected>januari 2027</option>' in body
        assert 'href="/kalender/2026/12/" rel="prev"' in body and 'href="/kalender/2027/02/" rel="next"' in body

    @pytest.mark.parametrize("path", ["/kalender/2027/13/", "/kalender/2027/00/", "/kalender/27/01/"])
    def test_a_month_that_does_not_exist_is_a_404(self, client, home, frozen, path):
        assert client.get(path).status_code == 404

    def test_old_months_stay_available_as_archive(self, client, groups, frozen):
        make_event(groups.values(), date(2025, 3, 9), time(14), "Oude stage")
        response = client.get("/kalender/2025/03/")
        assert response.status_code == 200
        assert "Oude stage" in response.content.decode()
        assert '<option value="2025-03" selected>' in client.get("/kalender/2025/03/").content.decode()
        assert "Oude stage" not in client.get("/kalender/").content.decode()

    def test_entries_show_cancellation_hidden_activities_and_one_off_changes(self, client, hours, frozen):
        make_event(hours.values(), date(2026, 12, 20), time(14), "Clubstage", cancelled=True)
        make_event(hours.values(), date(2026, 12, 27), time(14), "Verborgen stage", visible=False)
        override = SessionOverride.objects.create(date=date(2027, 1, 6), kind="cancelled")
        override.groups.add(hours["Junioren"])
        override.save()
        body = text(client.get("/kalender/").content.decode())
        assert "Geannuleerd Clubstage Zondag 20/12/2026, 14:00." in body
        assert "Verborgen stage" not in body
        assert "Beperkte training Senioren Training voor de senioren" in body
        assert "Vrijdag 18/12" not in body  # ordinary trainings are never listed

    def test_json_ld_lists_the_activities_and_is_escaped(self, client, groups, frozen):
        make_event(groups.values(), date(2026, 12, 20), time(14), "Stage </script><b>")
        body = client.get("/kalender/").content.decode()
        (data,) = re.findall(r'<script type="application/ld\+json">(.*?)</script>', body)
        assert "</" not in data and "\\u003C/script\\u003E" in data
        assert '"@type": "Event"' in data and '"startDate": "2026-12-20T14:00:00+01:00"' in data


def event_post(everyone, **overrides):
    data = {
        "title": "Clubstage",
        "category": "andere",
        "date": "2027-01-10",
        "start_time": "14:00",
        "end_time": "",
        "groups": [g.pk for g in everyone.values()],
        "location_name": "Sporthal Sint-Laurens",
        "location_address": "",
        "location_map_url": "",
        "description": "",
        "visible": "on",
    }
    data.update(overrides)
    return data


def errors(response) -> str:
    form = response.context["form"]
    return " ".join(str(message) for field_errors in form.errors.values() for message in field_errors)


ADD = "wagtailsnippets_club_calendar_calendarevent:add"


class TestEventAdmin:
    def test_an_activity_is_saved_with_its_groups_and_a_revision(self, verified_admin_client, hours, frozen):
        response = verified_admin_client.post(reverse(ADD), event_post(hours))
        assert response.status_code == 302
        event = CalendarEvent.objects.get()
        assert (event.groups.count(), event.revisions.count(), event.end_time) == (2, 1, None)

    def test_a_new_activity_is_for_everyone_at_the_club_venue(self, verified_admin_client, hours, frozen):
        form = verified_admin_client.get(reverse(ADD)).context["form"]
        assert set(form.initial["groups"]) == {g.pk for g in hours.values()}
        assert "location_name" in form.initial

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"start_time": ""}, "Dit is een verplicht veld."),
            ({"end_time": "14:00"}, "later"),
            ({"end_time": "13:00"}, "later"),
            ({"groups": []}, "Dit is een verplicht veld."),
            ({"date": "2027-03-28", "start_time": "02:30"}, "zomertijd"),
        ],
    )
    def test_invalid_times_and_groups_are_refused(self, verified_admin_client, hours, frozen, fields, message):
        response = verified_admin_client.post(reverse(ADD), event_post(hours, **fields))
        assert response.status_code == 200
        assert message in errors(response)
        assert not CalendarEvent.objects.exists()

    def test_two_activities_cannot_take_over_the_same_training(self, verified_admin_client, hours, frozen):
        override = SessionOverride.objects.create(date=date(2027, 1, 9), kind="replaced", title="Open training")
        override.groups.add(hours["Junioren"])
        override.save()
        make_event(hours.values(), date(2027, 1, 9), time(10), "Gordelexamen")
        response = verified_admin_client.post(
            reverse(ADD), event_post(hours, title="Demo", date="2027-01-09", start_time="10:00")
        )
        assert "vervangen 'Demo' en 'Gordelexamen' dezelfde training" in errors(response)
        assert CalendarEvent.objects.count() == 1
        hidden = verified_admin_client.post(
            reverse(ADD), event_post(hours, title="Demo", date="2027-01-09", start_time="10:00", visible="")
        )
        assert hidden.status_code == 302

    def test_a_replacement_cannot_be_taken_over_by_two_activities(self, verified_admin_client, hours, frozen):
        make_event(hours.values(), date(2027, 1, 9), time(10), "Gordelexamen")
        make_event(hours.values(), date(2027, 1, 9), time(10), "Demo")
        data = {
            "upcoming_date": "",
            "date": "2027-01-09",
            "groups": [hours["Junioren"].pk],
            "kind": "replaced",
            "start_time": "",
            "end_time": "",
            "category": "andere",
            "title": "Open training",
            "text": "",
            "location_name": "",
            "location_address": "",
            "location_map_url": "",
            "show_on_calendar": "on",
        }
        response = verified_admin_client.post(reverse("wagtailsnippets_training_sessionoverride:add"), data)
        assert "vervangen 'Demo' en 'Gordelexamen' dezelfde training" in errors(response)
        assert not SessionOverride.objects.exists()

    def test_a_past_activity_can_be_corrected_with_a_new_revision(self, verified_admin_client, hours, frozen):
        event = make_event(hours.values(), date(2025, 5, 4), time(14))
        event.save_revision()
        url = reverse("wagtailsnippets_club_calendar_calendarevent:edit", args=[event.pk])
        response = verified_admin_client.post(url, event_post(hours, date="2025-05-04", title="Stage (verbeterd)"))
        assert response.status_code == 302
        event.refresh_from_db()
        assert (event.title, event.revisions.count()) == ("Stage (verbeterd)", 2)
        assert TrainingSlot.objects.filter(valid_from=date(2026, 9, 1)).count() == 4

    def test_the_listing_links_to_each_activity(self, verified_admin_client, groups, frozen):
        event = make_event(groups.values(), date(2027, 1, 10), time(14))
        body = verified_admin_client.get(reverse("wagtailsnippets_club_calendar_calendarevent:list")).content.decode()
        assert reverse("wagtailsnippets_club_calendar_calendarevent:edit", args=[event.pk]) in body

    def test_editors_manage_activities(self, editor_user):
        for action in ("add", "change", "delete", "view"):
            assert editor_user.has_perm(f"club_calendar.{action}_calendarevent")


class TestPrecedence:
    def test_a_cancelled_activity_cancels_the_replacement_it_wins_for_its_groups_only(self, hours, frozen):
        override = SessionOverride.objects.create(date=date(2026, 12, 23), kind="replaced", title="Open training")
        override.groups.add(*hours.values())
        override.save()
        make_event([hours["Senioren"]], date(2026, 12, 23), time(19, 30), "Gordelexamen", cancelled=True)
        sessions = {s.group_id: s for s in sessions_between(date(2026, 12, 23), date(2026, 12, 23)).sessions}
        assert sessions[hours["Senioren"].pk].status == CANCELLED
        assert sessions[hours["Junioren"].pk].status == REPLACED
        assert sessions[hours["Junioren"].pk].title == "Open training"


class TestSeed:
    def test_seed_adds_the_clubs_activities_and_the_trainings_they_replace(self, home, settings, tmp_path, frozen):
        settings.MEDIA_ROOT = tmp_path
        seed.seed_sample_content()
        events = {e.title: e for e in CalendarEvent.objects.all()}
        assert set(events) == {"Gordelexamen", "Nieuwjaarsreceptie", "Eetfestijn"}
        exam = events["Gordelexamen"]
        assert (exam.date, exam.start_time, exam.end_time) == (date(2026, 12, 18), time(19, 30), None)
        assert exam.location_address == "Wachtebeke-Dorp 21, 9185 Lochristi (Wachtebeke)"
        assert all(e.groups.count() == 2 and e.revisions.count() == 1 for e in events.values())
        replaced = {o.title: o for o in SessionOverride.objects.filter(kind="replaced")}
        assert set(replaced) == {"Gordelexamen", "Vriendjestraining"}
        (friday,) = sessions_between(date(2026, 12, 18), date(2026, 12, 18)).sessions
        assert (friday.status, friday.winning_event_id, friday.start) == (REPLACED, exam.pk, time(19, 30))

    def test_sample_events_are_only_added_on_request(self, home, frozen):
        assert seed.seed_sample_events() == 4
        events = CalendarEvent.objects.all()
        assert {e.date.weekday() for e in events} == {6}
        assert sum(e.cancelled for e in events) == 1
        assert sum(e.date < date(2026, 12, 16) for e in events) == 1
