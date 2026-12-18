from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.templatetags.static import static
from django.urls import path, re_path, reverse
from django.utils.functional import cached_property
from django.utils.html import format_html
from django_otp.plugins.otp_totp.models import TOTPDevice
from wagtail import hooks
from wagtail.admin.menu import MenuItem
from wagtail.admin.widgets.button import HeaderButton
from wagtail.documents.wagtail_hooks import DocumentsSummaryItem
from wagtail.models import Page, Site
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import IndexView as SnippetIndexView
from wagtail.snippets.views.snippets import SnippetViewSet
from wagtail_2fa import views as otp_views

from training.models import FaqItem

from .admin_links import ClubInformationEditView, ViewOnSiteCreateView, ViewOnSiteEditView
from .dashboard import QuickStartPanel
from .models import CorePage, HomePage, Trainer, User

CORE_PAGE_PROTECTED = "Deze pagina hoort bij de vaste pagina's van de website en kan niet worden {action}."
HIDDEN_MAIN_MENU_ITEMS = {"documents", "reports", "help"}
HIDDEN_SETTINGS_MENU_ITEMS = {"workflows", "workflow-tasks", "sites", "collections", "groups"}
REORDER_LABEL = "Volgorde wijzigen"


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


class OrderableIndexView(SnippetIndexView):
    """The order of trainers and questions matters on the site, so reordering is a visible button, not hidden in "…"."""

    @cached_property
    def header_buttons(self):
        buttons = list(super().header_buttons)
        if self.reorder_button:
            buttons.append(HeaderButton(REORDER_LABEL, url=self.reorder_button.url, icon_name="list-ul", priority=20))
        return buttons

    @cached_property
    def header_more_buttons(self):
        return [button for button in super().header_more_buttons if button is not self.reorder_button]


class TrainerViewSet(SnippetViewSet):
    model = Trainer
    icon = "user"
    menu_label = "Trainers"
    menu_name = "trainers"
    menu_order = 200
    add_to_admin_menu = True
    index_view_class = OrderableIndexView
    add_view_class = ViewOnSiteCreateView
    edit_view_class = ViewOnSiteEditView
    list_display = ["name", "role"]


class FaqItemViewSet(SnippetViewSet):
    model = FaqItem
    icon = "help"
    menu_label = "Veelgestelde vragen"
    menu_name = "veelgestelde-vragen"
    menu_order = 210
    add_to_admin_menu = True
    index_view_class = OrderableIndexView
    add_view_class = ViewOnSiteCreateView
    edit_view_class = ViewOnSiteEditView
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
        self.owner_id = device.user_id
        if device.user_id != request.user.pk:
            _require_verified_superuser(request)
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        return reverse("wagtail_2fa_device_list", kwargs={"user_id": self.owner_id})


class PagesMenuItem(MenuItem):
    """A plain link to the listing of the site's pages. Wagtail's own item opens a tree whose page names lead to an
    empty list of child pages; in the listing a page name opens the page's edit form. Administrators would otherwise
    land on the technical root level, which says "configure a site"."""


def _pages_url(request, fallback: str) -> str:
    site = Site.find_for_request(request) or Site.objects.filter(is_default_site=True).first()
    return reverse("wagtailadmin_explore", args=[site.root_page_id]) if site else fallback


@hooks.register("construct_main_menu")
def simplify_main_menu(request, menu_items):
    # Simplified admin (§6a): developer features are hidden for everyone. Hiding is not the protection; the server
    # permissions stay as they are. Wagtail needs the documents app, but the site has no document library.
    menu_items[:] = [
        PagesMenuItem(
            item.label, _pages_url(request, item.url), name=item.name, icon_name=item.icon_name, order=item.order
        )
        if item.name == "explorer"
        else item
        for item in menu_items
        if item.name not in HIDDEN_MAIN_MENU_ITEMS
    ]


@hooks.register("construct_settings_menu")
def simplify_settings_menu(request, menu_items):
    menu_items[:] = [item for item in menu_items if item.name not in HIDDEN_SETTINGS_MENU_ITEMS]


@hooks.register("register_admin_menu_item")
def register_guide_menu_item():
    return MenuItem("Handleiding", reverse("handleiding"), name="handleiding", icon_name="help", order=11000)


@hooks.register("construct_main_menu")
def add_statistics_menu_item(request, menu_items):
    """A plain link to the club's own Matomo for administrators only (R59); Matomo has its own sign-in."""
    if settings.MATOMO_URL and request.user.is_superuser:
        menu_items.append(
            MenuItem(
                "Statistieken",
                settings.MATOMO_URL,
                name="statistieken",
                icon_name="view",
                order=10500,
                attrs={"target": "_blank", "rel": "noopener"},
            )
        )


@hooks.register("construct_homepage_summary_items", order=100)
def hide_documents_summary(request, summary_items):
    summary_items[:] = [item for item in summary_items if not isinstance(item, DocumentsSummaryItem)]


@hooks.register("construct_homepage_panels")
def add_quick_start_panel(request, panels):
    panel = QuickStartPanel(request.user)
    if panel.actions:
        panels.append(panel)


@hooks.register("insert_global_admin_css")
def admin_css():
    return format_html('<link rel="stylesheet" href="{}">', static("beheer/beheer.css"))


def guide_view(request):
    return TemplateResponse(
        request,
        "core/admin/handleiding.html",
        {
            "page_title": "Handleiding",
            "is_administrator": request.user.is_superuser,
            "statistics_enabled": bool(settings.MATOMO_URL),
        },
    )


@hooks.register("register_admin_urls")
def register_guide_url():
    return [path("handleiding/", guide_view, name="handleiding")]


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
        # Same path as wagtail.contrib.settings' edit view, so saving the club information links to the website.
        path(
            "settings/core/clubinformation/<int:pk>/",
            ClubInformationEditView.as_view(),
            {"app_name": "core", "model_name": "clubinformation"},
        ),
    ]
