import re
from unittest import mock

import pytest
from django.db import DatabaseError
from django.urls import reverse

from core import preflight


def test_healthz_ok(client, db):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.content == b"ok\n"
    assert "no-cache" in response["Cache-Control"] or "no-store" in response["Cache-Control"]


def test_healthz_head_allowed_post_rejected(client, db):
    assert client.head("/healthz").status_code == 200
    assert client.post("/healthz").status_code == 405


def test_healthz_unavailable_hides_details(client, db):
    with mock.patch("core.views.connection.cursor", side_effect=DatabaseError("secret-host:3306 refused")):
        response = client.get("/healthz")
    assert response.status_code == 503
    assert b"secret" not in response.content


def test_preflight_passes_on_test_database(db):
    assert preflight.check_database() == []


@pytest.mark.parametrize("path", ["/", "/bestaat-niet/"])
def test_public_pages_render_dutch_chrome(client, home, path):
    response = client.get(path)
    body = response.content.decode()
    assert response.status_code in (200, 404)
    assert '<html lang="nl-BE">' in body
    assert 'href="#main"' in body
    assert "<script>" not in body  # strict CSP: no inline scripts
    assert 'style="' not in body


def test_home_page_has_menu_and_canonical(client, home):
    body = client.get("/").content.decode()
    for label in ("Home", "Training", "Kalender", "Over ons", "Contact"):
        assert f">{label}</a>" in body
    assert '<link rel="canonical" href="http://testserver/" />' in body


def test_404_is_dutch_and_noindex(client, home):
    response = client.get("/bestaat-niet/")
    assert response.status_code == 404
    assert "Pagina niet gevonden" in response.content.decode()
    assert 'name="robots" content="noindex"' in response.content.decode()


def test_500_template_is_static_safe(db):
    from django.template.loader import render_to_string

    html = render_to_string("errors/500.html")
    assert "Er ging iets mis" in html
    assert "{{" not in html and "{%" not in html


def test_admin_login_page_is_reachable(client, db):
    assert client.get(reverse("wagtailadmin_login")).status_code == 200


def test_admin_is_not_served_outside_beheer(client, home):
    assert client.get("/admin/").status_code == 404
    assert client.get("/django-admin/").status_code == 404


def test_robots_txt_allows_all_but_admin(client, db):
    response = client.get("/robots.txt")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/plain")
    body = response.content.decode()
    assert "User-agent: *\nDisallow: /beheer/\n" in body
    assert "Sitemap: http://testserver/sitemap.xml" in body
    assert "noindex" not in body.lower()


def test_sitemap_lists_the_five_live_core_pages_only(client, home):
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/xml")
    body = response.content.decode()
    locations = re.findall(r"<loc>([^<]+)</loc>", body)
    assert locations == [
        "http://testserver/",
        "http://testserver/training/",
        "http://testserver/contact/",
        "http://testserver/kalender/",
        "http://testserver/over-ons/",
    ]
    assert body.count("<lastmod>") == 5


SEO = {
    "/": ("Shotokan karate voor jong en oud", "Karateclub in Wachtebeke. Shotokan karate"),
    "/training/": ("Trainingen", "Trainingsuren, locatie en veelgestelde vragen"),
    "/kalender/": ("Kalender", "Activiteiten en evenementen"),
    "/over-ons/": ("Over ons", "Maak kennis met onze club"),
    "/contact/": ("Contact", "Neem contact op voor meer informatie"),
}


@pytest.mark.parametrize("path", SEO)
def test_seeded_seo_title_and_description(client, home, path):
    title, description = SEO[path]
    body = client.get(path).content.decode()
    assert f"<title>{title} | Fuji-Yama Karate Wachtebeke</title>" in body
    assert re.search(rf'<meta name="description" content="{description}[^"]*\." />', body)
    assert f'<meta property="og:title" content="{title}" />' in body
    assert re.search(rf'<meta property="og:description" content="{description}[^"]*\." />', body)
    assert f'<meta property="og:url" content="http://testserver{path}" />' in body
    assert "noindex" not in body
