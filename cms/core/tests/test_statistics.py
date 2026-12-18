import importlib
import re

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, override_settings

MATOMO = {"MATOMO_URL": "https://stats.example.test", "MATOMO_SITE_ID": "3"}


def tracker_tags(body: str) -> list[str]:
    return re.findall(r"<script[^>]*stats\.js[^>]*>", body)


def test_no_tracker_markup_when_matomo_is_not_configured(client, home):
    body = client.get("/").content.decode()
    assert "stats.js" not in body
    assert "matomo" not in body.lower()


@override_settings(**MATOMO)
def test_public_page_loads_one_external_tracker_script_with_data_attributes(client, home):
    body = client.get("/").content.decode()
    (tag,) = tracker_tags(body)
    assert 'data-matomo-url="https://stats.example.test"' in tag
    assert 'data-site-id="3"' in tag
    assert "<script>" not in body  # strict CSP: no inline script


@override_settings(**MATOMO)
@pytest.mark.parametrize("path", ["/contact/", "/training/", "/kalender/"])
def test_every_public_page_is_measured(client, home, path):
    assert len(tracker_tags(client.get(path).content.decode())) == 1


@override_settings(**MATOMO)
def test_no_tracker_on_error_pages(client, home):
    response = client.get("/bestaat-niet/")
    assert response.status_code == 404
    assert tracker_tags(response.content.decode()) == []


@override_settings(**MATOMO)
def test_no_tracker_for_signed_in_users(verified_admin_client, home):
    assert tracker_tags(verified_admin_client.get("/").content.decode()) == []


@override_settings(**MATOMO)
def test_no_tracker_in_the_admin(verified_admin_client, home):
    assert tracker_tags(verified_admin_client.get("/beheer/").content.decode()) == []
    assert tracker_tags(Client().get("/beheer/login/").content.decode()) == []


@override_settings(**MATOMO)
def test_statistics_link_in_the_admin_menu_for_administrators_only(verified_admin_client, home, editor_user):
    body = verified_admin_client.get("/beheer/").content.decode()
    assert "Statistieken" in body
    assert "https://stats.example.test" in body

    editor = Client()
    editor.force_login(editor_user)
    assert "Statistieken" not in editor.get("/beheer/").content.decode()


def test_no_statistics_link_when_matomo_is_not_configured(verified_admin_client, home):
    assert "Statistieken" not in verified_admin_client.get("/beheer/").content.decode()


@pytest.mark.parametrize(("settings_override", "mentioned"), [(MATOMO, True), ({}, False)])
def test_guide_mentions_statistics_only_while_they_are_on(verified_admin_client, home, settings_override, mentioned):
    with override_settings(**settings_override):
        body = verified_admin_client.get("/beheer/handleiding/").content.decode()
    assert ("telt anoniem hoeveel mensen" in body) is mentioned
    assert ("Het menu <strong>Statistieken</strong>" in body) is mentioned
    assert ("Bezoekersstatistieken met Matomo" in body) is mentioned


def test_default_privacy_text_mentions_the_anonymous_statistics(client, home):
    body = client.get("/contact/").content.decode()
    assert "We meten anoniem hoeveel mensen onze website bezoeken, zonder cookies en zonder je te volgen." in body


@pytest.mark.parametrize(
    ("url", "site_id"),
    [
        ("stats.example.test", "1"),  # no scheme
        ("ftp://stats.example.test", "1"),
        ("https://stats.example.test/matomo", "1"),  # path
        ("https://stats.example.test/?x=1", "1"),
        ("https://user:secret@stats.example.test", "1"),
        ("https://stats.example.test;script-src *", "1"),
        ("https://stats.example.test", "0"),
        ("https://stats.example.test", "abc"),
    ],
)
def test_invalid_matomo_settings_are_refused(monkeypatch, url, site_id):
    from fujiyama.settings import base

    monkeypatch.setenv("MATOMO_URL", url)
    monkeypatch.setenv("MATOMO_SITE_ID", site_id)
    try:
        with pytest.raises(ImproperlyConfigured):
            importlib.reload(base)
    finally:
        monkeypatch.undo()
        importlib.reload(base)
