from django.conf import settings
from django.urls import include, path
from django.views.decorators.cache import never_cache
from wagtail import urls as wagtail_urls
from wagtail.admin import urls as wagtailadmin_urls
from wagtail.admin.auth import require_admin_access

from core import views
from core.account import GuidedAccountView

handler400 = "core.views.bad_request"
handler403 = "core.views.permission_denied"
handler404 = "core.views.page_not_found"
handler500 = "core.views.server_error"

urlpatterns = [
    path("healthz", views.healthz, name="healthz"),
    path("robots.txt", views.robots_txt, name="robots_txt"),
    path("sitemap.xml", views.sitemap_xml, name="sitemap_xml"),
    # Replaces Wagtail's own account page (same path and name), with the same admin decorators.
    path(
        f"{settings.ADMIN_PATH}account/",
        never_cache(require_admin_access(GuidedAccountView.as_view())),
        name="wagtailadmin_account",
    ),
    path(settings.ADMIN_PATH, include(wagtailadmin_urls)),
    path("", include(wagtail_urls)),
]
