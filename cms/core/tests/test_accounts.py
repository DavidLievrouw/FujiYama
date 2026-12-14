from html.parser import HTMLParser

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from django_otp.plugins.otp_totp.models import TOTPDevice

PASSWORD = "correct horse battery"
LOGIN = "/beheer/login/"


def login(client, email, password, ip="203.0.113.10", user_agent="pytest"):
    return client.post(
        LOGIN,
        {"username": email, "password": password},
        HTTP_X_REAL_IP=ip,
        HTTP_USER_AGENT=user_agent,
    )


def test_user_is_created_with_canonical_email(db):
    user = get_user_model().objects.create_user(email="  Mixed.Case@Example.TEST ", password=PASSWORD)
    assert user.email == "mixed.case@example.test"
    assert get_user_model().objects.get_by_natural_key("MIXED.case@example.test") == user


def test_login_is_case_insensitive_and_generic_on_failure(client, admin_user):
    assert login(client, "ADMIN@example.test", PASSWORD).status_code == 302
    client.logout()
    unknown = login(client, "nobody@example.test", "wrong password", ip="203.0.113.20")
    known = login(client, "admin@example.test", "wrong password", ip="203.0.113.21")
    assert unknown.status_code == known.status_code == 200
    assert [e for e in unknown.context["form"].errors.get("__all__", [])] == [
        e for e in known.context["form"].errors.get("__all__", [])
    ]


def test_password_reset_disabled_without_smtp(client, db):
    assert reverse("wagtailadmin_password_reset") and not client.get("/beheer/password_reset/").status_code == 200
    assert mail.outbox == []


class TestLockout:
    """R39: five failures per IP + e-mail block that pair for 15 minutes; everything else stays independent."""

    def fail(self, client, times, email="admin@example.test", **kwargs):
        return [login(client, email, "wrong password", **kwargs) for _ in range(times)]

    def test_fifth_failure_blocks_even_the_correct_password(self, client, admin_user):
        responses = self.fail(client, 5)
        assert [r.status_code for r in responses[:4]] == [200] * 4
        assert responses[4].status_code == 429
        blocked = login(client, "admin@example.test", PASSWORD)
        assert blocked.status_code == 429
        assert "Aanmelden tijdelijk geblokkeerd" in blocked.content.decode()

    def test_casing_and_user_agent_variations_share_one_counter(self, client, admin_user):
        for index, email in enumerate(["admin@example.test", "ADMIN@example.test", "Admin@Example.Test"] * 2):
            response = login(client, email, "wrong password", user_agent=f"agent-{index}")
            if index >= 4:
                assert response.status_code == 429
                break
        assert login(client, "admin@example.test", PASSWORD, user_agent="another").status_code == 429

    def test_other_ip_and_other_email_are_independent(self, client, admin_user, editor_user):
        self.fail(client, 5)
        assert login(client, "admin@example.test", PASSWORD, ip="203.0.113.99").status_code == 302
        client.logout()
        assert login(client, "editor@example.test", PASSWORD).status_code == 302

    def test_success_resets_the_counter(self, client, admin_user):
        self.fail(client, 4)
        assert login(client, "admin@example.test", PASSWORD).status_code == 302
        client.logout()
        assert [r.status_code for r in self.fail(client, 4)] == [200] * 4

    def test_block_expires_and_is_not_extended_by_blocked_attempts(self, client, admin_user):
        from datetime import timedelta

        from axes.models import AccessAttempt
        from django.utils import timezone

        self.fail(client, 5)
        login(client, "admin@example.test", "wrong password")  # blocked attempt must not extend the block
        AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=16))
        assert login(client, "admin@example.test", PASSWORD).status_code == 302


class TestTwoFactorScope:
    def test_public_pages_are_not_blocked_for_an_unverified_administrator(self, client, home, admin_user):
        client.force_login(admin_user)
        assert client.get("/").status_code == 200

    def test_admin_requires_otp_enrolment_for_administrators(self, client, home, admin_user):
        client.force_login(admin_user)
        response = client.get("/beheer/")
        assert response.status_code == 302
        assert "2fa" in response["Location"]

    def test_editor_without_device_needs_no_otp(self, client, home, editor_user):
        client.force_login(editor_user)
        assert client.get("/beheer/").status_code == 200

    def test_editor_with_confirmed_device_must_verify(self, client, home, editor_user):
        TOTPDevice.objects.create(user=editor_user, name="default", confirmed=True)
        client.force_login(editor_user)
        response = client.get("/beheer/")
        assert response.status_code == 302
        assert "2fa/auth" in response["Location"]


class _FormFields(HTMLParser):
    """Collects the current values of every named input/select/textarea so a test can post the page unchanged."""

    def __init__(self):
        super().__init__()
        self.values = {}
        self._select = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        name = attributes.get("name")
        if tag == "select" and name:
            self._select = name
            self.values.setdefault(name, "")
        elif tag == "option" and self._select and "selected" in attributes:
            self.values[self._select] = attributes.get("value", "")
        elif tag == "input" and name:
            kind = attributes.get("type", "text")
            if kind in {"checkbox", "radio"}:
                if "checked" in attributes:
                    self.values[name] = attributes.get("value", "on")
            elif kind not in {"submit", "button", "file"}:
                self.values[name] = attributes.get("value", "")

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None


