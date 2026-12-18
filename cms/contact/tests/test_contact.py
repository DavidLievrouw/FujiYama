import logging
import re
import smtplib
import time
from datetime import UTC, datetime, timedelta
from unittest import mock

import altcha
import pytest
from django.conf import settings as django_settings
from django.core import mail, signing
from django.db import DatabaseError
from django.test import Client
from django.utils import timezone

from contact import notifications, spam_check, views
from contact.models import ContactMessage
from core.models import ClubInformation, TechnicalSettings

URL = "/contact/"
Notification = ContactMessage.Notification


def aged_token(age=10):
    return signing.dumps(
        {"k": "key-" + str(time.time_ns()), "t": time.time() - age}, salt=views.TOKEN_SALT, compress=False
    )


def solved(form_key, *, expires_in=600, secret=None):
    """A real, solved ALTCHA payload for one form (cost 10 in the tests, so this takes a few milliseconds)."""
    challenge = altcha.create_challenge(
        spam_check.ALGORITHM,
        10,
        expires_at=int(time.time()) + expires_in,
        data={"nonce": form_key},
        hmac_secret=secret or django_settings.ALTCHA_HMAC_KEY,
    )
    solution = altcha.solve_challenge(challenge, timeout=30)
    return altcha.Payload(challenge, solution).to_base64()


def payload(token=None, **overrides):
    token = token or aged_token()
    data = {
        "naam": "An Peeters",
        "email": "an@example.test",
        "bericht": "Ik wil graag een proefles volgen.",
        "form_token": token,
        "hp": "",
        "altcha": solved((views.read_token(token) or {"k": "unknown"})["k"]),
    }
    data.update(overrides)
    return data


@pytest.fixture
def smtp_on(settings):
    settings.SMTP_ENABLED = True
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


@pytest.fixture
def message(home):
    return ContactMessage.objects.create(
        name="An", email="an@example.test", message="Hallo", submission_key="k1", payload_hash="h"
    )


