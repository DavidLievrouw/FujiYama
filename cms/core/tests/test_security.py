"""Authorisation matrix over the whole admin (R42, R60): who may reach what, and that forged requests change nothing."""

import re
from io import BytesIO

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django_otp.plugins.otp_totp.models import TOTPDevice
from PIL import Image
from wagtail.contrib.redirects.models import Redirect
from wagtail.images import get_image_model
from wagtail.models import Page

from core.tests.test_admin import verify

# Public on purpose: the login form and static assets of the login page. Password reset is switched off (404).
ANONYMOUS_ALLOWED = {"/beheer/login/", "/beheer/jsi18n/", "/beheer/sprite/"}
# Excluded from the sweep: logging out ends the session, the test view raises on purpose.
SKIPPED = {"/beheer/logout/", "/beheer/failwhale/"}

# Reachable by administrators only; an editor is sent back to the dashboard.
ADMINISTRATOR_ONLY = [
    "/beheer/users/",
    "/beheer/users/new/",
    "/beheer/users/results/",
    "/beheer/groups/",
    "/beheer/groups/new/",
    "/beheer/collections/",
    "/beheer/collections/add/",
    "/beheer/documents/",
    "/beheer/documents/add/",
    "/beheer/redirects/",
    "/beheer/redirects/add/",
    "/beheer/redirects/import/",
    "/beheer/sites/",
    "/beheer/workflows/list/",
    "/beheer/workflows/add/",
    "/beheer/reports/locked/",
    "/beheer/berichten/new/",
    "/beheer/snippets/training/traininggroup/add/",
]


def _routes(patterns, prefix=""):
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from _routes(pattern.url_patterns, route)
        elif isinstance(pattern, URLPattern):
            yield route


def admin_paths():
    """Admin routes that need no URL parameters, so a plain GET can reach them."""
    paths = set()
    for route in _routes(get_resolver().url_patterns):
        route = route.replace("^", "").replace("$", "")
        if route.startswith("beheer/") and not re.search(r"[<(\[?*+\\]", route):
            paths.add("/" + route)
    return sorted(paths - SKIPPED)


def location(response):
    return response.get("Location", "").split("?")[0]


@pytest.fixture
def lenient():
    """A client that returns 500 responses instead of raising, so the sweep reports them as failures."""
    return Client(raise_request_exception=False)


class TestAnonymous:
    def test_every_admin_page_asks_for_a_login(self, db, home, lenient):
        paths = admin_paths()
        assert len(paths) > 50  # the resolver walk must not silently find nothing
        open_pages = []
        for path in paths:
            response = lenient.get(path)
            if path in ANONYMOUS_ALLOWED:
                assert response.status_code == 200, path
            elif response.status_code == 404:
                continue  # switched off (password reset)
            elif response.status_code != 302 or not location(response).startswith("/beheer/login/"):
                open_pages.append((path, response.status_code))
        assert open_pages == []

    def test_anonymous_posts_change_nothing(self, db, home, lenient):
        users = get_user_model().objects.count()
        pages = Page.objects.count()
        for path in ("/beheer/users/new/", "/beheer/groups/new/", "/beheer/redirects/add/", "/beheer/pages/3/delete/"):
            response = lenient.post(path, {"email": "x@example.test", "name": "x"})
            assert response.status_code == 302
            assert location(response).startswith("/beheer/login/"), path
        assert get_user_model().objects.count() == users
        assert Page.objects.count() == pages

    def test_cookies_are_httponly_and_samesite(self, db, home, lenient):
        response = lenient.get("/beheer/login/")
        cookie = response.cookies["csrftoken"]
        assert cookie["httponly"] and cookie["samesite"] == "Lax"

    def test_public_site_has_no_admin_session_or_cookie_leak(self, db, home, lenient):
        response = lenient.get("/")
        assert response.status_code == 200
        assert not [c for c in response.cookies if c != "csrftoken"]


class TestEditor:
    def test_administrator_only_pages_are_closed(self, db, home, editor_user):
        client = verify(Client(raise_request_exception=False), editor_user)
        open_pages = []
        for path in ADMINISTRATOR_ONLY:
            response = client.get(path)
            if response.status_code != 302 or location(response) != "/beheer/":
                open_pages.append((path, response.status_code, location(response)))
        assert open_pages == []

    def test_forged_posts_create_no_users_groups_or_redirects(self, db, home, editor_user):
        client = verify(Client(), editor_user)
        users = get_user_model().objects.count()
        groups = Group.objects.count()
        redirects = Redirect.objects.count()
        client.post(
            "/beheer/users/new/",
            {
                "email": "evil@example.test",
                "first_name": "E",
                "last_name": "V",
                "is_superuser": "on",
                "is_active": "on",
                "password1": "Tr0ub4dor&3-extra-long",
                "password2": "Tr0ub4dor&3-extra-long",
            },
        )
        client.post("/beheer/groups/new/", {"name": "Evil"})
        client.post("/beheer/redirects/add/", {"old_path": "/x", "redirect_link": "https://evil.example"})
        assert get_user_model().objects.count() == users
        assert Group.objects.count() == groups
        assert Redirect.objects.count() == redirects

    def test_editor_cannot_promote_themselves_through_the_account_page(self, db, home, editor_user):
        client = verify(Client(), editor_user)
        client.post("/beheer/account/", {"is_superuser": "on", "is_staff": "on"})
        editor_user.refresh_from_db()
        assert not editor_user.is_superuser

    def test_editor_cannot_edit_or_delete_other_accounts(self, db, home, editor_user, admin_user):
        client = verify(Client(), editor_user)
        for path in (
            reverse("wagtailusers_users:edit", args=[admin_user.pk]),
            reverse("wagtailusers_users:delete", args=[admin_user.pk]),
        ):
            response = client.post(path, {"email": "hijack@example.test"})
            assert response.status_code == 302
            assert location(response) == "/beheer/"
        admin_user.refresh_from_db()
        assert admin_user.email == "admin@example.test"
        assert get_user_model().objects.filter(pk=admin_user.pk).exists()


