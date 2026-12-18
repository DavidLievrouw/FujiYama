"""The contact form: a plain HTML POST, handled on the server (plan §9c.7, R48).

Every response that carries a form token is uncacheable. Visitor input is only ever echoed back through template
autoescaping and is never logged.
"""

import hashlib
import logging
import time
import uuid

from django.core import signing
from django.db import DatabaseError, IntegrityError, transaction
from django.http import HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.template.response import TemplateResponse
from django.utils.cache import add_never_cache_headers

from .forms import ContactForm
from .models import ContactMessage
from .notifications import initial_notification_status
from .spam_check import Verdict, check_solution, issue_challenge

logger = logging.getLogger(__name__)

TOKEN_SALT = "contact-form"  # noqa: S105 - a signing namespace, not a secret
SENT_SALT = "contact-sent"
TOKEN_MAX_AGE = 3600
MIN_FORM_AGE = 2
LIMIT_HEADER = "HTTP_X_LIMIT_REQ_STATUS"
LIMITED_STATES = {"REJECTED", "REJECTED_DRY_RUN"}

FORM_EXPIRED = (
    "Het formulier stond te lang open. Je bericht is bewaard in het formulier: controleer het en verstuur opnieuw."
)
TOO_FAST = "Dat ging snel. Wacht een paar seconden en verstuur opnieuw."
TOO_MANY = (
    "Er werden net veel berichten verstuurd. Wacht een minuut en verstuur dan opnieuw: je bericht blijft hier staan."
)
CSRF_FAILED = "Je sessie is verlopen. Je bericht is bewaard in het formulier: controleer het en verstuur opnieuw."
REPLAYED = "Dit formulier werd al verstuurd met andere gegevens. Controleer je bericht en verstuur opnieuw."
SAVE_FAILED = "Je bericht kon niet worden opgeslagen. Probeer het later opnieuw of bel ons."
SPAM_CHECK_FAILED = "De spamcontrole is mislukt of verlopen. Je bericht staat nog in het formulier: verstuur opnieuw."


def new_token() -> str:
    return signing.dumps({"k": uuid.uuid4().hex, "t": time.time()}, salt=TOKEN_SALT, compress=False)


def read_token(token: str) -> dict | None:
    try:
        data = signing.loads(token, salt=TOKEN_SALT, max_age=TOKEN_MAX_AGE)
    except signing.BadSignature:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("k"), str) or not isinstance(data.get("t"), (int, float)):
        return None
    return data


def payload_hash(cleaned: dict) -> str:
    joined = "\x00".join((cleaned["naam"], cleaned["email"], cleaned["bericht"]))
    return hashlib.sha256(joined.encode()).hexdigest()


def render_form(request, page, form, *, token, error="", sent=False, needs_script=False, status=200):
    context = page.get_context(request)
    context.update({"form": form, "token": token, "form_error": error, "sent": sent, "needs_script": needs_script})
    response = TemplateResponse(request, page.get_template(request), context, status=status)
    add_never_cache_headers(response)
    return response


def challenge_response(request, page):
    """Hand the browser a proof-of-work challenge bound to its form token (never cached)."""
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])
    data = read_token(request.GET.get("nonce", ""))
    if data is None:
        response = JsonResponse({"error": "Het formulier is verlopen."}, status=400)
    else:
        response = JsonResponse(issue_challenge(data["k"]))
    add_never_cache_headers(response)
    return response


def _unsent_form(request) -> ContactForm:
    """A bound form that keeps what the visitor typed without showing per-field errors."""
    form = ContactForm(request.POST)
    form.is_valid()
    form.errors.clear()
    return form


def _redirect_sent(page, request, key: str):
    token = signing.dumps({"r": key}, salt=SENT_SALT, compress=False)
    response = HttpResponseRedirect(f"{page.get_url(request)}?verzonden={token}")
    add_never_cache_headers(response)
    return response


def _is_sent_marker(value: str) -> bool:
    try:
        signing.loads(value, salt=SENT_SALT, max_age=TOKEN_MAX_AGE)
    except signing.BadSignature:
        return False
    return True


def handle_contact(request, page):
    if request.method == "POST":
        return _post(request, page)
    if request.method in ("GET", "HEAD"):
        if _is_sent_marker(request.GET.get("verzonden", "")):
            return render_form(request, page, ContactForm(), token="", sent=True)
        return render_form(request, page, ContactForm(), token=new_token())
    return HttpResponseNotAllowed(["GET", "HEAD", "POST"])


def _post(request, page):
    if request.META.get(LIMIT_HEADER) in LIMITED_STATES:
        return render_form(request, page, _unsent_form(request), token=new_token(), error=TOO_MANY, status=429)

    if request.POST.get("hp"):
        return _redirect_sent(page, request, uuid.uuid4().hex)

    data = read_token(request.POST.get("form_token", ""))
    if data is None:
        return render_form(request, page, _unsent_form(request), token=new_token(), error=FORM_EXPIRED)
    token = request.POST["form_token"]
    if time.time() - data["t"] < MIN_FORM_AGE:
        return render_form(request, page, _unsent_form(request), token=token, error=TOO_FAST)

    verdict = check_solution(request.POST.get("altcha", ""), data["k"])
    if verdict is Verdict.MISSING:
        return render_form(request, page, _unsent_form(request), token=token, needs_script=True)
    if verdict is Verdict.REJECTED:
        return render_form(request, page, _unsent_form(request), token=token, error=SPAM_CHECK_FAILED)

    form = ContactForm(request.POST)
    if not form.is_valid():
        return render_form(request, page, form, token=token)

    key = data["k"]
    digest = payload_hash(form.cleaned_data)
    try:
        with transaction.atomic():
            ContactMessage.objects.create(
                name=form.cleaned_data["naam"],
                email=form.cleaned_data["email"],
                message=form.cleaned_data["bericht"],
                submission_key=key,
                payload_hash=digest,
                notification_status=initial_notification_status(),
            )
    except IntegrityError:
        existing = ContactMessage.objects.filter(submission_key=key).values_list("payload_hash", flat=True).first()
        if existing == digest:
            return _redirect_sent(page, request, key)
        if existing is None:
            logger.error("Contact message could not be saved (integrity error).")
            return render_form(request, page, form, token=new_token(), error=SAVE_FAILED, status=503)
        return render_form(request, page, form, token=new_token(), error=REPLAYED)
    except DatabaseError as exc:
        logger.error("Contact message could not be saved (%s).", type(exc).__name__)
        return render_form(request, page, form, token=token, error=SAVE_FAILED, status=503)
    return _redirect_sent(page, request, key)


def csrf_failure_response(request):
    """The CSRF failure view for the contact form: keep the visitor's message and offer a fresh form."""
    from .models import ContactPage

    page = ContactPage.objects.live().first()
    if page is None or request.path != page.get_url(request):
        return None
    return render_form(request, page, _unsent_form(request), token=new_token(), error=CSRF_FAILED, status=403)
