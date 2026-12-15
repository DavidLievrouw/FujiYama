from django.apps import AppConfig
from wagtail.users.apps import WagtailUsersAppConfig


class CoreConfig(AppConfig):
    name = "core"
    verbose_name = "Website"
    default_auto_field = "django.db.models.BigAutoField"
    default = True  # this module holds two configs; "core" in INSTALLED_APPS means this one


class UsersConfig(WagtailUsersAppConfig):
    """Replaces "wagtail.users" in INSTALLED_APPS, so the user screens use core.users.UserViewSet."""

    user_viewset = "core.users.UserViewSet"
