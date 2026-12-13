import logging

from django.db import DatabaseError, connection
from django.http import HttpResponse, HttpResponseServerError
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)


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
