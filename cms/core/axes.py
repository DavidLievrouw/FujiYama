from axes.handlers.database import AxesDatabaseHandler

USER_AGENT_PLACEHOLDER = "-"


def canonical_username(request, credentials):
    """The lockout identity: the stored e-mail of an existing account, else the normalised submitted address."""
    from django.contrib.auth import get_user_model

    submitted = ((credentials or {}).get("username") or (request.POST.get("username") if request else "") or "").strip()
    if not submitted:
        return None
    user_model = get_user_model()
    stored = user_model.objects.filter(email__iexact=submitted).values_list("email", flat=True).first()
    return stored or submitted.lower()


class FujiYamaAxesHandler(AxesDatabaseHandler):
    """Axes stores one failure row per user agent, each with its own expiry. A constant user agent keeps one
    row (and one expiry) per IP/e-mail combination, so a 15-minute block cannot be shortened by varying headers.
    The real request header is untouched."""

    def user_login_failed(self, sender, credentials, request=None, **kwargs):
        if request is not None:
            request.axes_user_agent = USER_AGENT_PLACEHOLDER
        return super().user_login_failed(sender, credentials, request=request, **kwargs)
