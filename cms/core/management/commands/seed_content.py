import os
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from core import bootstrap, seed
from core.locks import LockNotAcquired, advisory_lock
from core.preflight import check_database, database_name

STARTUP_LOCK = "fujiyama:startup"


def _unmanaged_tables() -> list[str]:
    introspection = connection.introspection
    managed = set(introspection.django_table_names(only_existing=True, include_views=False))
    managed.add("django_migrations")
    return sorted(set(introspection.table_names(include_views=False)) - managed)


def clear_media(root: Path) -> int:
    """Empty the media directory without ever deleting the mount point or following links."""
    if len(root.resolve().parts) < 3:
        raise CommandError("MEDIA_ROOT looks unsafe; refusing to clear it.")
    if root.is_symlink() or not root.is_dir():
        raise CommandError("MEDIA_ROOT must be an existing real directory.")
    entries = list(root.iterdir())
    if any(entry.is_symlink() for entry in entries):
        raise CommandError("MEDIA_ROOT contains symbolic links; refusing to clear it.")
    for entry in entries:
        if entry.is_dir():
            for child in entry.rglob("*"):
                if child.is_symlink():
                    raise CommandError("MEDIA_ROOT contains symbolic links; refusing to clear it.")
    for entry in entries:
        shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
    return len(entries)


class Command(BaseCommand):
    help = (
        "DESTRUCTIVE: erase ALL data and media in the configured database and recreate the minimal site. "
        "Never part of normal startup or deployment. Take a backup first."
    )

    def add_arguments(self, parser):
        parser.add_argument("--confirm-reset", default="", help="Must equal the database name to proceed.")
        parser.add_argument(
            "--sample-events",
            action="store_true",
            help="After the reset, also add a few invented calendar activities to try out the calendar.",
        )

    def handle(self, *args, **options):
        # Guards run before any output or database access.
        if not settings.DEBUG and os.environ.get("ALLOW_DESTRUCTIVE_RESET") != "yes":
            raise CommandError("Refused: production-like settings. This reset is only allowed for local development.")
        name = database_name()
        if options["confirm_reset"] != name:
            raise CommandError(f"Refused: pass --confirm-reset={name} to confirm that all data in {name!r} is erased.")
        if not settings.INITIAL_ADMIN_EMAIL or not settings.INITIAL_ADMIN_PASSWORD:
            raise CommandError("INITIAL_ADMIN_EMAIL and INITIAL_ADMIN_PASSWORD must be set, or nobody could sign in.")

        problems = check_database()
        if problems:
            for problem in problems:
                self.stderr.write(f"[{problem.code}] {problem.message}")
            raise CommandError("Database preflight failed.")
        absent = seed.missing_assets()
        if absent:
            raise CommandError(f"Refused: seed assets are missing ({len(absent)}); nothing was changed.")

        try:
            with advisory_lock(STARTUP_LOCK, 60):
                connection.close()
                call_command("migrate", interactive=False, verbosity=0)
                unexpected = _unmanaged_tables()
                if unexpected:
                    raise CommandError(
                        f"Refused: the database contains tables this site does not manage ({len(unexpected)})."
                    )
                call_command("flush", interactive=False, verbosity=0)
                removed = clear_media(Path(settings.MEDIA_ROOT))
                bootstrap.ensure_base_content()
                seed.seed_sample_content()
                samples = seed.seed_sample_events() if options["sample_events"] else 0
                bootstrap.ensure_initial_admin()
                call_command("rebuild_references_index", verbosity=0)
        except LockNotAcquired as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            f"Reset complete: {removed} media entries removed; site content and initial administrator recreated."
        )
        if samples:
            self.stdout.write(f"{samples} invented calendar activities added (--sample-events).")
