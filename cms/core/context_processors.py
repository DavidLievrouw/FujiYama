from django.conf import settings
from django.utils import timezone

from . import club


def site(request):
    """Shared template data: club facts, menu, absolute URL helpers."""
    path = request.path
    menu = [
        {**item, "current": path == item["path"] or (item["path"] != "/" and path.startswith(item["path"]))}
        for item in club.MENU
    ]
    phones = [{**phone, "short": phone["name"].split()[0]} for phone in club.PHONES]
    return {
        "club": club,
        "menu": menu,
        "phones": phones,
        "site_url": settings.SITE_URL,
        "canonical_url": settings.SITE_URL + path,
        "current_year": timezone.localdate().year,
    }
