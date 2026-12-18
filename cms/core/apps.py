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

        self.hide_sidebar_search()

    @staticmethod
    def hide_sidebar_search():
        """Wagtail's sidebar search only finds page and image titles, never activities, trainers or screens, so it
        misleads editors. Wagtail shows the box only while a search area is available and has no hook to remove the
        built-in ones. The lists inside the pages (including the one for activities) keep their own search box."""
        from wagtail.admin.search import admin_search_areas

        admin_search_areas.search_items_for_request = lambda request: []


class UsersConfig(WagtailUsersAppConfig):
    """Replaces "wagtail.users" in INSTALLED_APPS, so the user screens use core.users.UserViewSet."""

    user_viewset = "core.users.UserViewSet"
