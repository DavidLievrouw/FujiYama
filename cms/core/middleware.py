from django.conf import settings
from django.shortcuts import redirect
from django.urls import Resolver404, resolve, reverse
from wagtail_2fa.middleware import VerifyUserPermissionsMiddleware

from .account import FIRST_LOGIN_PANEL

ADMIN_PREFIX = "/" + settings.ADMIN_PATH


def is_admin_path(path: str) -> bool:
    return path.startswith(ADMIN_PREFIX)


class AdminVerifyUserMiddleware(VerifyUserPermissionsMiddleware):
    """Two-factor enforcement, scoped to the admin: a partly signed-in staff session never blocks public pages."""

    def process_request(self, request):
        if not is_admin_path(request.path_info):
            return None
        if _awaiting_password_change(request):
            return None
        return super().process_request(request)


def _awaiting_password_change(request) -> bool:
    """The one exception to 2FA enforcement: the own-account page while a temporary password is replaced."""
    user = request.user
    if not user.is_authenticated or not getattr(user, "must_change_password", False):
        return False
    try:
        return resolve(request.path_info).url_name == "wagtailadmin_account"
    except Resolver404:
        return False


class ForcePasswordChangeMiddleware:
    """Sends users with a temporary password to their account page before anything else in the admin.
    It comes before the 2FA middleware, so the password is changed before an authenticator is enrolled."""

    allowed_url_names = {
        "wagtailadmin_account",
        "wagtailadmin_logout",
        "wagtailadmin_login",
        "wagtailadmin_javascript_catalog",
        "wagtailadmin_sprite",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if self._must_redirect(request):
            return redirect(f"{reverse('wagtailadmin_account')}#{FIRST_LOGIN_PANEL}-section")
        previous_hash = self._pending_password_hash(request)
        response = self.get_response(request)
        if previous_hash is not None and response.status_code == 302:
            self._clear_flag_if_changed(request.user.pk, previous_hash)
        return response

    def _pending_password_hash(self, request):
        """The password hash before an own-account POST by a user who still has a temporary password."""
        user = request.user
        if request.method != "POST" or not is_admin_path(request.path_info) or not user.is_authenticated:
            return None
        if not getattr(user, "must_change_password", False):
            return None
        if request.POST.get("password-new_password1") and request.POST.get(
            "password-new_password1"
        ) == request.POST.get("password-old_password"):
            return None  # re-using the temporary password does not count as choosing an own one
        return user.password

    @staticmethod
    def _clear_flag_if_changed(user_id, previous_hash):
        from django.contrib.auth import get_user_model

        model = get_user_model()
        current = model.objects.filter(pk=user_id).values_list("password", flat=True).first()
        if current is not None and current != previous_hash:
            model.objects.filter(pk=user_id).update(must_change_password=False)

    def _must_redirect(self, request) -> bool:
        if not is_admin_path(request.path_info):
            return False
        user = request.user
        if not user.is_authenticated or not getattr(user, "must_change_password", False):
            return False
        try:
            url_name = resolve(request.path_info).url_name
        except Resolver404:
            return False
        return url_name not in self.allowed_url_names
