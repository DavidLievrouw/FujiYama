import logging
from xml.sax.saxutils import escape

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpResponse, HttpResponseServerError
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.cache import cache_control, never_cache
from django.views.decorators.http import require_safe
from wagtail.models import Site

logger = logging.getLogger(__name__)


@require_safe
@cache_control(public=True, max_age=3600)
def robots_txt(request):
    """Everything is indexable except the admin (R52); the sitemap URL is absolute, from SITE_URL."""
    lines = ["User-agent: *", f"Disallow: /{settings.ADMIN_PATH}", "", f"Sitemap: {settings.SITE_URL}/sitemap.xml", ""]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")


def sitemap_pages():
    """The five core pages that are live: Home (the site root) and its direct children. Month pages are not listed."""
    site = Site.objects.filter(is_default_site=True).select_related("root_page").first()
    if site is None or not site.root_page.live:
        return []
    return [site.root_page, *site.root_page.get_children().live().public().order_by("path")]


@require_safe
@cache_control(public=True, max_age=3600)
def sitemap_xml(request):
    entries = []
    for page in sitemap_pages():
        parts = page.get_url_parts()
        if parts is None:
            continue
        location = escape(settings.SITE_URL + parts[2])
        entry = f"  <url>\n    <loc>{location}</loc>\n"
        if page.last_published_at:
            entry += f"    <lastmod>{timezone.localdate(page.last_published_at).isoformat()}</lastmod>\n"
        entries.append(entry + "  </url>\n")
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(entries) + "</urlset>\n"
    )
    return HttpResponse(body, content_type="application/xml; charset=utf-8")


@require_safe
@never_cache
def healthz(request):
    """200 only when the database answers; no details about the configuration are ever returned."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        logger.error("Health check: database unreachable.")
        return HttpResponse("unavailable\n", status=503, content_type="text/plain")
    return HttpResponse("ok\n", content_type="text/plain")


def _error(request, template, status):
    return HttpResponse(render_to_string(template, request=request), status=status)


def bad_request(request, exception=None):
    return _error(request, "errors/400.html", 400)


def permission_denied(request, exception=None):
    return _error(request, "errors/403.html", 403)


def page_not_found(request, exception=None):
    return _error(request, "errors/404.html", 404)


def csrf_failure(request, reason=""):
    if request.method == "POST":
        from contact.views import csrf_failure_response

        response = csrf_failure_response(request)
        if response is not None:
            return response
    return _error(request, "errors/403.html", 403)


def server_error(request):
    """Must not depend on the database, site settings or context processors."""
    return HttpResponseServerError(render_to_string("errors/500.html"))
