from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.urls import re_path
from django_otp.plugins.otp_totp.models import TOTPDevice
from wagtail import hooks
from wagtail_2fa import views as otp_views

from .models import User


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
