"""Break-glass: restore access to an account when no 2FA-verified administrator can do it in the admin.

Run inside the cms container: docker exec -it fuji-yama-cms python manage.py restore_access <e-mail>"""

from getpass import getpass

from axes.utils import reset as axes_reset
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_otp import devices_for_user


class Command(BaseCommand):
    help = (
        "Restore access to an account: set a temporary password (changed at the next sign-in), reactivate it, remove "
        "its two-factor devices and lift a login block."
    )

    def add_arguments(self, parser):
        parser.add_argument("email", help="E-mail address of the account.")
        parser.add_argument(
            "--keep-password",
            action="store_true",
            help="Keep the current password (lost authenticator only).",
        )

    def handle(self, *args, email, keep_password, **options):
        User = get_user_model()
        try:
            user = User.objects.get_by_natural_key(email)
        except User.DoesNotExist:
            raise CommandError(f"No account with the e-mail address {email.strip()}.") from None
        password = None if keep_password else self._ask_password(user)
        with transaction.atomic():
            if password is not None:
                user.set_password(password)
                user.must_change_password = True
            user.is_active = True
            user.save()
            devices = list(devices_for_user(user, confirmed=None))
            for device in devices:
                device.delete()
        unlocked = axes_reset(username=user.email)
        role = "administrator" if user.is_superuser else "editor"
        self.stdout.write(
            f"Access restored for {user.email} ({role}): password {'kept' if password is None else 'reset'}, "
            f"{len(devices)} two-factor device(s) removed, {unlocked} login block(s) lifted."
        )
        if user.is_superuser:
            self.stdout.write("Sign in and set up two-factor authentication again; it is required for administrators.")

    def _ask_password(self, user) -> str:
        password = getpass("New temporary password: ")
        if password != getpass("Repeat the password: "):
            raise CommandError("The passwords do not match; nothing was changed.")
        try:
            validate_password(password, user)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages) + " Nothing was changed.") from None
        return password
