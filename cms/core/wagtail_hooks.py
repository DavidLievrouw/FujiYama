from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import re_path
from django_otp.plugins.otp_totp.models import TOTPDevice
from wagtail import hooks
from wagtail.models import Page
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet
from wagtail_2fa import views as otp_views

from training.models import FaqItem

from .account import FirstLoginPanel
from .models import CorePage, HomePage, Trainer, User

CORE_PAGE_PROTECTED = "Deze pagina hoort bij de vaste pagina's van de website en kan niet worden {action}."


def _is_core_page(page) -> bool:
    return isinstance(page, Page) and issubclass(page.specific_class, (HomePage, CorePage))


def _deny(request, action: str):
    messages.error(request, CORE_PAGE_PROTECTED.format(action=action))
    return redirect("wagtailadmin_home")


@hooks.register("before_unpublish_page")
def protect_unpublish(request, page):
    """Editors may publish but not unpublish the core pages; administrators may (R46)."""
    if _is_core_page(page) and not request.user.is_superuser:
        return _deny(request, "offline gehaald")
    return None


@hooks.register("before_delete_page")
def protect_delete(request, page):
    return _deny(request, "verwijderd") if _is_core_page(page) else None


@hooks.register("before_move_page")
def protect_move(request, page_to_move, destination):
    return _deny(request, "verplaatst") if _is_core_page(page_to_move) else None


@hooks.register("before_copy_page")
def protect_copy(request, page):
    return _deny(request, "gekopieerd") if _is_core_page(page) else None


@hooks.register("before_bulk_action")
def protect_bulk_actions(request, action_type, objects, action_class_instance):
    if action_type not in {"delete", "unpublish", "move"}:
        return None
    if action_type == "unpublish" and request.user.is_superuser:
        return None
    if any(_is_core_page(obj) for obj in objects):
        return _deny(request, "gewijzigd")
    return None


class TrainerViewSet(SnippetViewSet):
    model = Trainer
    icon = "user"
    menu_label = "Trainers"
    menu_name = "trainers"
    menu_order = 200
    add_to_admin_menu = True
    list_display = ["name", "role"]


class FaqItemViewSet(SnippetViewSet):
    model = FaqItem
    icon = "help"
    menu_label = "Veelgestelde vragen"
    menu_name = "veelgestelde-vragen"
    menu_order = 210
    add_to_admin_menu = True
    list_display = ["question"]


register_snippet(TrainerViewSet)
register_snippet(FaqItemViewSet)


def _require_verified_superuser(request):
    user = request.user
    if not (user.is_authenticated and user.is_superuser and user.is_verified()):
        raise PermissionDenied


class OwnerGuardedDeviceListView(otp_views.DeviceListView):
    """Another user's devices are visible to a 2FA-verified administrator only (R42)."""

    def dispatch(self, request, *args, **kwargs):
        owner = get_object_or_404(User, pk=kwargs["user_id"])
        if owner.pk != request.user.pk:
            _require_verified_superuser(request)
        return super().dispatch(request, *args, **kwargs)


class OwnerGuardedDeviceDeleteView(otp_views.DeviceDeleteView):
    """The device owner is resolved from the database; a posted user_id is never trusted for authorisation."""

    def dispatch(self, request, *args, **kwargs):
        device = get_object_or_404(TOTPDevice, pk=kwargs["pk"])
        if device.user_id != request.user.pk:
            _require_verified_superuser(request)
        return super().dispatch(request, *args, **kwargs)


@hooks.register("construct_main_menu")
def hide_documents_menu(request, menu_items):
    # Wagtail's admin needs the documents app, but the site has no document library (editors upload images only).
    menu_items[:] = [item for item in menu_items if item.name != "documents"]


@hooks.register("register_account_settings_panel")
def first_login_panel(request, user, profile):
    return FirstLoginPanel(request, user, profile)


@hooks.register("register_admin_urls", order=-100)
def guarded_two_factor_urls():
    # Same paths and names as wagtail_2fa; these take precedence because this hook runs first.
    return [
        re_path(
            r"^2fa/devices/(?P<user_id>\d+)$", OwnerGuardedDeviceListView.as_view(), name="wagtail_2fa_device_list"
        ),
        re_path(
            r"^2fa/devices/(?P<pk>\d+)/remove$",
            OwnerGuardedDeviceDeleteView.as_view(),
            name="wagtail_2fa_device_remove",
        ),
    ]
