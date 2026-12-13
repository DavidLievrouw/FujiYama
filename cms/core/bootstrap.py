"""Idempotent site bootstrap shared by normal startup (non-destructive) and `seed_content` (after a reset)."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Locale, Page, Site

from .models import HomePage

EDITOR_GROUP = "Redacteur"
DEFAULT_TRAINING_GROUPS = (
    {"name": "Senioren (12+)", "age_label": "12+", "order": 1},
    {"name": "Junioren (6+)", "age_label": "6+", "order": 2},
)


def ensure_wagtail_roots() -> Page:
    """Technical root page (depth 1) and default locale; a flush removes the ones Wagtail's migration created."""
    locale, _ = Locale.objects.get_or_create(
        language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE)
    )
    root = Page.get_first_root_node()
    if root is None:
        root = Page.add_root(title="Root", slug="root", locale=locale, live=True)
    return root


def ensure_home_page() -> HomePage:
    root = ensure_wagtail_roots()
    home = HomePage.objects.first()
    if home is None:
        # Wagtail's generic "Welcome" page is replaced by the real home page.
        for child in root.get_children().exclude(content_type__model="homepage"):
            if child.slug == "home":
                child.delete()
        home = root.add_child(instance=HomePage(title="Home", slug="home", live=True))
    return home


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
    group, _ = Group.objects.get_or_create(name=EDITOR_GROUP)
    access = Permission.objects.get(content_type__app_label="wagtailadmin", codename="access_admin")
    group.permissions.add(access)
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
    home = ensure_home_page()
    reconcile_site(home)
    ensure_editor_group()
    ensure_training_groups()
    return home
