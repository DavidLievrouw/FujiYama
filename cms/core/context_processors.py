import logging

from django.conf import settings
from django.utils import timezone
from wagtail.images.models import SourceImageIOError
from wagtail.models import Site

from . import club
from .models import ClubInformation

logger = logging.getLogger(__name__)


def _club_information(request) -> ClubInformation:
    """The club facts for this request's site; a site without saved settings shows the model's defaults."""
    try:
        return ClubInformation.for_request(request)
    except Site.DoesNotExist:
        return ClubInformation()


def _trial_url(info: ClubInformation, request) -> str:
    if info.trial_target_id:
        url = info.trial_target.get_url(request=request)
        if url:
            return url
    return club.CONTACT_PATH


def _share_image_url(info: ClubInformation) -> str:
    if not info.share_image_id:
        return ""
    try:
        return settings.SITE_URL + info.share_image.get_rendition("fill-1200x630|format-jpeg").url
    except SourceImageIOError:
        logger.error("The share image could not be rendered.")
        return ""


def site(request):
    """Shared template data: club facts, menu, absolute URL helpers."""
    path = request.path
    menu = [
        {**item, "current": path == item["path"] or (item["path"] != "/" and path.startswith(item["path"]))}
        for item in club.MENU
    ]
    info = _club_information(request)
    user = getattr(request, "user", None)
    # No tracker for signed-in editors and administrators (R59); error pages drop it in their own template.
    tracker = {"url": settings.MATOMO_URL, "site_id": settings.MATOMO_SITE_ID}
    return {
        "club": info,
        "matomo": tracker if settings.MATOMO_URL and not (user and user.is_authenticated) else None,
        "phones": list(info.phones.all()) if info.pk else [],
        "menu": menu,
        "trial_url": _trial_url(info, request),
        "share_image_url": _share_image_url(info),
        "site_url": settings.SITE_URL,
        "canonical_url": settings.SITE_URL + path,
        "current_year": timezone.localdate().year,
    }
