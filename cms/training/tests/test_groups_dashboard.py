from datetime import date, datetime, time

import pytest
from django.urls import reverse

from training import clock
from training.constants import UTC
from training.models import ClosurePeriod, TrainingGroup, TrainingSlot

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # Wednesday 16/12/2026, 13:00 in Brussels


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)


@pytest.fixture
def senioren(home):
    return TrainingGroup.objects.get(name__startswith="Senioren")


def edit_url(group):
    return reverse("wagtailsnippets_training_traininggroup:edit", args=[group.pk])


def group_post(group, **overrides):
    data = {"age_label": group.age_label, "note": group.note, "order": group.order}
    data.update(overrides)
    return data


class TestFixedGroups:
    def test_there_are_exactly_two_groups_with_the_planned_labels(self, home):
        assert list(TrainingGroup.objects.values_list("name", "age_label")) == [
            ("Senioren (12+)", "12+"),
            ("Junioren (6+)", "6+"),
        ]

    def test_administrator_can_neither_add_nor_delete_a_group(self, verified_admin_client, senioren):
        assert verified_admin_client.get(reverse("wagtailsnippets_training_traininggroup:add")).status_code == 302
        assert (
            verified_admin_client.post(
                reverse("wagtailsnippets_training_traininggroup:add"), {"age_label": "x", "order": 3}
            ).status_code
            == 302
        )
        delete = reverse("wagtailsnippets_training_traininggroup:delete", args=[senioren.pk])
        assert verified_admin_client.post(delete).status_code == 302
        bulk = reverse("wagtail_bulk_action", args=("training", "traininggroup", "delete")) + f"?id={senioren.pk}"
        verified_admin_client.post(bulk)
        assert TrainingGroup.objects.count() == 2

    def test_the_name_cannot_be_changed_with_a_crafted_post(self, verified_admin_client, senioren):
        response = verified_admin_client.post(edit_url(senioren), group_post(senioren, name="Hackers", age_label="14+"))
        assert response.status_code == 302
        senioren.refresh_from_db()
        assert (senioren.name, senioren.age_label) == ("Senioren (12+)", "14+")

    def test_editor_can_change_age_label_note_and_order_but_not_add_or_delete(self, client, senioren, editor_user):
        client.force_login(editor_user)
        response = client.post(edit_url(senioren), group_post(senioren, note="Nieuwe opmerking", order=7))
        assert response.status_code == 302
        senioren.refresh_from_db()
        assert (senioren.note, senioren.order) == ("Nieuwe opmerking", 7)
        assert client.get(reverse("wagtailsnippets_training_traininggroup:add")).status_code == 302
        client.post(reverse("wagtailsnippets_training_traininggroup:delete", args=[senioren.pk]))
        assert TrainingGroup.objects.count() == 2


class TestDashboardWarnings:
    def test_warns_per_group_when_no_training_is_planned(self, verified_admin_client, frozen, home):
        body = verified_admin_client.get(reverse("wagtailadmin_home")).content.decode()
        assert "Senioren (12+): er is geen volgende training bekend." in body
        assert "Junioren (6+): er is geen volgende training bekend." in body

    def test_names_the_break_when_the_restart_is_not_known(self, verified_admin_client, frozen, senioren):
        slot = TrainingSlot.objects.create(
            group=senioren, weekday=2, start_time=time(19, 30), end_time=time(21), valid_from=date(2026, 1, 7)
        )
        slot.save_revision()
        slot.valid_until = date(2026, 12, 23)
        slot.save()
        closure = ClosurePeriod(title="Kerstvakantie", start_date=date(2026, 12, 14), end_date=date(2027, 1, 3))
        closure.save()
        closure.groups.add(senioren)
        closure.save()
        body = verified_admin_client.get(reverse("wagtailadmin_home")).content.decode()
        assert "Senioren (12+): na &#x27;Kerstvakantie&#x27; is er nog geen training gepland." in body

    def test_silent_when_every_group_has_a_next_training(self, verified_admin_client, frozen, home):
        for group in TrainingGroup.objects.all():
            TrainingSlot.objects.create(
                group=group, weekday=2, start_time=time(19, 30), end_time=time(21), valid_from=date(2026, 1, 7)
            ).save_revision()
        body = verified_admin_client.get(reverse("wagtailadmin_home")).content.decode()
        assert "geen volgende training bekend" not in body
        assert "nog geen training gepland" not in body
