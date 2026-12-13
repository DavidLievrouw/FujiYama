from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from core import bootstrap
from core.locks import LockNotAcquired, advisory_lock
from core.preflight import check_database

STARTUP_LOCK = "fujiyama:startup"
STARTUP_LOCK_TIMEOUT = 60


class Command(BaseCommand):
    help = "Normal CMS startup work: preflight, migrations and non-destructive bootstrap, under a database lock."

    def handle(self, *args, **options):
        problems = check_database()
        if problems:
            for problem in problems:
                self.stderr.write(f"[{problem.code}] {problem.message}")
            raise CommandError("Database preflight failed.")
        try:
            with advisory_lock(STARTUP_LOCK, STARTUP_LOCK_TIMEOUT):
                call_command("migrate", interactive=False, verbosity=1)
                bootstrap.ensure_base_content()
                status = bootstrap.ensure_initial_admin()
        except LockNotAcquired as exc:
            raise CommandError(str(exc)) from exc
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        messages = {
            "created": "Initial administrator created; the password must be changed at first login.",
            "exists": "An administrator already exists; nothing changed.",
            "not_configured": "No administrator exists and INITIAL_ADMIN_EMAIL/INITIAL_ADMIN_PASSWORD are not set.",
        }
        self.stdout.write(messages[status])
