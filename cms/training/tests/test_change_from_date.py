from datetime import date, datetime, time

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from training import clock
from training.constants import UTC
from training.models import SessionOverride, TrainingGroup, TrainingSlot
from training.schedule import sessions_between

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # Wednesday 16/12/2026, 13:00 in Brussels


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)


@pytest.fixture
def senioren(home):
    return TrainingGroup.objects.get(name__startswith="Senioren")


def make_slot(group, weekday, start, end, valid_from=date(2026, 1, 7), valid_until=None):
    slot = TrainingSlot.objects.create(
        group=group, weekday=weekday, start_time=start, end_time=end, valid_from=valid_from, valid_until=valid_until
    )
    slot.save_revision()
    return slot


def post_data(**overrides):
    data = {"effective_date": "2027-01-06", "weekday": 2, "start_time": "20:00", "end_time": "21:30"}
    data.update(overrides)
    return data


def url(slot):
    return reverse("training_change_from_date", args=[slot.pk])


def errors(response) -> str:
    form = response.context["form"]
    return " ".join(str(message) for field_errors in form.errors.values() for message in field_errors)


def times(group, from_date, to_date):
    window = sessions_between(from_date, to_date)
    return [(s.date, s.start, s.end) for s in window.sessions if s.group_id == group.pk]


class TestChangeFromDate:
    def test_page_shows_the_current_hours(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        response = verified_admin_client.get(url(slot))
        assert response.status_code == 200
        assert response.context["form"].initial["start_time"] == time(19, 30)

    def test_old_hours_end_the_day_before_and_new_hours_start_on_the_date(
        self, verified_admin_client, frozen, senioren
    ):
        slot = make_slot(senioren, 2, time(19, 30), time(21), valid_until=date(2027, 6, 30))
        slot.location_name = "Andere zaal"
        slot.save()
        before = times(senioren, date(2026, 10, 1), date(2026, 12, 15))

        response = verified_admin_client.post(url(slot), post_data())

        assert response.status_code == 302
        old, new = TrainingSlot.objects.order_by("valid_from")
        assert old.pk == slot.pk
        assert old.valid_until == date(2027, 1, 5)
        assert (new.valid_from, new.valid_until) == (date(2027, 1, 6), date(2027, 6, 30))
        assert (new.start_time, new.end_time) == (time(20), time(21, 30))
        assert new.location_name == "Andere zaal"
        assert times(senioren, date(2026, 10, 1), date(2026, 12, 15)) == before
        assert times(senioren, date(2027, 1, 6), date(2027, 1, 6)) == [(date(2027, 1, 6), time(20), time(21, 30))]
        assert times(senioren, date(2027, 1, 5), date(2027, 1, 5)) == []

    def test_both_slots_get_a_revision_by_the_user(self, verified_admin_client, admin_user, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        verified_admin_client.post(url(slot), post_data())
        for stored in TrainingSlot.objects.all():
            assert stored.latest_revision.user == admin_user
        assert TrainingSlot.objects.get(pk=slot.pk).revisions.count() == 2

    def test_a_date_in_the_past_is_rejected_and_nothing_changes(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        response = verified_admin_client.post(url(slot), post_data(effective_date="2026-12-09"))
        assert response.status_code == 200
        assert errors(response)
        assert TrainingSlot.objects.count() == 1
        assert TrainingSlot.objects.get().valid_until is None

    def test_the_date_must_come_after_the_start_of_the_current_hours(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21), valid_from=date(2026, 12, 30))
        response = verified_admin_client.post(url(slot), post_data(effective_date="2026-12-30"))
        assert response.status_code == 200
        assert TrainingSlot.objects.count() == 1

    def test_a_date_after_the_current_hours_end_is_rejected(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21), valid_until=date(2027, 1, 31))
        response = verified_admin_client.post(url(slot), post_data(effective_date="2027-02-03"))
        assert response.status_code == 200
        assert TrainingSlot.objects.count() == 1

    def test_today_is_allowed_while_todays_session_has_not_started(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        response = verified_admin_client.post(url(slot), post_data(effective_date="2026-12-16"))
        assert response.status_code == 302
        assert TrainingSlot.objects.get(pk=slot.pk).valid_until == date(2026, 12, 15)

    def test_today_is_rejected_once_todays_session_has_started(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 2, time(10), time(11))
        response = verified_admin_client.post(url(slot), post_data(effective_date="2026-12-16"))
        assert response.status_code == 200
        assert TrainingSlot.objects.get(pk=slot.pk).valid_until is None

    def test_new_hours_must_not_overlap_other_hours_of_the_group(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        make_slot(senioren, 2, time(21), time(22))
        response = verified_admin_client.post(url(slot), post_data(start_time="20:30", end_time="21:30"))
        assert response.status_code == 200
        assert TrainingSlot.objects.count() == 2

    def test_a_future_change_may_not_lose_its_training_day(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 4, time(20), time(21, 30))
        change = SessionOverride(date=date(2026, 12, 25), kind="cancelled")
        change.save()
        change.groups.add(senioren)
        change.save()
        response = verified_admin_client.post(url(slot), post_data(effective_date="2026-12-20", weekday=1))
        assert response.status_code == 200
        assert TrainingSlot.objects.count() == 1

    def test_editor_can_use_it(self, client, frozen, senioren, editor_user):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        client.force_login(editor_user)
        assert client.post(url(slot), post_data()).status_code == 302
        assert TrainingSlot.objects.count() == 2

    def test_user_without_the_permission_is_sent_away(self, client, frozen, senioren, db):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        user = get_user_model().objects.create_user(
            email="viewer@example.test", password="correct horse battery", first_name="Vic", last_name="Viewer"
        )
        user.user_permissions.add(Permission.objects.get(codename="access_admin"))
        client.force_login(user)
        response = client.post(url(slot), post_data())
        assert response.status_code == 302
        assert TrainingSlot.objects.count() == 1

    def test_unknown_slot_is_a_404(self, verified_admin_client, frozen, home):
        assert verified_admin_client.get(reverse("training_change_from_date", args=[999999])).status_code == 404

    def test_listing_offers_the_action(self, verified_admin_client, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        body = verified_admin_client.get(reverse("wagtailsnippets_training_trainingslot:list")).content.decode()
        assert reverse("wagtailsnippets_training_trainingslot:edit", args=[slot.pk]) in body
        assert url(slot) in body
        assert "Wijzig vanaf datum" in body
