from datetime import date, datetime, time

import pytest

from core import seed
from training import clock
from training.constants import UTC
from training.models import ClosurePeriod, SessionOverride, TrainingGroup, TrainingSlot
from training.schedule import NORMAL, sessions_between
from training.selectors import load_for_search, restart_after

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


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


class TestEngineOnTheDatabase:
    def test_wall_clock_hours_stay_the_same_across_the_spring_dst_change(self, frozen, senioren):
        make_slot(senioren, 2, time(19, 30), time(21))
        window = sessions_between(date(2026, 3, 25), date(2026, 4, 1))
        assert [(s.date, s.start, s.end) for s in window.sessions] == [
            (date(2026, 3, 25), time(19, 30), time(21)),
            (date(2026, 4, 1), time(19, 30), time(21)),
        ]

    def test_sessions_run_over_the_year_boundary(self, frozen, senioren):
        make_slot(senioren, 4, time(20), time(21, 30))
        window = sessions_between(date(2026, 12, 25), date(2027, 1, 8))
        assert [s.date for s in window.sessions] == [date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 8)]

    def test_a_break_removes_sessions_for_its_groups_only_and_is_summarised(self, frozen, home, senioren):
        junioren = TrainingGroup.objects.get(name__startswith="Junioren")
        make_slot(senioren, 2, time(19, 30), time(21))
        make_slot(junioren, 2, time(19, 30), time(21))
        closure = ClosurePeriod(
            title="Kerstvakantie",
            start_date=date(2026, 12, 21),
            end_date=date(2027, 1, 3),
            public_message="Tot in het nieuwe jaar!",
        )
        closure.save()
        closure.groups.add(senioren)
        closure.save()

        window = sessions_between(date(2026, 12, 16), date(2027, 1, 6))

        by_group = {g.pk: [s.date for s in window.sessions if s.group_id == g.pk] for g in (senioren, junioren)}
        assert by_group[senioren.pk] == [date(2026, 12, 16), date(2027, 1, 6)]
        assert date(2026, 12, 23) in by_group[junioren.pk]
        (summary,) = window.closures
        assert (summary.title, summary.group_ids, summary.public_message) == (
            "Kerstvakantie",
            (senioren.pk,),
            "Tot in het nieuwe jaar!",
        )

    def test_a_range_that_ends_before_it_starts_is_a_programming_error(self, home):
        with pytest.raises(ValueError, match="before its start"):
            sessions_between(date(2026, 12, 2), date(2026, 12, 1))

    def test_statuses_are_normal_without_changes(self, frozen, senioren):
        make_slot(senioren, 2, time(19, 30), time(21))
        (session,) = sessions_between(date(2026, 12, 16), date(2026, 12, 16)).sessions
        assert session.status == NORMAL


class TestSeedAndPermissions:
    def test_seed_creates_the_mockup_hours_with_a_revision(self, home, settings, tmp_path, frozen):
        settings.MEDIA_ROOT = tmp_path
        seed.seed_sample_content()
        slots = TrainingSlot.objects.select_related("group")
        assert slots.count() == 5
        assert {s.valid_from for s in slots} == {date(2026, 12, 16)}
        assert all(s.revisions.count() == 1 for s in slots)
        senioren_days = sorted(s.weekday for s in slots if s.group.name.startswith("Senioren"))
        assert senioren_days == [2, 4, 5]
        closure = ClosurePeriod.objects.get()
        assert (closure.title, closure.start_date, closure.end_date) == (
            "Kerstvakantie",
            date(2026, 12, 19),
            date(2027, 1, 2),
        )
        assert closure.groups.count() == TrainingGroup.objects.count() == 2
        assert closure.revisions.count() == 1
        # The juniors start on 09/01: only their Wednesday 06/01 is cancelled, for them alone.
        override = SessionOverride.objects.get(kind="cancelled")
        assert (override.date, override.kind) == (date(2027, 1, 6), "cancelled")
        assert [g.name for g in override.groups.all()] == ["Junioren (6+)"]
        assert override.text == "De junioren starten het nieuwe jaar op zaterdag 09/01/2027."
        data = load_for_search(clock.now())
        restarts = {g.name: restart_after(g.pk, closure.end_date, data).date for g in TrainingGroup.objects.all()}
        assert restarts == {"Senioren (12+)": date(2027, 1, 6), "Junioren (6+)": date(2027, 1, 9)}

    @pytest.mark.parametrize(
        ("today", "expected"),
        [
            (date(2026, 12, 16), (date(2026, 12, 19), date(2027, 1, 2))),
            (date(2027, 1, 2), (date(2026, 12, 19), date(2027, 1, 2))),
            (date(2027, 1, 3), (date(2027, 12, 19), date(2028, 1, 2))),
        ],
    )
    def test_seeded_christmas_break_is_the_one_that_has_not_ended(self, today, expected):
        assert seed.christmas_break_dates(today) == expected

    def test_editors_manage_hours_and_breaks_but_only_edit_groups(self, editor_user):
        for model in ("trainingslot", "closureperiod", "sessionoverride"):
            for action in ("add", "change", "delete", "view"):
                assert editor_user.has_perm(f"training.{action}_{model}")
        assert editor_user.has_perm("training.change_traininggroup")
        assert not editor_user.has_perm("training.add_traininggroup")
        assert not editor_user.has_perm("training.delete_traininggroup")