class TestForm:
    def test_get_renders_form_with_fresh_token_and_is_uncacheable(self, client, home):
        response = client.get(URL)
        assert 'name="form_token"' in response.content.decode()
        assert "no-store" in response["Cache-Control"]

    def test_valid_post_saves_and_redirects_to_thank_you(self, client, home):
        response = client.post(URL, payload())
        assert response.status_code == 302
        assert ContactMessage.objects.count() == 1
        thanks = client.get(response["Location"])
        assert thanks.status_code == 200
        assert "form-success show" in thanks.content.decode()

    def test_reloading_the_thank_you_page_does_not_resubmit(self, client, home):
        response = client.post(URL, payload())
        client.get(response["Location"])
        client.get(response["Location"])
        assert ContactMessage.objects.count() == 1

    def test_forged_sent_marker_shows_the_form(self, client, home):
        assert "form-success show" not in client.get(URL + "?verzonden=bogus").content.decode()

    @pytest.mark.parametrize(
        ("field", "value", "fragment"),
        [
            ("naam", "", "Vul je naam in"),
            ("naam", "x" * 121, "hoogstens 120"),
            ("email", "geen-adres", "geldig e-mailadres"),
            ("email", "a" * 250 + "@x.be", "hoogstens 254"),
            ("bericht", "", "Schrijf een bericht"),
            ("bericht", "x" * 5001, "hoogstens 5000"),
        ],
    )
    def test_validation_errors_are_dutch_and_nothing_is_saved(self, client, home, field, value, fragment):
        response = client.post(URL, payload(**{field: value}))
        assert response.status_code == 200
        assert fragment in response.content.decode()
        assert ContactMessage.objects.count() == 0

    def test_valid_fields_are_kept_when_another_field_is_invalid(self, client, home):
        body = client.post(URL, payload(email="geen-adres")).content.decode()
        assert "An Peeters" in body
        assert "Ik wil graag een proefles" in body

    def test_limits_are_inclusive_and_line_breaks_count_once(self, client, home):
        client.post(URL, payload(naam="n" * 120, bericht="x\r\n" * 2500))
        assert ContactMessage.objects.count() == 1

    def test_honeypot_pretends_success_and_stores_nothing(self, client, home):
        response = client.post(URL, payload(hp="http://spam.example"))
        assert response.status_code == 302
        assert ContactMessage.objects.count() == 0

    def test_too_fast_submission_is_refused_but_kept(self, client, home):
        body = client.post(URL, payload(token=aged_token(age=0))).content.decode()
        assert "Dat ging snel" in body
        assert "Ik wil graag een proefles" in body
        assert ContactMessage.objects.count() == 0

    def test_expired_or_forged_token_keeps_the_message_and_issues_a_new_token(self, client, home):
        token = aged_token()
        with mock.patch("time.time", return_value=time.time() + views.TOKEN_MAX_AGE + 60):
            body = client.post(URL, payload(token)).content.decode()
        assert "te lang open" in body
        assert "Ik wil graag een proefles" in body
        assert re.search(r'name="form_token" value="[^"]+"', body)
        assert ContactMessage.objects.count() == 0
        assert "te lang open" in client.post(URL, payload(token="forged")).content.decode()

    def test_double_submit_with_same_token_saves_once(self, client, home):
        token = aged_token()
        assert client.post(URL, payload(token)).status_code == 302
        assert client.post(URL, payload(token)).status_code == 302
        assert ContactMessage.objects.count() == 1

    def test_same_token_with_other_data_is_refused_explicitly(self, client, home):
        token = aged_token()
        client.post(URL, payload(token))
        response = client.post(URL, payload(token, bericht="Iets heel anders"))
        assert response.status_code == 200
        assert "al verstuurd met andere gegevens" in response.content.decode()
        assert ContactMessage.objects.count() == 1

    def test_rate_limit_marker_returns_429_and_keeps_input(self, client, home):
        for state in ("REJECTED", "REJECTED_DRY_RUN"):
            response = client.post(URL, payload(), HTTP_X_LIMIT_REQ_STATUS=state)
            assert response.status_code == 429
            assert "Ik wil graag een proefles" in response.content.decode()
        assert ContactMessage.objects.count() == 0

    def test_other_limit_states_are_ignored(self, client, home):
        assert client.post(URL, payload(), HTTP_X_LIMIT_REQ_STATUS="PASSED").status_code == 302

    def test_csrf_failure_keeps_the_message(self, home):
        response = Client(enforce_csrf_checks=True).post(URL, payload())
        body = response.content.decode()
        assert response.status_code == 403
        assert "Ik wil graag een proefles" in body
        assert "sessie is verlopen" in body

    def test_csrf_failure_elsewhere_shows_the_error_page_without_form_input(self, home):
        response = Client(enforce_csrf_checks=True).post("/", {"bericht": "Ik wil graag"})
        assert response.status_code == 403
        assert "Ik wil graag" not in response.content.decode()

    def test_database_failure_shows_an_error_and_keeps_the_input(self, client, home):
        with mock.patch.object(ContactMessage.objects, "create", side_effect=DatabaseError("boom")):
            response = client.post(URL, payload())
        body = response.content.decode()
        assert response.status_code == 503
        assert "kon niet worden opgeslagen" in body
        assert "Ik wil graag een proefles" in body

    def test_message_content_is_never_logged(self, client, home, caplog):
        caplog.set_level(logging.DEBUG)
        marker = "GEHEIME-INHOUD-12345"
        client.post(URL, payload(bericht=marker, naam="Geheime Naam", email="geheim@example.test"))
        with mock.patch.object(ContactMessage.objects, "create", side_effect=DatabaseError(marker)):
            client.post(URL, payload(bericht=marker))
        assert marker not in caplog.text
        assert "geheim@example.test" not in caplog.text

    def test_other_methods_are_rejected(self, client, home):
        assert client.put(URL).status_code == 405


