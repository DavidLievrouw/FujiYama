"""The simplified Dutch admin of M6 (§6a, §9.3, §9c.2): menu per role, dashboard, guide, users and language."""

import re
from datetime import date, datetime, time
from html import unescape

import pytest
from axes.models import AccessAttempt
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice
from wagtail.admin.menu import admin_menu, settings_menu

from club_calendar.models import CalendarEvent
from contact.models import ContactMessage
from core import seed
from core.admin_links import public_url
from core.management.commands.compile_admin_messages import compile_po, project_catalogs
from core.models import ClubInformation, Trainer
from core.tests.test_accounts import _FormFields
from training import clock
from training.constants import BRUSSELS
from training.models import ClosurePeriod, FaqItem, TrainingGroup, TrainingSlot

PASSWORD = "correct horse battery"


@pytest.fixture
def seeded(home, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    seed.seed_sample_content()
    return home


def verify(client, user):
    """Signs the client in with a confirmed second factor."""
    device = TOTPDevice.objects.create(user=user, name="default", confirmed=True)
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    return client


def form_data(client, url, **overrides):
    parser = _FormFields()
    parser.feed(client.get(url).content.decode())
    return {**parser.values, **overrides}


def menu_labels(rf, user, menu=admin_menu):
    reverse("wagtailadmin_home")  # loads the admin URLconf, which registers the menu items
    request = rf.get("/beheer/")
    request.user = user
    user.is_verified = lambda: True
    return [str(item.label) for item in sorted(menu.menu_items_for_request(request), key=lambda item: item.order)]


def visible_text(html: str) -> str:
    html = re.sub(r"(?s)<(script|style|template)\b.*?</\1>", " ", html)
    html = re.sub(r"(?s)<!--.*?-->", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", unescape(html))


class TestMenu:
    EDITOR_MENU = [
        "Pagina's",
        "Training",
        "Kalender",
        "Trainers",
        "Veelgestelde vragen",
        "Berichten",
        "Afbeeldingen",
        "Instellingen",
        "Handleiding",
    ]

    def test_editor_sees_exactly_the_planned_items(self, rf, home, editor_user):
        assert menu_labels(rf, editor_user) == self.EDITOR_MENU
        assert menu_labels(rf, editor_user, settings_menu) == ["Contactgegevens"]

    def test_administrator_also_sees_users_redirects_and_technical_settings(self, rf, home, admin_user):
        # Wagtail 7 lists Gebruikers under Instellingen.
        assert menu_labels(rf, admin_user) == self.EDITOR_MENU
        assert sorted(menu_labels(rf, admin_user, settings_menu)) == [
            "Contactgegevens",
            "Doorverwijzingen",
            "Gebruikers",
            "Technische instellingen",
        ]

    def test_pages_is_a_plain_link_to_the_home_listing_for_everyone(self, rf, home, editor_user, admin_user):
        for user in (editor_user, admin_user):
            request = rf.get("/beheer/")
            request.user = user
            user.is_verified = lambda: True
            (item,) = [i for i in admin_menu.menu_items_for_request(request) if i.name == "explorer"]
            assert item.url == reverse("wagtailadmin_explore", args=[home.pk])

    def test_there_is_no_sidebar_search(self, client, home, editor_user):
        client.force_login(editor_user)
        html = client.get(reverse("wagtailadmin_home")).content.decode()
        assert "wagtail.sidebar.SearchModule" not in html
        assert "wagtail.sidebar.MainMenuModule" in html

    def test_hiding_a_menu_is_not_the_protection(self, client, home, editor_user):
        client.force_login(editor_user)
        for url in (reverse("wagtailusers_users:index"), reverse("wagtailredirects:index")):
            response = client.get(url)
            assert response.status_code == 302 and response["Location"] == "/beheer/"

    @pytest.mark.parametrize("model", ["trainer", "faqitem"])
    def test_reordering_is_a_visible_button(self, client, home, editor_user, model):
        app = "core" if model == "trainer" else "training"
        client.force_login(editor_user)
        index = reverse(f"wagtailsnippets_{app}_{model}:list")
        html = client.get(index).content.decode()
        header = html.split('class="w-slim-header', 1)[1].split("</header>", 1)[0]
        assert "Volgorde wijzigen" in header and "?ordering=sort_order" in header
        assert "Pas item volgorde aan" not in html


class TestDashboard:
    NOW = datetime(2026, 12, 16, 13, 0, tzinfo=BRUSSELS)

    @pytest.fixture(autouse=True)
    def frozen(self, monkeypatch):
        monkeypatch.setattr(clock, "now", lambda: self.NOW)

    def dashboard(self, client, user):
        if user.is_superuser:
            client = verify(Client(), user)
        else:
            client.force_login(user)
        return client.get(reverse("wagtailadmin_home")).content.decode()

    def test_quick_start_offers_the_four_tasks_and_the_guide(self, client, home, editor_user):
        body = self.dashboard(client, editor_user)
        for label, url in (
            ("Periode zonder training toevoegen", reverse("wagtailsnippets_training_closureperiod:add")),
            ("Activiteit toevoegen", reverse("wagtailsnippets_club_calendar_calendarevent:add")),
            ("Training verplaatsen of vervangen", reverse("wagtailsnippets_training_sessionoverride:add")),
            ("Contactgegevens wijzigen", reverse("wagtailsettings:edit", args=["core", "clubinformation"])),
        ):
            assert label in body and f'href="{url}"' in body
        assert reverse("handleiding") in body
        assert "guide.wagtail.org" not in body

    def test_new_messages_are_announced(self, client, home, editor_user):
        assert "Nieuwe berichten" not in self.dashboard(client, editor_user)
        ContactMessage.objects.create(name="Test", email="t@example.test", message="Hallo")
        body = self.dashboard(client, editor_user)
        assert "Nieuwe berichten (1)" in body and reverse("berichten:index") + "?status=new" in body

    def test_no_activities_until_the_end_of_next_month(self, client, home, editor_user):
        assert "Er staan geen activiteiten gepland" in self.dashboard(client, editor_user)
        event = CalendarEvent.objects.create(
            title="Gordelexamen", category="gordelexamen", date=date(2027, 1, 31), start_time=time(19)
        )
        assert "Er staan geen activiteiten gepland" not in self.dashboard(client, editor_user)
        for change in (
            {"cancelled": True},
            {"cancelled": False, "visible": False},
            {"visible": True, "date": date(2027, 2, 1)},
        ):
            CalendarEvent.objects.filter(pk=event.pk).update(**change)
            assert "Er staan geen activiteiten gepland" in self.dashboard(client, editor_user)

    def test_mail_off_is_shown_to_administrators_only(self, client, settings, home, admin_user, editor_user):
        settings.SMTP_ENABLED = False
        assert "E-mailmeldingen staan uit" not in self.dashboard(client, editor_user)
        assert "E-mailmeldingen staan uit" in self.dashboard(client, admin_user)
        settings.SMTP_ENABLED = True
        assert "E-mailmeldingen staan uit" not in self.dashboard(client, admin_user)


class TestGuide:
    def test_editors_get_the_guide_without_the_administrator_sections(self, client, home, editor_user):
        client.force_login(editor_user)
        body = client.get(reverse("handleiding")).content.decode()
        assert "Geen training (vakantie of sluiting)" in body
        assert "Gebruikers beheren" not in body

    def test_administrators_also_get_their_sections(self, home, admin_user):
        body = verify(Client(), admin_user).get(reverse("handleiding")).content.decode()
        assert "Gebruikers beheren (beheerders)" in body and "Technische instellingen (beheerders)" in body


class TestTimeInputs:
    def test_time_pickers_offer_half_hours(self, verified_admin_client, home):
        for url in (
            reverse("wagtailsnippets_club_calendar_calendarevent:add"),
            reverse("wagtailsnippets_training_trainingslot:add"),
            reverse("wagtailsnippets_training_sessionoverride:add"),
        ):
            html = verified_admin_client.get(url).content.decode()
            assert html.count('"step": 30') >= 2, url


class TestViewOnSite:
    def test_public_url_per_item(self, seeded):
        event = CalendarEvent.objects.create(
            title="Stage", category="andere", date=date(2027, 3, 6), start_time=time(10)
        )
        assert public_url(event) == "/kalender/2027/03/"
        assert public_url(Trainer.objects.first()) == "/over-ons/"
        assert public_url(ClubInformation.objects.first()) == "/contact/"
        for item in (TrainingSlot.objects.first(), FaqItem.objects.first()):
            assert public_url(item) == "/training/"

    def test_saving_a_trainer_links_to_the_page_that_shows_it(self, seeded, admin_user):
        client = verify(Client(), admin_user)
        url = reverse("wagtailsnippets_core_trainer:edit", args=[Trainer.objects.first().pk])
        response = client.post(url, form_data(client, url), follow=True)
        body = response.content.decode()
        assert "Bekijk op de website" in body and 'href="/over-ons/"' in body

    def test_saving_a_closure_links_to_the_training_page(self, seeded, admin_user, monkeypatch):
        monkeypatch.setattr(clock, "now", lambda: TestDashboard.NOW)
        client = verify(Client(), admin_user)
        url = reverse("wagtailsnippets_training_closureperiod:add")
        data = form_data(
            client,
            url,
            title="Paasvakantie",
            start_date="05/04/2027",
            end_date="16/04/2027",
            groups=[str(pk) for pk in TrainingGroup.objects.values_list("pk", flat=True)],
        )
        response = client.post(url, data, follow=True)
        assert ClosurePeriod.objects.filter(title="Paasvakantie").exists()
        assert 'href="/training/"' in response.content.decode()


class TestUsers:
    def test_list_shows_role_and_yes_no(self, home, admin_user, editor_user):
        body = verify(Client(), admin_user).get(reverse("wagtailusers_users:index")).content.decode()
        text = visible_text(body)
        assert "Rol" in text and "Beheerder" in text and "Redacteur" in text
        assert "True" not in text and "False" not in text
        assert "Ja" in text

    def test_an_assigned_password_is_temporary(self, home, admin_user):
        client = verify(Client(), admin_user)
        url = reverse("wagtailusers_users:add")
        data = form_data(
            client,
            url,
            email="new@example.test",
            first_name="Nora",
            last_name="Nieuw",
            password1="a temporary pass phrase",
            password2="a temporary pass phrase",
        )
        assert client.post(url, data).status_code == 302
        assert get_user_model().objects.get(email="new@example.test").must_change_password is True

    def test_editing_without_a_password_keeps_the_flag_off(self, home, admin_user, editor_user):
        client = verify(Client(), admin_user)
        url = reverse("wagtailusers_users:edit", args=[editor_user.pk])
        assert client.post(url, form_data(client, url, first_name="Elise")).status_code == 302
        editor_user.refresh_from_db()
        assert (editor_user.first_name, editor_user.must_change_password) == ("Elise", False)
        data = form_data(client, url, password1="another temporary phrase", password2="another temporary phrase")
        assert client.post(url, data).status_code == 302
        editor_user.refresh_from_db()
        assert editor_user.must_change_password is True


class TestUnlock:
    def block(self, email, ip="203.0.113.10"):
        anonymous = Client()
        for _ in range(5):
            anonymous.post(
                "/beheer/login/",
                {"username": email, "password": "wrong password"},
                HTTP_X_REAL_IP=ip,
                HTTP_USER_AGENT="pytest",
            )

    def test_administrator_unblocks_one_account(self, home, admin_user, editor_user):
        other = get_user_model().objects.create_user(email="other@example.test", password=PASSWORD, is_staff=True)
        self.block(editor_user.email)
        self.block(other.email)
        client = verify(Client(), admin_user)
        edit_url = reverse("wagtailusers_users:edit", args=[editor_user.pk])
        unlock_url = reverse("wagtailusers_users:unlock", args=[editor_user.pk])
        assert unlock_url in client.get(edit_url).content.decode()
        assert "Deblokkeren" in client.get(unlock_url).content.decode()

        response = client.post(unlock_url, follow=True)
        assert response.redirect_chain[-1][0] == edit_url
        assert "kan zich opnieuw aanmelden" in response.content.decode()
        assert not AccessAttempt.objects.filter(username=editor_user.email).exists()
        assert AccessAttempt.objects.filter(username=other.email).exists()

    def test_editor_and_unverified_administrator_cannot_unblock(self, home, admin_user, editor_user):
        self.block(editor_user.email)
        unlock_url = reverse("wagtailusers_users:unlock", args=[editor_user.pk])
        editor = Client()
        editor.force_login(editor_user)
        response = editor.post(unlock_url)
        assert response.status_code == 302 and response["Location"] == "/beheer/"
        # An administrator who has not passed the second factor is sent to it first (R42).
        TOTPDevice.objects.create(user=admin_user, name="default", confirmed=True)
        unverified = Client()
        unverified.force_login(admin_user)
        response = unverified.post(unlock_url)
        assert response.status_code == 302 and "2fa" in response["Location"]
        assert AccessAttempt.objects.filter(username=editor_user.email).exists()


def test_root_page_has_a_dutch_title(home):
    assert home.get_parent().title == "Alle pagina's"


class TestLanguage:
    """§6a admin language: the screens of the simplified menu show no English Wagtail words."""

    ENGLISH = re.compile(
        r"\b(Root|LIVE|Live|live|Dashboard|Error 404|Wagtail|Workflows?|Bulk|True|False|2FA|Editor Guide|"
        r"What's new|Choose|Edit this|Default|English|Deutsch|Administrators)\b"
    )

    def test_catalog_is_compiled(self):
        (po_path,) = project_catalogs()
        assert po_path.with_suffix(".mo").read_bytes() == compile_po(po_path)
        with translation.override("nl-be"):
            assert translation.gettext("Dashboard") == "Startscherm"

    def test_account_offers_no_language_or_time_zone_choice(self, client, home, editor_user):
        client.force_login(editor_user)
        body = client.get(reverse("wagtailadmin_account")).content.decode()
        assert "Voorkeurstaal" not in body and "tijdzone" not in body
        assert "Standaard" in body

    def test_main_screens_per_role(self, seeded, admin_user, editor_user):
        ContactMessage.objects.create(name="Test", email="t@example.test", message="Hallo")
        slot = TrainingSlot.objects.first()
        shared = [
            reverse("wagtailadmin_home"),
            reverse("wagtailadmin_explore", args=[seeded.pk]),
            reverse("wagtailadmin_pages:edit", args=[seeded.pk]),
            reverse("wagtailadmin_pages:history", args=[seeded.pk]),
            reverse("wagtailsnippets_training_trainingslot:list"),
            reverse("wagtailsnippets_training_trainingslot:edit", args=[slot.pk]),
            reverse("wagtailsnippets_training_closureperiod:add"),
            reverse("wagtailsnippets_training_sessionoverride:add"),
            reverse("wagtailsnippets_training_traininggroup:list"),
            reverse("wagtailsnippets_club_calendar_calendarevent:list"),
            reverse("wagtailsnippets_club_calendar_calendarevent:add"),
            reverse("wagtailsnippets_core_trainer:list"),
            reverse("wagtailsnippets_training_faqitem:list"),
            reverse("wagtailimages:index"),
            reverse("berichten:index"),
            reverse("berichten:inspect", args=[ContactMessage.objects.get().pk]),
            reverse("wagtailadmin_account"),
            reverse("handleiding"),
            "/beheer/bestaat-niet/",
        ]
        administrator_only = [
            reverse("wagtailadmin_explore_root"),
            reverse("wagtailusers_users:index"),
            reverse("wagtailusers_users:edit", args=[editor_user.pk]),
            reverse("wagtailusers_users:add"),
            reverse("wagtail_2fa_device_list", args=[editor_user.pk]),
        ]
        found = []
        for user, urls in ((editor_user, shared), (admin_user, shared + administrator_only)):
            client = verify(Client(), user)
            for url in urls:
                response = client.get(url, follow=True)
                assert response.status_code in (200, 404), url
                words = set(self.ENGLISH.findall(visible_text(response.content.decode())))
                if words:
                    found.append((user.email, url, sorted(words)))
        assert found == []
