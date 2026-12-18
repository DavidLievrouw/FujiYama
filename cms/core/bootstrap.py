"""Idempotent site bootstrap shared by normal startup (non-destructive) and `seed_content` (after a reset)."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from wagtail.contrib.redirects.models import Redirect
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Collection, GroupCollectionPermission, GroupPagePermission, Locale, Page, Site

from . import club, content
from .models import AboutPage, ClubInformation, ClubPhone, DojoKunLine, HomePage

EDITOR_GROUP = "Redacteur"
DEFAULT_TRAINING_GROUPS = (
    {"name": "Senioren (12+)", "age_label": "12+", "order": 1},
    {
        "name": "Junioren (6+)",
        "age_label": "6+",
        "note": "De woensdagtraining is vanaf het 5de leerjaar.",
        "order": 2,
    },
)

# Model permissions of the editors (about 4-5 accounts): content, trainers, FAQ, training schedule, calendar, club
# information, messages. The two training groups can only be edited, never added or deleted (R50).
EDITOR_MODEL_PERMISSIONS = {
    ("core", "trainer"): ("add", "change", "delete", "view"),
    ("training", "faqitem"): ("add", "change", "delete", "view"),
    ("training", "trainingslot"): ("add", "change", "delete", "view"),
    ("training", "closureperiod"): ("add", "change", "delete", "view"),
    ("training", "sessionoverride"): ("add", "change", "delete", "view"),
    ("training", "traininggroup"): ("change", "view"),
    ("club_calendar", "calendarevent"): ("add", "change", "delete", "view"),
    ("core", "clubinformation"): ("change",),
    ("contact", "contactmessage"): ("view", "change"),
}
EDITOR_IMAGE_PERMISSIONS = ("add_image", "change_image", "delete_image", "choose_image")
EDITOR_PAGE_PERMISSIONS = ("change_page", "publish_page")  # never add, delete or move: the five pages are fixed (R22)
ROOT_PAGE_TITLE = "Alle pagina's"
LEGACY_KARATE_PATH = "/karate"


def ensure_wagtail_roots() -> Page:
    """Technical root page (depth 1), root collection and default locale; a flush removes the ones Wagtail created.

    The root page is only seen by administrators (as the top of Pagina's); it gets a Dutch title instead of "Root"."""
    locale, _ = Locale.objects.get_or_create(
        language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE)
    )
    if Collection.get_first_root_node() is None:
        Collection.add_root(name="Root")
    root = Page.get_first_root_node()
    if root is None:
        root = Page.add_root(title=ROOT_PAGE_TITLE, slug="root", locale=locale, live=True)
    elif root.title != ROOT_PAGE_TITLE:
        Page.objects.filter(pk=root.pk).update(title=ROOT_PAGE_TITLE, draft_title=ROOT_PAGE_TITLE)
        root.refresh_from_db()
    return root


def _create_page(parent: Page, model, data: dict, **extra):
    """Create a page unpublished, then publish its first revision (a page without a revision cannot be restored)."""
    page = parent.add_child(instance=model(live=False, **data, **extra))
    page.save_revision().publish()
    return page


def ensure_home_page() -> HomePage:
    root = ensure_wagtail_roots()
    home = HomePage.objects.first()
    if home is None:
        # Wagtail's generic "Welcome" page is replaced by the real home page.
        for child in root.get_children().exclude(content_type__model="homepage"):
            if child.slug == "home":
                child.delete()
        home = _create_page(root, HomePage, {**content.HOME, "slug": "home"})
    elif not home.hero_kicker:
        # A home page from before the content fields existed (milestone 1): give it the initial texts.
        for key, value in content.HOME.items():
            setattr(home, key, value)
        home.save_revision().publish()
    return HomePage.objects.get(pk=home.pk)


def ensure_core_pages(home: HomePage) -> dict[str, Page]:
    """The four leaf pages below Home. Created once; never overwritten, because editors own their texts."""
    from club_calendar.models import CalendarPage
    from contact.models import ContactPage
    from training.models import TrainingPage

    pages = {}
    created = set()
    for key, model, data in (
        ("training", TrainingPage, content.TRAINING),
        ("contact", ContactPage, content.CONTACT),
        ("kalender", CalendarPage, content.CALENDAR),
        ("over-ons", AboutPage, content.ABOUT),
    ):
        page = model.objects.first()
        if page is None:
            extra = {}
            if model is AboutPage:
                extra["kun_lines"] = [
                    DojoKunLine(sort_order=order, japanese=japanese, romaji=romaji, dutch=dutch)
                    for order, (japanese, romaji, dutch) in enumerate(content.DOJO_KUN)
                ]
            page = _create_page(home, model, data, **extra)
            created.add(key)
        pages[key] = page

    if "over-ons" in created:
        # The old JouwWeb site had /karate (history and belts); its history text lives on Over ons now (R9).
        Redirect.objects.get_or_create(
            old_path=Redirect.normalise_path(LEGACY_KARATE_PATH),
            site=None,
            defaults={"is_permanent": True, "redirect_page": pages["over-ons"]},
        )

    # The two hero buttons default to the pages they were designed for, only when those pages are new.
    changed = False
    for field, key in (("primary_button_page", "contact"), ("secondary_button_page", "training")):
        if key in created and getattr(home, f"{field}_id") is None:
            setattr(home, field, pages[key])
            changed = True
    if changed:
        home.save_revision().publish()
    return pages


