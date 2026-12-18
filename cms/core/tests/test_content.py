import io
import json
import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image as PillowImage
from wagtail.contrib.redirects.models import Redirect
from wagtail.images.forms import get_image_form
from wagtail.images.models import Image
from wagtail.models import Page

from core import bootstrap, seed
from core.models import ClubInformation, HomePage, Trainer
from core.phone import normalise_phone, short_label

PAGES = {
    "/": "Home",
    "/training/": "Training",
    "/kalender/": "Kalender",
    "/over-ons/": "Over ons",
    "/contact/": "Contact",
}


@pytest.fixture
def seeded(home, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    seed.seed_sample_content()
    return home


class TestPhones:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("0478 58 28 98", "+32478582898"),
            ("0032 478 58 28 98", "+32478582898"),
            ("09 345 67 89", "+3293456789"),
            ("+44 20 7946 0958", "+442079460958"),
            ("123", None),
            ("0478", None),
            ("hallo", None),
        ],
    )
    def test_normalise(self, raw, expected):
        assert normalise_phone(raw) == expected

    @pytest.mark.parametrize(
        ("name", "label"),
        [
            ("Bart Van Kerkhove", "Bart"),
            ("Céline De Munck", "Céline"),
            ("Anne-Marie De Smet", "Anne-Marie"),
            ("Bart", "Bart"),
        ],
    )
    def test_footer_label_is_the_first_word(self, name, label):
        assert short_label(name) == label


class TestStartup:
    @pytest.mark.parametrize("path", PAGES)
    def test_every_core_page_renders_with_its_heading(self, client, home, path):
        response = client.get(path)
        assert response.status_code == 200
        assert "<h1" in response.content.decode()

    def test_startup_never_overwrites_editor_changes(self, home):
        page = HomePage.objects.get()
        page.hero_intro = "Aangepast door een redacteur"
        page.save_revision().publish()
        ClubInformation.objects.update(email="nieuw@example.test")
        bootstrap.ensure_base_content()
        assert HomePage.objects.get().hero_intro == "Aangepast door een redacteur"
        assert ClubInformation.objects.get().email == "nieuw@example.test"

    def test_old_karate_address_redirects_permanently_to_over_ons(self, client, home):
        response = client.get("/karate")
        assert response.status_code == 301
        assert response["Location"].endswith("/over-ons/")
        assert client.get("/karate/").status_code == 301

    def test_startup_does_not_restore_a_deleted_karate_redirect(self, home):
        Redirect.objects.all().delete()
        bootstrap.ensure_base_content()
        assert not Redirect.objects.exists()

    def test_footer_lists_phones_from_the_settings(self, client, home):
        body = client.get("/").content.decode()
        assert "Bart: 0478 58 28 98" in body
        assert 'href="tel:+32477733510"' in body


class TestSeededContent:
    def test_home_has_three_cards_with_responsive_pictures(self, client, seeded):
        body = client.get("/").content.decode()
        assert body.count('<article class="card">') == 3
        assert 'type="image/webp"' in body
        assert 'loading="lazy"' in body
        assert "width=" in body and "height=" in body

    def test_over_ons_lists_trainers_and_dojo_kun(self, client, seeded):
        body = client.get("/over-ons/").content.decode()
        assert body.count('<article class="person">') == 4
        assert body.count('lang="ja-Latn"') == 5

    def test_training_lists_the_faq(self, client, seeded):
        assert client.get("/training/").content.decode().count("<details>") == 5

    def test_trainers_can_be_added_and_removed_without_moving_sections(self, client, seeded):
        def section_order(body):
            return [body.index(marker) for marker in ("De mensen achter de club", "Een eeuwenoude", "De vijf regels")]

        before = client.get("/over-ons/").content.decode()
        Trainer.objects.create(sort_order=99, name="Nieuwe Trainer", role="Trainer")
        added = client.get("/over-ons/").content.decode()
        assert added.count('<article class="person">') == 5
        Trainer.objects.get(name="Nieuwe Trainer").delete()
        Trainer.objects.first().delete()
        removed = client.get("/over-ons/").content.decode()
        assert removed.count('<article class="person">') == 3
        assert section_order(before) == sorted(section_order(before))
        assert section_order(added) == sorted(section_order(added))
        assert section_order(removed) == sorted(section_order(removed))

    def test_share_image_is_used_for_og_image(self, client, seeded):
        body = client.get("/").content.decode()
        assert re.search(r'og:image" content="http://[^"]+/media/images/[^"]+\.jpg', body)

    def test_json_ld_is_escaped_inside_the_script_element(self, client, seeded):
        ClubInformation.objects.update(club_name="</script><b>Club & co</b>")
        body = client.get("/").content.decode()
        block = re.search(r'<script type="application/ld\+json">(.*?)</script>', body, re.S).group(1)
        assert "<" not in block
        assert json.loads(block)["name"] == "</script><b>Club & co</b>"