class TestSpamCheck:
    def refused(self, client, token=None, **overrides):
        response = client.post(URL, payload(token or aged_token(), **overrides))
        assert response.status_code == 200
        assert ContactMessage.objects.count() == 0
        body = response.content.decode()
        assert "Ik wil graag een proefles" in body
        return body

    def test_form_loads_the_vendored_widget_and_has_a_notice_for_visitors_without_javascript(self, client, home):
        body = client.get(URL).content.decode()
        assert re.search(r"<form[^>]* data-spam-check", body)
        assert 'display="invisible"' in body
        assert "/contact/uitdaging/?nonce=" in body
        assert "vendor/altcha/altcha.min.js" in body
        assert "vendor/altcha/pbkdf2.js" in body
        assert "<noscript>" in body

    def test_thank_you_page_does_not_load_the_widget(self, client, home):
        thanks = client.get(client.post(URL, payload())["Location"]).content.decode()
        assert "altcha" not in thanks

    def test_missing_solution_shows_the_script_notice_with_club_contacts_and_keeps_input(self, client, home):
        body = self.refused(client, altcha="")
        assert "JavaScript nodig" in body
        assert ClubInformation.objects.first().email in body

    @pytest.mark.parametrize(
        "make",
        [
            lambda _: "not-base64!",
            lambda _: "e30=",
            lambda _: "x" * (spam_check.MAX_PAYLOAD_LENGTH + 1),
            lambda key: solved(key, secret="another-secret-that-is-long-enough-1234"),
            lambda key: solved(key, expires_in=-60),
            lambda _: solved("key-of-another-form"),
        ],
        ids=["garbage", "empty-object", "oversized", "forged-signature", "expired", "other-form"],
    )
    def test_unusable_solutions_are_refused_and_the_message_is_kept(self, client, home, make):
        token = aged_token()
        key = views.read_token(token)["k"]
        body = self.refused(client, token, altcha=make(key))
        assert "spamcontrole is mislukt" in body

    def test_unsolved_challenge_is_refused(self, client, home):
        token = aged_token()
        key = views.read_token(token)["k"]
        challenge = spam_check.issue_challenge(key)
        unsolved = altcha.Payload(altcha.Challenge.from_dict(challenge), altcha.Solution(0, "00" * 32)).to_base64()
        assert "spamcontrole is mislukt" in self.refused(client, token, altcha=unsolved)

    def test_a_solution_cannot_move_to_another_form(self, client, home):
        first, second = aged_token(), aged_token()
        stolen = solved(views.read_token(first)["k"])
        assert "spamcontrole is mislukt" in self.refused(client, second, altcha=stolen)

    def test_challenge_endpoint_issues_a_signed_challenge_bound_to_the_form(self, client, home):
        token = aged_token()
        response = client.get(URL + "uitdaging/", {"nonce": token})
        assert response.status_code == 200
        assert "no-store" in response["Cache-Control"]
        challenge = altcha.Challenge.from_dict(response.json())
        assert challenge.parameters.data == {"nonce": views.read_token(token)["k"]}
        assert challenge.parameters.cost == django_settings.ALTCHA_COST
        solution = altcha.solve_challenge(challenge, timeout=30)
        assert (
            client.post(URL, payload(token, altcha=altcha.Payload(challenge, solution).to_base64())).status_code == 302
        )

    @pytest.mark.parametrize("nonce", ["", "forged", "a.b.c"])
    def test_challenge_endpoint_refuses_unknown_nonces(self, client, home, nonce):
        response = client.get(URL + "uitdaging/", {"nonce": nonce})
        assert response.status_code == 400
        assert "no-store" in response["Cache-Control"]

    def test_challenge_endpoint_is_read_only(self, client, home):
        assert client.post(URL + "uitdaging/").status_code == 405