class TestUploads:
    """Only real, reasonably sized photos get in; the file type is decided by content, never by the name alone."""

    @staticmethod
    def _png():
        buffer = BytesIO()
        Image.frombytes("RGB", (200, 200), bytes(range(256)) * 600).save(buffer, "PNG")
        return buffer.getvalue()

    @staticmethod
    def _post(client, name, content):
        before = get_image_model().objects.count()
        response = client.post("/beheer/images/add/", {"title": "t", "file": SimpleUploadedFile(name, content)})
        return response, get_image_model().objects.count() - before

    @pytest.mark.parametrize(
        ("name", "content"),
        [
            ("script.php", b"<?php echo 1;"),
            ("page.html", b"<script>alert(1)</script>"),
            ("vector.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'),
            ("disguised.jpg", b"<?php echo 1;"),
            ("double.php.jpg", b"GIF89a<?php echo 1;"),
        ],
    )
    def test_non_images_and_disguised_files_are_refused(self, db, home, admin_user, name, content):
        client = verify(Client(), admin_user)
        response, added = self._post(client, name, content)
        assert response.status_code == 200
        assert added == 0

    def test_a_damaged_image_is_refused_not_a_server_error(self, db, home, admin_user):
        png = self._png()
        response, added = self._post(verify(Client(), admin_user), "stuk.png", png[: len(png) // 2])
        assert response.status_code == 200
        assert "geen geldige foto" in response.content.decode()
        assert added == 0

    def test_a_damaged_image_in_the_multiple_upload_is_refused_too(self, db, home, admin_user):
        png = self._png()
        damaged = SimpleUploadedFile("stuk.png", png[: len(png) // 2])
        response = verify(Client(), admin_user).post(
            "/beheer/images/multiple/add/", {"files[]": damaged}, headers={"x-requested-with": "XMLHttpRequest"}
        )
        assert response.status_code == 200
        assert response.json()["success"] is False

    def test_a_file_over_the_size_limit_is_refused(self, db, home, admin_user, settings):
        client = verify(Client(), admin_user)
        _, added = self._post(client, "ok.png", self._png())
        assert added == 1
        settings.WAGTAILIMAGES_MAX_UPLOAD_SIZE = 100
        response, added = self._post(client, "groot.png", self._png())
        assert response.status_code == 200
        assert added == 0


class TestDeviceRules:
    """R42: everyone manages their own authenticator; only a 2FA-verified administrator touches other people's."""

    def test_user_removes_own_device_and_administrator_must_enrol_again(self, db, home, admin_user):
        client = verify(Client(), admin_user)
        device = TOTPDevice.objects.get(user=admin_user)
        response = client.post(f"/beheer/2fa/devices/{device.pk}/remove")
        assert response.status_code == 302
        assert not TOTPDevice.objects.filter(pk=device.pk).exists()
        response = client.get("/beheer/", follow=False)
        assert response.status_code == 302
        assert location(response).startswith("/beheer/2fa/")

    def test_verified_administrator_resets_another_users_device(self, db, home, admin_user, editor_user):
        client = verify(Client(), admin_user)
        device = TOTPDevice.objects.create(user=editor_user, name="phone", confirmed=True)
        assert client.get(f"/beheer/2fa/devices/{editor_user.pk}").status_code == 200
        response = client.post(f"/beheer/2fa/devices/{device.pk}/remove")
        assert response.status_code == 302
        assert not TOTPDevice.objects.filter(pk=device.pk).exists()

    def test_editor_cannot_remove_an_administrators_device_even_with_a_forged_user_id(
        self, db, home, admin_user, editor_user
    ):
        victim = TOTPDevice.objects.create(user=admin_user, name="default", confirmed=True)
        client = verify(Client(), editor_user)
        response = client.post(f"/beheer/2fa/devices/{victim.pk}/remove", {"user_id": editor_user.pk})
        assert response.status_code == 302
        assert location(response) == "/beheer/"
        assert TOTPDevice.objects.filter(pk=victim.pk).exists()

    def test_enrolment_pages_need_a_login(self, db, home):
        client = Client()
        for path in ("/beheer/2fa/devices/new", "/beheer/2fa/devices/qr-code", "/beheer/2fa/auth"):
            response = client.get(path)
            assert response.status_code == 302
            assert location(response).startswith("/beheer/login/"), path
