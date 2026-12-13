"""Contact message notifications: claim, send, retry and purge (plan §9c.7, R28, R48).

A message is saved first and notified afterwards by the jobs container. Each dispatch is claimed in a short
transaction (attempt counters and a lease are written before the SMTP call) so two workers never send the same
message, and a crash mid-send cannot cause a silent endless retry.
"""

import calendar
import logging
import smtplib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import MAX_DISPATCHES_PER_CYCLE, ContactMessage

logger = logging.getLogger(__name__)

LEASE = timedelta(seconds=60)
RETRY_DELAY = timedelta(minutes=5)
MAX_PER_PASS = 5
SUBJECT = "Nieuw bericht via de website"
BRUSSELS = ZoneInfo("Europe/Brussels")
Notification = ContactMessage.Notification


def initial_notification_status() -> str:
    return Notification.PENDING if settings.SMTP_ENABLED else Notification.DISABLED


def error_code(exc: Exception) -> str:
    """A short, sanitised code: SMTP replies can echo addresses or credentials, so they are never stored."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "auth"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused)):
        return "recipient_refused"
    if isinstance(exc, smtplib.SMTPException):
        return "smtp"
    return "connection"


def _recipient() -> str:
    from core.models import ClubInformation

    info = ClubInformation.objects.first()
    return info.email if info else ""


def _claim(message_id: int, now: datetime) -> ContactMessage | None:
    with transaction.atomic():
        message = ContactMessage.objects.select_for_update().filter(pk=message_id).first()
        if message is None or message.notification_status != Notification.PENDING:
            return None
        if message.lease_until and message.lease_until > now:
            return None
        if message.next_attempt_at and message.next_attempt_at > now:
            return None
        if message.cycle_attempts >= MAX_DISPATCHES_PER_CYCLE:
            message.notification_status = Notification.FAILED
            message.notification_error = "lease_expired"
            message.lease_until = None
            message.save(update_fields=["notification_status", "notification_error", "lease_until"])
            return None
        message.notification_attempts += 1
        message.cycle_attempts += 1
        message.last_attempt_at = now
        message.lease_until = now + LEASE
        message.save(update_fields=["notification_attempts", "cycle_attempts", "last_attempt_at", "lease_until"])
        return message


def _send(message: ContactMessage, recipient: str) -> str:
    """Returns an empty string on success, otherwise a sanitised error code."""
    if not recipient:
        return "no_recipient"
    body = f"Naam: {message.name}\nE-mailadres: {message.email}\n\n{message.message}\n"
    email = EmailMessage(subject=SUBJECT, body=body, to=[recipient], reply_to=[message.email])
    try:
        sent = email.send(fail_silently=False)
    except (OSError, smtplib.SMTPException) as exc:
        return error_code(exc)
    return "" if sent else "not_sent"


def _finish(message: ContactMessage, code: str, now: datetime) -> None:
    with transaction.atomic():
        current = ContactMessage.objects.select_for_update().get(pk=message.pk)
        current.lease_until = None
        if not code:
            current.notification_status = Notification.SENT
            current.notified_at = now
            current.notification_error = ""
            current.next_attempt_at = None
        elif current.cycle_attempts >= MAX_DISPATCHES_PER_CYCLE or code == "no_recipient":
            current.notification_status = Notification.FAILED
            current.notification_error = code
            current.next_attempt_at = None
        else:
            current.notification_error = code
            current.next_attempt_at = now + RETRY_DELAY
        current.save()


def dispatch(message_id: int, now: datetime | None = None) -> bool:
    """Try to notify one message. Returns True when a send was attempted."""
    now = now or timezone.now()
    message = _claim(message_id, now)
    if message is None:
        return False
    code = _send(message, _recipient())
    _finish(message, code, timezone.now())
    if code:
        logger.warning("Contact notification failed (message %s, code %s).", message.pk, code)
    return True


def process_due(now: datetime | None = None, limit: int = MAX_PER_PASS) -> int:
    """Dispatch pending messages whose time has come; a leased message is left to its owner until the lease ends."""
    if not settings.SMTP_ENABLED:
        return 0
    now = now or timezone.now()
    due = (
        ContactMessage.objects.filter(notification_status=Notification.PENDING)
        .filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
        .filter(Q(lease_until__isnull=True) | Q(lease_until__lte=now))
        .order_by("id")
        .values_list("pk", flat=True)[:limit]
    )
    return sum(dispatch(pk, now) for pk in list(due))


def retry_failed(message_id: int, now: datetime | None = None) -> bool:
    """Administrator action: start a new cycle for a failed message. Only the cycle counter is reset."""
    if not settings.SMTP_ENABLED:
        return False
    now = now or timezone.now()
    with transaction.atomic():
        message = ContactMessage.objects.select_for_update().filter(pk=message_id).first()
        if message is None or message.notification_status != Notification.FAILED:
            return False
        message.notification_status = Notification.PENDING
        message.cycle_attempts = 0
        message.next_attempt_at = now
        message.lease_until = None
        message.notification_error = ""
        message.save()
    return True


def subtract_months(moment: datetime, months: int) -> datetime:
    """The same Brussels wall-clock time `months` calendar months earlier, clamped to the end of a shorter month."""
    local = moment.astimezone(BRUSSELS)
    index = local.year * 12 + (local.month - 1) - months
    year, month = divmod(index, 12)
    month += 1
    day = min(local.day, calendar.monthrange(year, month)[1])
    return local.replace(year=year, month=month, day=day)


def retention_months() -> int:
    from core.models import TechnicalSettings

    technical = TechnicalSettings.objects.first()
    return technical.message_retention_months if technical else 12


def purge_expired(now: datetime | None = None) -> int:
    """Delete messages older than the retention period. Only the number of deleted rows is logged."""
    now = now or timezone.now()
    cutoff = subtract_months(now, retention_months())
    stale = list(ContactMessage.objects.filter(received_at__lt=cutoff).values_list("pk", flat=True))
    for start in range(0, len(stale), 500):
        ContactMessage.objects.filter(pk__in=stale[start : start + 500]).delete()
    if stale:
        logger.info("Deleted %s contact messages past the retention period.", len(stale))
    return len(stale)
