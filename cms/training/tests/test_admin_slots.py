from datetime import date, datetime, time

import pytest
from django.urls import reverse

from training import clock
from training.constants import UTC
from training.models import TrainingGroup, TrainingSlot

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # Wednesday 16/12/2026, 13:00 in Brussels
TODAY = date(2026, 12, 16)


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)


@pytest.fixture
def groups(home):
    return {g.name.split()[0]: g for g in TrainingGroup.objects.all()}


@pytest.fixture
def senioren(groups):
    return groups["Senioren"]


@pytest.fixture
def junioren(groups):
    return groups["Junioren"]


@pytest.fixture
def admin(verified_admin_client):
    return verified_admin_client


def make_slot(group, weekday, start, end, valid_from=date(2026, 1, 7), valid_until=None):
    slot = TrainingSlot.objects.create(
        group=group,
        weekday=weekday,
        start_time=start,
        end_time=end,
        valid_from=valid_from,
        valid_until=valid_until,
    )
    slot.save_revision()
    return slot


def slot_post(group, **overrides):
    data = {
        "group": group.pk,
        "weekday": 2,
        "start_time": "19:30",
        "end_time": "21:00",
        "valid_from": "2026-12-17",
        "valid_until": "",
        "location_name": "",
        "location_address": "",
        "location_map_url": "",
    }
    data.update(overrides)
    return data


def errors(response) -> str:
    form = response.context["form"]
    return " ".join(str(message) for field_errors in form.errors.values() for message in field_errors)


class TestSlots:
    def test_slot_can_be_added_with_a_revision(self, admin, frozen, senioren):
        response = admin.post(reverse("wagtailsnippets_training_trainingslot:add"), slot_post(senioren))
        assert response.status_code == 302
        slot = TrainingSlot.objects.get()
        assert slot.valid_from == date(2026, 12, 17)
        assert slot.revisions.count() == 1

    def test_editor_can_manage_slots(self, client, frozen, senioren, editor_user):
        client.force_login(editor_user)
        assert client.get(reverse("wagtailsnippets_training_trainingslot:list")).status_code == 200
        assert client.post(reverse("wagtailsnippets_training_trainingslot:add"), slot_post(senioren)).status_code == 302

    def test_new_slot_cannot_start_in_the_past(self, admin, frozen, senioren):
        response = admin.post(
            reverse("wagtailsnippets_training_trainingslot:add"), slot_post(senioren, valid_from="2026-12-09")
        )
        assert response.status_code == 200
        assert "terugwerkende kracht" in errors(response)
        assert not TrainingSlot.objects.exists()

    def test_new_slot_starting_today_after_its_start_time_is_rejected(self, admin, frozen, senioren):
        response = admin.post(
            reverse("wagtailsnippets_training_trainingslot:add"),
            slot_post(senioren, valid_from="2026-12-16", start_time="10:00", end_time="11:00"),
        )
        assert "terugwerkende kracht" in errors(response)
        later = admin.post(
            reverse("wagtailsnippets_training_trainingslot:add"), slot_post(senioren, valid_from="2026-12-16")
        )
        assert later.status_code == 302

    def test_end_must_follow_start(self, admin, frozen, senioren):
        response = admin.post(
            reverse("wagtailsnippets_training_trainingslot:add"), slot_post(senioren, end_time="19:30")
        )
        assert "Het einde moet later zijn dan het begin." in errors(response)

    def test_sunday_hour_lost_to_summer_time_is_rejected(self, admin, frozen, senioren):
        response = admin.post(
            reverse("wagtailsnippets_training_trainingslot:add"),
            slot_post(senioren, weekday=6, start_time="02:30", end_time="03:30"),
        )
        assert "zomertijd" in errors(response)

    def test_overlapping_hours_of_one_group_are_rejected_but_other_groups_may_overlap(
        self, admin, frozen, senioren, junioren
    ):
        make_slot(senioren, 2, time(19, 30), time(21), valid_from=date(2026, 12, 17))
        clash = admin.post(
            reverse("wagtailsnippets_training_trainingslot:add"),
            slot_post(senioren, start_time="20:00", end_time="21:30"),
        )
        assert "overlapt" in errors(clash)
        other = admin.post(reverse("wagtailsnippets_training_trainingslot:add"), slot_post(junioren))
        assert other.status_code == 302

    def test_slot_with_history_cannot_change_its_past(self, admin, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        data = slot_post(senioren, valid_from="2026-01-07", start_time="19:00")
        response = admin.post(reverse("wagtailsnippets_training_trainingslot:edit", args=[slot.pk]), data)
        assert "heeft al plaatsgevonden" in errors(response)
        slot.refresh_from_db()
        assert slot.start_time == time(19, 30)

    def test_slot_with_history_can_still_be_stopped_for_the_future(self, admin, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        data = slot_post(senioren, valid_from="2026-01-07", valid_until="2026-12-16")
        assert (
            admin.post(reverse("wagtailsnippets_training_trainingslot:edit", args=[slot.pk]), data).status_code == 302
        )
        slot.refresh_from_db()
        assert slot.valid_until == date(2026, 12, 16)

    def test_stopping_a_slot_before_its_past_sessions_is_rejected(self, admin, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        data = slot_post(senioren, valid_from="2026-01-07", valid_until="2026-06-30")
        response = admin.post(reverse("wagtailsnippets_training_trainingslot:edit", args=[slot.pk]), data)
        assert "heeft al plaatsgevonden" in errors(response)

    def test_slot_without_history_can_be_edited_and_deleted(self, admin, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21), valid_from=date(2026, 12, 23))
        edit = admin.post(
            reverse("wagtailsnippets_training_trainingslot:edit", args=[slot.pk]),
            slot_post(senioren, valid_from="2026-12-23", start_time="19:00"),
        )
        assert edit.status_code == 302
        delete = admin.post(reverse("wagtailsnippets_training_trainingslot:delete", args=[slot.pk]))
        assert delete.status_code == 302
        assert not TrainingSlot.objects.exists()

    def test_slot_with_history_cannot_be_deleted(self, admin, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        admin.post(reverse("wagtailsnippets_training_trainingslot:delete", args=[slot.pk]))
        assert TrainingSlot.objects.filter(pk=slot.pk).exists()

    def test_slot_with_history_cannot_be_bulk_deleted(self, admin, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21))
        url = reverse("wagtail_bulk_action", args=("training", "trainingslot", "delete")) + f"?id={slot.pk}"
        admin.post(url, {})
        assert TrainingSlot.objects.filter(pk=slot.pk).exists()

    def test_restoring_old_hours_cannot_bypass_the_history_rule(self, admin, frozen, senioren):
        slot = make_slot(senioren, 2, time(19, 30), time(21), valid_from=date(2026, 12, 23))
        first_revision = slot.latest_revision
        slot.start_time = time(19, 0)
        slot.save()
        slot.save_revision()
        # The slot now has history in the past only if its first day passed; make it so and try to restore.
        TrainingSlot.objects.filter(pk=slot.pk).update(valid_from=date(2026, 1, 7))
        url = reverse("wagtailsnippets_training_trainingslot:revisions_revert", args=[slot.pk, first_revision.pk])
        admin.post(url, slot_post(senioren, valid_from="2026-12-23"))
        slot.refresh_from_db()
        assert slot.start_time == time(19, 0)
