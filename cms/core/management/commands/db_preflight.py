from django.core.management.base import BaseCommand, CommandError

from core.preflight import check_database


class Command(BaseCommand):
    help = "Verify that the database meets the requirements (MariaDB 10.5+, InnoDB, utf8mb4, strict mode, time zones)."

    def handle(self, *args, **options):
        problems = check_database()
        if problems:
            for problem in problems:
                self.stderr.write(f"[{problem.code}] {problem.message}")
            raise CommandError("Database preflight failed.")
        self.stdout.write("Database preflight passed.")
