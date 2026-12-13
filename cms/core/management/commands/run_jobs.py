from django.core.management.base import BaseCommand, CommandError

from core import jobs
from core.locks import LockNotAcquired


class Command(BaseCommand):
    help = "Supervised scheduler loop (60 s poll). Only one instance runs at a time (database advisory lock)."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one pass and exit (for diagnostics).")

    def handle(self, *args, **options):
        if options["once"]:
            results = jobs.run_pass()
            jobs.write_heartbeat()
            for name, ok in sorted(results.items()):
                self.stdout.write(f"{name}: {'ok' if ok else 'failed'}")
            return
        try:
            jobs.run_forever()
        except LockNotAcquired as exc:
            raise CommandError("Another scheduler instance is already running.") from exc
