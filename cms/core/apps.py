from django.apps import AppConfig
from wagtail.users.apps import WagtailUsersAppConfig


class CoreConfig(AppConfig):
    name = "core"
    verbose_name = "Website"
    default_auto_field = "django.db.models.BigAutoField"
    default = True  # this module holds two configs; "core" in INSTALLED_APPS means this one

    def ready(self):
        from django.db import models
        from wagtail.admin.forms.models import register_form_field_override

        from .widgets import HalfHourTimeInput

        # Every time field in the admin offers half hours, so 20:30 is one click away.
        register_form_field_override(models.TimeField, override={"widget": HalfHourTimeInput})


class UsersConfig(WagtailUsersAppConfig):
    """Replaces "wagtail.users" in INSTALLED_APPS, so the user screens use core.users.UserViewSet."""

    user_viewset = "core.users.UserViewSet"
