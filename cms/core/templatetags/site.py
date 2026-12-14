import json
import logging

from django import template
from django.utils.html import mark_safe
from wagtail.images.models import SourceImageIOError

logger = logging.getLogger(__name__)
register = template.Library()

_SCRIPT_SAFE = {ord("<"): "\\u003C", ord(">"): "\\u003E", ord("&"): "\\u0026", 0x2028: "\\u2028", 0x2029: "\\u2029"}


@register.simple_tag(takes_context=True)
def club_json_ld(context):
    """schema.org data for the club, built from the club settings; safe to place inside a script element."""
    club = context["club"]
    data = {
        "@context": "https://schema.org",
        "@type": "SportsActivityLocation",
        "name": club.club_name,
        "url": context["site_url"] + "/",
        "description": club.footer_text,
        "address": {
            "@type": "PostalAddress",
            "streetAddress": club.street,
            "postalCode": club.postal_code,
            "addressLocality": club.city,
            "addressCountry": "BE",
        },
    }
    if club.email:
        data["email"] = club.email
    phones = context.get("phones")
    if phones:
        data["telephone"] = phones[0].tel
    if club.facebook_url:
        data["sameAs"] = [club.facebook_url]
    if context.get("share_image_url"):
        data["image"] = context["share_image_url"]
    return mark_safe(json.dumps(data, ensure_ascii=False).translate(_SCRIPT_SAFE))  # noqa: S308 - escaped above


@register.simple_tag(takes_context=True)
def events_json_ld(context, events):
    """schema.org data for the calendar activities shown, organised by the club; safe inside a script element."""
    club = context["club"]
    organizer = {"@type": "SportsOrganization", "name": club.club_name, "url": context["site_url"] + "/"}
    data = [{**event, "organizer": organizer} for event in events]
    return mark_safe(json.dumps(data, ensure_ascii=False).translate(_SCRIPT_SAFE))  # noqa: S308 - escaped above


def _specs(image, widths: list[int], ratio: float | None) -> list[tuple[int, str]]:
    usable = sorted({w for w in widths if w <= image.width}) or [min(widths)]
    return [(w, f"fill-{w}x{round(w / ratio)}" if ratio else f"width-{w}") for w in usable]


@register.inclusion_tag("core/_picture.html")
def picture(image, alt, sizes, ratio=None, widths="400,800,1200", css_class="", lazy=True):
    """Responsive image: WebP sources plus a fallback in the original format (PNG keeps its transparency).
    Widths larger than the original are skipped; explicit width/height prevent layout shift."""
    if not image:
        return {"fallback": None}
    ratio_value = None
    if ratio:
        width_part, _, height_part = str(ratio).partition("x")
        ratio_value = int(width_part) / int(height_part)
    specs = _specs(image, [int(w) for w in str(widths).split(",")], ratio_value)
    try:
        originals = [(w, image.get_rendition(spec)) for w, spec in specs]
        webps = [(w, image.get_rendition(f"{spec}|format-webp")) for w, spec in specs]
    except SourceImageIOError:
        logger.error("Image %s could not be rendered.", image.pk)
        return {"fallback": None}
    fallback = originals[len(originals) // 2][1]
    return {
        "fallback": fallback,
        "srcset": ", ".join(f"{r.url} {w}w" for w, r in originals),
        "webp_srcset": ", ".join(f"{r.url} {w}w" for w, r in webps),
        "sizes": sizes,
        "alt": alt,
        "css_class": css_class,
        "lazy": lazy,
    }