class TestNotifications:
    def test_new_message_is_marked_disabled_when_smtp_is_off(self, client, home):
        client.post(URL, payload())
        assert ContactMessage.objects.get().notification_status == Notification.DISABLED

    def test_new_message_is_pending_when_smtp_is_on(self, client, home, smtp_on):
        client.post(URL, payload())
        assert ContactMessage.objects.get().notification_status == Notification.PENDING

    def test_process_due_does_nothing_without_smtp(self, message):
        assert notifications.process_due() == 0

    def test_successful_send_goes_to_the_club_address_with_reply_to(self, message, smtp_on):
        assert notifications.process_due() == 1
        message.refresh_from_db()
        assert message.notification_status == Notification.SENT
        assert message.notified_at is not None
        sent = mail.outbox[0]
        assert sent.to == [ClubInformation.objects.get().email]
        assert sent.reply_to == ["an@example.test"]
        assert notifications.process_due() == 0
        assert len(mail.outbox) == 1

    def test_line_breaks_in_the_email_field_are_refused(self, client, home):
        body = client.post(URL, payload(email="an@example.test\r\nBcc: spam@example.test")).content.decode()
        assert "geldig e-mailadres" in body
        assert ContactMessage.objects.count() == 0

    def test_line_breaks_in_the_name_cannot_add_mail_headers(self, client, home, smtp_on):
        client.post(URL, payload(naam="An\r\nBcc: spam@example.test"))
        assert notifications.process_due() == 1
        sent = mail.outbox[0]
        assert sent.bcc == []
        assert "Bcc" not in sent.message()
        assert sent.reply_to == ["an@example.test"]

    def test_failure_schedules_a_retry_and_stores_only_a_code(self, message, smtp_on):
        now = timezone.now()
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=smtplib.SMTPException("user@secret.test")):
            notifications.dispatch(message.pk, now)
        message.refresh_from_db()
        assert message.notification_status == Notification.PENDING
        assert message.notification_error == "smtp"
        assert message.next_attempt_at > now
        assert notifications.process_due(now) == 0

    def test_message_fails_after_four_dispatches_and_is_never_resent(self, message, smtp_on):
        now = timezone.now()
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=smtplib.SMTPAuthenticationError(535, b"x")):
            for _ in range(10):
                now += notifications.RETRY_DELAY + timedelta(seconds=1)
                notifications.process_due(now)
        message.refresh_from_db()
        assert message.notification_status == Notification.FAILED
        assert message.notification_attempts == 4
        assert message.notification_error == "auth"

    def test_a_live_lease_blocks_a_second_worker_and_an_expired_one_allows_retry(self, message, smtp_on):
        now = timezone.now()
        ContactMessage.objects.filter(pk=message.pk).update(lease_until=now + timedelta(seconds=30), cycle_attempts=1)
        assert notifications.dispatch(message.pk, now) is False
        assert notifications.dispatch(message.pk, now + timedelta(seconds=61)) is True

    def test_crashed_workers_exhaust_the_cycle_instead_of_retrying_forever(self, message, smtp_on):
        now = timezone.now()
        ContactMessage.objects.filter(pk=message.pk).update(cycle_attempts=4, lease_until=now - timedelta(seconds=1))
        assert notifications.dispatch(message.pk, now) is False
        message.refresh_from_db()
        assert message.notification_status == Notification.FAILED
        assert message.notification_error == "lease_expired"
        assert mail.outbox == []

    def test_missing_recipient_fails_without_retrying(self, message, smtp_on):
        ClubInformation.objects.update(email="")
        notifications.process_due()
        message.refresh_from_db()
        assert message.notification_status == Notification.FAILED
        assert message.notification_error == "no_recipient"

    def test_administrator_retry_starts_a_new_cycle_and_keeps_the_total(self, message, smtp_on):
        ContactMessage.objects.filter(pk=message.pk).update(
            notification_status=Notification.FAILED, notification_attempts=4, cycle_attempts=4
        )
        assert notifications.retry_failed(message.pk) is True
        assert notifications.process_due() == 1
        message.refresh_from_db()
        assert message.notification_status == Notification.SENT
        assert message.notification_attempts == 5
        assert notifications.retry_failed(message.pk) is False

    def test_history_is_not_converted_when_smtp_is_enabled_later(self, client, home, settings):
        client.post(URL, payload())
        settings.SMTP_ENABLED = True
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        assert notifications.process_due() == 0
        assert mail.outbox == []
        assert ContactMessage.objects.get().notification_status == Notification.DISABLED


