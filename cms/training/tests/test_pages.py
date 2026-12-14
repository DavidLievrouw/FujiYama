"""The Training page and the home page render the schedule from the engine (M4: §4.2, R6, R12, R29)."""

import re
from datetime import date, datetime, time

import pytest

from core.models import HomePage
from training import clock
from training.constants import UTC
from training.models import ClosurePeriod, SessionOverride, TrainingGroup, TrainingSlot

WEDNESDAY_NOON = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # 13:00 in Brussels


@pytest.fixture
def groups(home):
    return {g.short_name: g for g in TrainingGroup.objects.all()}


@pytest.fixture
def hours(groups):
    """The mock-up's weekly hours."""
    for name, weekday, start, end in (
        ("Senioren", 2, time(19, 30), time(21)),
        ("Senioren", 4, time(20), time(21, 30)),
        ("Senioren", 5, time(10), time(11)),
        ("Junioren", 2, time(19, 30), time(21)),
        ("Junioren", 5, time(10), time(11)),
    ):
        TrainingSlot.objects.create(
            group=groups[name], weekday=weekday, start_time=start, end_time=end, valid_from=date(2026, 9, 1)
        )


def at(monkeypatch, moment):
    monkeypatch.setattr(clock, "now", lambda: moment)


def christmas(groups):
    closure = ClosurePeriod.objects.create(
        title="Kerstvakantie",
        start_date=date(2026, 12, 19),
        end_date=date(2027, 1, 8),
        public_message="Fijne feestdagen!",
    )
    closure.groups.add(*groups.values())
    closure.save()
    return closure


def text(body):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).replace("\u2060", "")


class TestHomeHours:
    def test_home_shows_the_weekly_hours_and_the_next_training_per_group(self, client, hours, monkeypatch):
        at(monkeypatch, WEDNESDAY_NOON)
        body = client.get("/").content.decode()
        assert '<section class="schedule" id="training">' in body
        assert "<h3>Senioren <span>12+</span></h3>" in body
        assert body.count('<li><b>Woensdag</b><span class="time">19:30\u00a0–\u2060\u00a021:00</span></li>') == 2
        assert body.count('<p class="next next--next">') == 2
        assert "Volgende training Woensdag 16/12, 19:30 – 21:00" in text(body)
        page = HomePage.objects.get()
        assert page.hours_kicker in body and page.hours_heading in body

    def test_home_says_nu_training_until_the_end_of_the_session(self, client, hours, monkeypatch):
        at(monkeypatch, datetime(2026, 12, 16, 19, 59, tzinfo=UTC))  # 20:59 in Brussels
        body = text(client.get("/").content.decode())
        assert body.count("Nu training Tot 21:00") == 2
        at(monkeypatch, datetime(2026, 12, 16, 20, 0, tzinfo=UTC))  # 21:00: the session has ended
        body = text(client.get("/").content.decode())
        assert "Nu training" not in body
        assert "Volgende training Vrijdag 18/12, 20:00 – 21:30" in body

    def test_home_shows_the_restart_during_a_break(self, client, groups, hours, monkeypatch):
        christmas(groups)
        at(monkeypatch, datetime(2026, 12, 24, 12, tzinfo=UTC))
        body = text(client.get("/").content.decode())
        assert body.count("Geen training Kerstvakantie. Hervatting op zaterdag 09/01, 10:00 – 11:00.") == 2

    def test_home_hours_follow_a_changed_slot_immediately(self, client, groups, hours, monkeypatch):
        at(monkeypatch, WEDNESDAY_NOON)
        TrainingSlot.objects.filter(group=groups["Senioren"], weekday=4).update(start_time=time(19))
        assert (
            '<b>Vrijdag</b><span class="time">19:00\u00a0–\u2060\u00a021:30</span>' in client.get("/").content.decode()
        )


class TestTrainingPage:
    def test_training_page_shows_the_hours_and_no_changes(self, client, hours, monkeypatch):
        at(monkeypatch, WEDNESDAY_NOON)
        body = client.get("/training/").content.decode()
        assert '<h2 class="sr-only">Trainingsuren per groep</h2>' in body
        assert "<h3>Junioren <span>6+</span></h3>" in body
        assert 'class="next' not in body
        assert 'class="notice"' not in body
        assert "Geen wijzigingen: alle trainingen gaan door volgens de vaste uren." in body
        assert "Wijzigingen tot en met dinsdag 26/01/2027." in text(body)

    def test_training_page_lists_upcoming_breaks_and_changes(self, client, groups, hours, monkeypatch):
        at(monkeypatch, WEDNESDAY_NOON)
        christmas(groups)
        exam = SessionOverride.objects.create(
            date=date(2027, 1, 16), kind="replaced", category="gordelexamen", title="Gordelexamen"
        )
        exam.groups.add(groups["Junioren"])
        exam.save()
        juniors_off = SessionOverride.objects.create(date=date(2027, 1, 13), kind="cancelled")
        juniors_off.groups.add(groups["Junioren"])
        juniors_off.save()
        html = client.get("/training/").content.decode()
        body = text(html)
        assert (
            "Geen training Kerstvakantie Geen training van zaterdag 19/12/2026 tot en met vrijdag 08/01/2027." in body
        )
        assert "Hervatting op zaterdag 09/01/2027." in body
        assert "Gordelexamen Junioren Gordelexamen Zaterdag 16/01/2027, 10:00 – 11:00" in body
        assert "Beperkte training Senioren Training voor de senioren Woensdag 13/01/2027" in body
        assert '<span class="label">Beperkte training</span>' in html
        assert body.index("Kerstvakantie") < body.index("Beperkte training") < body.index("Gordelexamen")

    def test_training_page_shows_the_running_break_as_a_banner(self, client, groups, hours, monkeypatch):
        christmas(groups)
        at(monkeypatch, datetime(2026, 12, 24, 12, tzinfo=UTC))
        html = client.get("/training/").content.decode()
        assert html.count('<div class="notice">') == 1
        body = text(html)
        assert "Kerstvakantie" in body and "Fijne feestdagen!" in body
        assert "Hervatting op zaterdag 09/01/2027." in body
        assert "Buiten de onderbreking hierboven zijn er geen wijzigingen." in body