def ensure_club_information(site: Site, contact_page: Page) -> ClubInformation:
    """Club facts and phone numbers, entered once. Created at the first start; afterwards editors own them."""
    existing = ClubInformation.objects.filter(site=site).first()
    if existing is not None:
        return existing
    info = ClubInformation(site=site, trial_target=contact_page, **club.SEED_CLUB_INFORMATION)
    info.phones = [
        ClubPhone(sort_order=order, name=name, number=number) for order, (name, number) in enumerate(club.SEED_PHONES)
    ]
    info.save()
    return info


def reconcile_site(home: HomePage) -> Site:
    """Make the single default Site match SITE_URL without touching page content or the root page."""
    site = Site.objects.filter(is_default_site=True).first() or Site.objects.first()
    if site is None:
        return Site.objects.create(
            hostname=settings.SITE_HOSTNAME,
            port=settings.SITE_PORT,
            root_page=home,
            is_default_site=True,
            site_name=settings.WAGTAIL_SITE_NAME,
        )
    changed = False
    for field, value in (("hostname", settings.SITE_HOSTNAME), ("port", settings.SITE_PORT)):
        if getattr(site, field) != value:
            setattr(site, field, value)
            changed = True
    if not site.is_default_site:
        site.is_default_site = True
        changed = True
    if changed:
        site.save()
    return site


def ensure_editor_group() -> Group:
    """The editors (R46, §9c.2): edit and publish the five pages and the club content; no users, no technical
    settings, no adding/deleting/moving pages. Idempotent; permissions that were added later are granted again."""
    group, _ = Group.objects.get_or_create(name=EDITOR_GROUP)
    permissions = [Permission.objects.get(content_type__app_label="wagtailadmin", codename="access_admin")]
    for (app_label, model), actions in EDITOR_MODEL_PERMISSIONS.items():
        permissions += list(
            Permission.objects.filter(
                content_type__app_label=app_label, codename__in=[f"{action}_{model}" for action in actions]
            )
        )
    group.permissions.add(*permissions)

    root_collection = Collection.get_first_root_node()
    if root_collection is not None:
        for permission in Permission.objects.filter(
            content_type__app_label="wagtailimages", codename__in=EDITOR_IMAGE_PERMISSIONS
        ):
            GroupCollectionPermission.objects.get_or_create(
                group=group, collection=root_collection, permission=permission
            )
    home = HomePage.objects.first()
    if home is not None:
        for permission in Permission.objects.filter(
            content_type__app_label="wagtailcore", content_type__model="page", codename__in=EDITOR_PAGE_PERMISSIONS
        ):
            GroupPagePermission.objects.get_or_create(group=group, page=home, permission=permission)
    return group


def ensure_training_groups() -> None:
    from training.models import TrainingGroup

    for spec in DEFAULT_TRAINING_GROUPS:
        TrainingGroup.objects.get_or_create(name=spec["name"], defaults=spec)


def ensure_initial_admin() -> str:
    """Create the first administrator from the environment only when none exists. Returns a status code."""
    user_model = get_user_model()
    if user_model.objects.filter(is_superuser=True).exists():
        return "exists"
    email = settings.INITIAL_ADMIN_EMAIL
    password = settings.INITIAL_ADMIN_PASSWORD
    if not email or not password:
        return "not_configured"
    try:
        validate_password(password)
    except ValidationError as exc:
        raise ValueError("INITIAL_ADMIN_PASSWORD does not satisfy the password rules.") from exc
    user_model.objects.create_superuser(
        email=email, password=password, first_name="Beheerder", last_name="Fuji-Yama", must_change_password=True
    )
    return "created"


def ensure_base_content() -> HomePage:
    """Everything the site needs to exist: pages with their initial texts, club facts, editors' permissions, groups.
    Never overwrites what editors changed. Images, trainers and FAQ come from `seed_content` only."""
    home = ensure_home_page()
    site = reconcile_site(home)
    pages = ensure_core_pages(home)
    ensure_club_information(site, pages["contact"])
    ensure_editor_group()
    ensure_training_groups()
    return HomePage.objects.get(pk=home.pk)
