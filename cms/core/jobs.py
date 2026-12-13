"""Scheduled maintenance tasks and the supervised loop behind `run_jobs` (§9c.3).

M1 contains the loop, the advisory lock, the heartbeat/state mirror and the generic maintenance tasks. Message purge,
scheduled publication and notification retries are added by the milestones that introduce their data.
"""

import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management import call_command
from django.db import close_old_connections, connection
from django.utils import timezone

from .locks import advisory_lock
from .models import JobState

JOBS_LOCK = "fujiyama:jobs"
POLL_SECONDS = 60
WATCHDOG_SECONDS = 180
MAINTENANCE_HOUR, MAINTENANCE_MINUTE = 3, 5
BRUSSELS = ZoneInfo("Europe/Brussels")


def state_path() -> Path:
    return Path(os.environ.get("JOBS_STATE_DIR", "/tmp/fujiyama-jobs")) / "state.json"  # noqa: S108


def clear_sessions() -> None:
    call_command("clearsessions", verbosity=0)


def clear_expired_login_attempts() -> None:
    """Delete login-attempt rows whose cool-off has passed; active blocks are never touched."""
    from axes.models import AccessAttempt

    cutoff = timezone.now() - settings.AXES_COOLOFF_TIME
    AccessAttempt.objects.filter(attempt_time__lt=cutoff).delete()


def purge_messages() -> None:
    """Delete contact messages past the retention period (R28); only counts are logged."""
    from contact.notifications import purge_expired

    purge_expired()


def send_due_notifications() -> None:
    from contact.notifications import process_due

    process_due()


@dataclass(frozen=True)
class Task:
    name: str
    run: Callable[[], None]


DAILY_TASKS = (
    Task("clear_sessions", clear_sessions),
    Task("clear_login_attempts", clear_expired_login_attempts),
    Task("purge_messages", purge_messages),
)
POLL_TASKS = (Task("contact_notifications", send_due_notifications),)


def latest_due_instant(now: datetime) -> datetime:
    """The most recent 03:05 Brussels time that is not in the future, as a UTC instant."""
    local = now.astimezone(BRUSSELS)
    due = datetime.combine(local.date(), datetime.min.time().replace(hour=MAINTENANCE_HOUR, minute=MAINTENANCE_MINUTE))
    due = due.replace(tzinfo=BRUSSELS)
    if due > local:
        due = (datetime.combine(local.date() - timedelta(days=1), due.time())).replace(tzinfo=BRUSSELS)
    return due.astimezone(UTC)


def daily_is_due(task_name: str, now: datetime) -> bool:
    """Due when the last run started before the latest 03:05; a long outage causes one catch-up, not a replay."""
    last = JobState.objects.filter(name=task_name).values_list("last_run_at", flat=True).first()
    return last is None or last < latest_due_instant(now)


def run_task(task: Task, now: datetime) -> bool:
    """Run one task and persist only its name, timestamps and a sanitised failure code."""
    state, _ = JobState.objects.get_or_create(name=task.name)
    state.last_run_at = now
    try:
        task.run()
    except Exception as exc:  # noqa: BLE001 - recorded as a code; the loop must continue with other tasks
        state.last_error_code = type(exc).__name__[:60]
        ok = False
    else:
        state.last_success_at = now
        state.last_error_code = ""
        ok = True
    state.save()
    return ok


def run_pass(now: datetime | None = None) -> dict[str, bool]:
    """One poll: run the per-poll tasks, then the due daily tasks. Returns {name: succeeded} for the tasks that ran."""
    now = now or timezone.now()
    results = {task.name: run_task(task, now) for task in POLL_TASKS}
    for task in DAILY_TASKS:
        if daily_is_due(task.name, now):
            results[task.name] = run_task(task, now)
    return results


def task_snapshot() -> dict[str, dict]:
    return {
        state.name: {"ok": state.last_error_code == "", "code": state.last_error_code}
        for state in JobState.objects.all()
    }


def write_heartbeat(path: Path | None = None) -> None:
    path = path or state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"heartbeat": time.time(), "tasks": task_snapshot()}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    temporary.replace(path)


class Watchdog(threading.Thread):
    """Exits the process when the loop stops beating, so Compose can restart it (an unhealthy mark alone does not)."""

    def __init__(self, limit: float = WATCHDOG_SECONDS):
        super().__init__(daemon=True)
        self.limit = limit
        self.last_beat = time.monotonic()

    def beat(self) -> None:
        self.last_beat = time.monotonic()

    def run(self) -> None:
        while True:
            time.sleep(10)
            if time.monotonic() - self.last_beat > self.limit:
                os._exit(70)


def run_forever(poll_seconds: int = POLL_SECONDS) -> None:
    watchdog = Watchdog()
    watchdog.start()
    with advisory_lock(JOBS_LOCK, 0):
        while True:
            close_old_connections()
            connection.ensure_connection()
            run_pass()
            write_heartbeat()
            watchdog.beat()
            time.sleep(poll_seconds)