class TestEditorAndAdminRules:
    def _core_page(self, path):
        return Page.objects.get(url_path=f"/home{path}").specific

    def test_editor_cannot_unpublish_delete_move_or_copy_core_pages(self, client, home, editor_user):
        client.force_login(editor_user)
        page = self._core_page("/training/")
        target = Page.objects.get(slug="contact")
        client.post(f"/beheer/pages/{page.pk}/unpublish/", {})
        client.post(f"/beheer/pages/{page.pk}/delete/", {})
        client.post(f"/beheer/pages/{page.pk}/move/{target.pk}/confirm/", {})
        client.post(f"/beheer/pages/{page.pk}/copy/", {"new_title": "Kopie", "new_slug": "kopie"})
        page.refresh_from_db()
        assert page.live
        assert Page.objects.filter(slug="training").count() == 1
        assert not Page.objects.filter(slug="kopie").exists()
        assert page.get_parent().slug == "home"

    def test_editor_bulk_unpublish_is_blocked(self, client, home, editor_user):
        client.force_login(editor_user)
        page = self._core_page("/over-ons/")
        client.post(f"/beheer/bulk/wagtailcore/page/unpublish/?id={page.pk}", {})
        page.refresh_from_db()
        assert page.live

    def test_administrator_can_unpublish_but_nobody_deletes_core_pages(self, verified_admin_client, home):
        page = self._core_page("/kalender/")
        verified_admin_client.post(f"/beheer/pages/{page.pk}/delete/", {})
        assert Page.objects.filter(pk=page.pk).exists()
        verified_admin_client.post(f"/beheer/pages/{page.pk}/unpublish/", {})
        page.refresh_from_db()
        assert not page.live

    def test_refused_actions_are_not_offered(self, home, editor_user, verified_admin_client):
        editor = Client()
        editor.force_login(editor_user)
        page = self._core_page("/training/")
        for actions in ("unpublish", "delete", "move", "copy"):
            for url in (f"/beheer/pages/{page.pk}/edit/", f"/beheer/pages/{home.pk}/"):
                assert f"/beheer/pages/{page.pk}/{actions}/" not in editor.get(url).content.decode()
        admin_edit = verified_admin_client.get(f"/beheer/pages/{page.pk}/edit/").content.decode()
        assert f"/beheer/pages/{page.pk}/unpublish/" in admin_edit
        assert f"/beheer/pages/{page.pk}/delete/" not in admin_edit

    def test_core_pages_have_no_scheduling_fields(self, client, home, editor_user):
        client.force_login(editor_user)
        page = self._core_page("/training/")
        body = client.get(f"/beheer/pages/{page.pk}/edit/").content.decode()
        assert 'name="expire_at"' not in body
        assert 'name="go_live_at"' not in body

    def test_editor_can_edit_contact_details_but_not_technical_settings(self, client, home, editor_user):
        client.force_login(editor_user)
        site_id = home.get_site().pk
        assert client.get(f"/beheer/settings/core/clubinformation/{site_id}/").status_code == 200
        assert client.get(f"/beheer/settings/core/technicalsettings/{site_id}/").status_code == 302

    def test_editor_can_manage_trainers_and_faq(self, client, seeded, editor_user):
        client.force_login(editor_user)
        assert client.get("/beheer/snippets/core/trainer/").status_code == 200
        assert client.get("/beheer/snippets/training/faqitem/").status_code == 200


class TestImageRules:
    @staticmethod
    def _upload(width, height, fmt="JPEG", name="foto.jpg"):
        buffer = io.BytesIO()
        PillowImage.new("RGB", (width, height), "red").save(buffer, format=fmt)
        return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{fmt.lower()}")

    def _form(self, upload):
        form_class = get_image_form(Image)
        return form_class({"title": "Test"}, {"file": upload})

    def test_photo_within_limits_is_accepted(self, home):
        assert self._form(self._upload(1200, 800)).is_valid()

    def test_photo_longer_than_4000_pixels_is_refused_in_dutch(self, home):
        form = self._form(self._upload(4001, 20))
        assert not form.is_valid()
        assert "te groot" in " ".join(form.errors["file"])

    def test_other_file_types_are_refused(self, home):
        form = self._form(self._upload(50, 50, fmt="GIF", name="foto.gif"))
        assert not form.is_valid()