class TestRetention:
    @pytest.mark.parametrize(
        ("moment", "months", "expected"),
        [
            (datetime(2026, 3, 31, 12, 0, tzinfo=UTC), 1, (2026, 2, 28)),
            (datetime(2024, 3, 31, 12, 0, tzinfo=UTC), 1, (2024, 2, 29)),
            (datetime(2026, 1, 15, 12, 0, tzinfo=UTC), 12, (2025, 1, 15)),
            (datetime(2026, 2, 28, 12, 0, tzinfo=UTC), 12, (2025, 2, 28)),
            (datetime(2026, 1, 31, 12, 0, tzinfo=UTC), 2, (2025, 11, 30)),
        ],
    )
    def test_subtract_months_clamps_to_month_end(self, moment, months, expected):
        result = notifications.subtract_months(moment, months)
        assert (result.year, result.month, result.day) == expected

    def test_purge_removes_only_messages_past_the_retention_period(self, home):
        now = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
        old = ContactMessage.objects.create(
            name="a",
            email="a@x.be",
            message="m",
            submission_key="old",
            payload_hash="h",
            received_at=datetime(2025, 6, 14, tzinfo=UTC),
        )
        recent = ContactMessage.objects.create(
            name="b",
            email="b@x.be",
            message="m",
            submission_key="new",
            payload_hash="h",
            received_at=datetime(2025, 6, 16, tzinfo=UTC),
        )
        assert notifications.purge_expired(now) == 1
        assert not ContactMessage.objects.filter(pk=old.pk).exists()
        assert ContactMessage.objects.filter(pk=recent.pk).exists()

    def test_purge_follows_the_technical_setting(self, home):
        TechnicalSettings.objects.update_or_create(site=home.get_site(), defaults={"message_retention_months": 3})
        ContactMessage.objects.create(
            name="a",
            email="a@x.be",
            message="m",
            submission_key="old",
            payload_hash="h",
            received_at=timezone.now() - timedelta(days=130),
        )
        assert notifications.purge_expired() == 1


class TestAdminSection:
    def test_list_inspect_and_reply_button(self, verified_admin_client, message):
        listing = verified_admin_client.get("/beheer/berichten/")
        assert listing.status_code == 200
        assert f'href="/beheer/berichten/inspect/{message.pk}/"' in listing.content.decode()
        inspect = verified_admin_client.get(f"/beheer/berichten/inspect/{message.pk}/")
        assert inspect.status_code == 200
        assert "mailto:an@example.test" in inspect.content.decode()

    def test_inspect_shows_brussels_time_and_visible_actions(self, verified_admin_client, message):
        ContactMessage.objects.filter(pk=message.pk).update(received_at=datetime(2026, 7, 1, 12, 5, tzinfo=UTC))
        html = verified_admin_client.get(f"/beheer/berichten/inspect/{message.pk}/").content.decode()
        assert "14:05" in html
        assert "12:05" not in html
        assert "Inspecteer" not in html
        header = html.split('class="w-slim-header', 1)[1].split("</header>", 1)[0]
        before_dropdown = header.split("w-dropdown", 1)[0]
        assert "Beantwoorden per e-mail" in before_dropdown
        assert "Status wijzigen" in before_dropdown

    def test_inspect_keeps_the_line_breaks_of_the_visitor(self, verified_admin_client, message):
        ContactMessage.objects.filter(pk=message.pk).update(message="Eerste regel\r\nTweede <b>regel</b>\r\n\r\nDerde")
        html = verified_admin_client.get(f"/beheer/berichten/inspect/{message.pk}/").content.decode()
        assert "Eerste regel<br>Tweede &lt;b&gt;regel&lt;/b&gt;<br><br>Derde" in html

    def test_messages_cannot_be_added_by_hand(self, verified_admin_client, home):
        assert verified_admin_client.get("/beheer/berichten/add/").status_code in (302, 403, 404)

    def test_retry_is_superuser_only(self, client, editor_user, message, smtp_on):
        ContactMessage.objects.filter(pk=message.pk).update(notification_status=Notification.FAILED)
        client.force_login(editor_user)
        client.post(f"/beheer/berichten/{message.pk}/opnieuw/")
        message.refresh_from_db()
        assert message.notification_status == Notification.FAILED

    def test_administrator_retry_requeues_the_message(self, verified_admin_client, message, smtp_on):
        ContactMessage.objects.filter(pk=message.pk).update(notification_status=Notification.FAILED)
        verified_admin_client.post(f"/beheer/berichten/{message.pk}/opnieuw/")
        message.refresh_from_db()
        assert message.notification_status == Notification.PENDING

    def test_editors_can_read_messages(self, client, editor_user, message):
        client.force_login(editor_user)
        assert client.get("/beheer/berichten/").status_code == 200