def account_form_data(client, **overrides):
    parser = _FormFields()
    parser.feed(client.get(reverse("wagtailadmin_account")).content.decode())
    return {**parser.values, **overrides}


class TestForcedPasswordChange:
    @pytest.fixture
    def temp_user(self, editor_user):
        editor_user.must_change_password = True
        editor_user.save()
        return editor_user

    def test_admin_pages_redirect_to_the_account_page(self, client, home, temp_user):
        client.force_login(temp_user)
        response = client.get("/beheer/")
        assert response.status_code == 302
        assert response["Location"] == reverse("wagtailadmin_account")

    def test_first_login_page_shows_only_the_password_change(self, client, home, temp_user, admin_user):
        client.force_login(temp_user)
        body = client.get(reverse("wagtailadmin_account")).content.decode()
        assert "Je bent aangemeld met een tijdelijk wachtwoord." in body
        assert "Daarna kun je de rest van het beheer gebruiken." in body
        assert set(account_form_data(client)) == {
            "csrfmiddlewaretoken",
            "password-old_password",
            "password-new_password1",
            "password-new_password2",
        }
        for absent in ("wagtail-sidebar", "name_email-section", "tab-notifications", "tab-actions"):
            assert absent not in body
        assert reverse("wagtailadmin_logout") in body

        admin_user.must_change_password = True
        admin_user.save()
        client.force_login(admin_user)
        assert (
            "Daarna stel je de tweestapsverificatie in" in client.get(reverse("wagtailadmin_account")).content.decode()
        )

    def test_saving_without_a_new_password_says_what_to_fill_in(self, client, home, temp_user):
        client.force_login(temp_user)
        response = client.post(reverse("wagtailadmin_account"), account_form_data(client))
        assert response.status_code == 200
        body = response.content.decode()
        assert body.count("Dit is een verplicht veld.") == 3
        assert "login-form" not in body  # Wagtail hides field errors inside .login .login-form
        temp_user.refresh_from_db()
        assert temp_user.must_change_password is True

    def test_normal_account_page_returns_once_the_password_is_changed(self, client, home, editor_user):
        client.force_login(editor_user)
        body = client.get(reverse("wagtailadmin_account")).content.decode()
        assert "tijdelijk wachtwoord" not in body
        assert "wagtail-sidebar" in body and "name_email-section" in body

    def test_account_page_is_reachable_and_public_pages_unaffected(self, client, home, temp_user):
        client.force_login(temp_user)
        assert client.get(reverse("wagtailadmin_account")).status_code == 200
        assert client.get("/").status_code == 200

    def test_own_password_change_clears_the_flag(self, client, home, temp_user):
        client.force_login(temp_user)
        new_password = "a completely different phrase"
        data = account_form_data(
            client,
            **{
                "password-old_password": PASSWORD,
                "password-new_password1": new_password,
                "password-new_password2": new_password,
            },
        )
        response = client.post(reverse("wagtailadmin_account"), data)
        assert response.status_code == 302
        assert response["Location"] == reverse("wagtailadmin_home")
        temp_user.refresh_from_db()
        assert temp_user.must_change_password is False
        assert temp_user.check_password(new_password)

    def test_reusing_the_temporary_password_keeps_the_flag(self, client, home, temp_user):
        client.force_login(temp_user)
        data = account_form_data(
            client,
            **{
                "password-old_password": PASSWORD,
                "password-new_password1": PASSWORD,
                "password-new_password2": PASSWORD,
            },
        )
        client.post(reverse("wagtailadmin_account"), data)
        temp_user.refresh_from_db()
        assert temp_user.must_change_password is True

    def test_other_changes_do_not_clear_the_flag(self, client, home, temp_user):
        client.force_login(temp_user)
        client.post(reverse("wagtailadmin_account"), account_form_data(client))
        temp_user.refresh_from_db()
        assert temp_user.must_change_password is True


class TestDeviceGuards:
    def test_editor_cannot_list_or_delete_devices_of_others(self, client, home, admin_user, editor_user):
        # Wagtail turns PermissionDenied in the admin into a redirect to the dashboard with an error message.
        device = TOTPDevice.objects.create(user=admin_user, name="default", confirmed=True)
        client.force_login(editor_user)
        for response in (
            client.get(f"/beheer/2fa/devices/{admin_user.pk}"),
            client.post(f"/beheer/2fa/devices/{device.pk}/remove"),
        ):
            assert response.status_code == 302
            assert response["Location"] == "/beheer/"
        assert TOTPDevice.objects.filter(pk=device.pk).exists()

    def test_unverified_administrator_cannot_manage_other_devices(self, client, home, admin_user, editor_user):
        device = TOTPDevice.objects.create(user=editor_user, name="default", confirmed=True)
        client.force_login(admin_user)
        response = client.post(f"/beheer/2fa/devices/{device.pk}/remove")
        assert response.status_code == 302
        assert TOTPDevice.objects.filter(pk=device.pk).exists()

    def test_unknown_device_or_user_is_a_404_not_a_crash(self, client, home, editor_user):
        client.force_login(editor_user)
        assert client.get("/beheer/2fa/devices/999999").status_code == 404
        assert client.post("/beheer/2fa/devices/999999/remove").status_code == 404
