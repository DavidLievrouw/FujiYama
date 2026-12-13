import pytest
from django.contrib.auth import get_user_model
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice

from core import bootstrap


@pytest.fixture
def home(db):
    return bootstrap.ensure_base_content()


@pytest.fixture
def admin_user(db):
    return get_user_model().objects.create_superuser(
        email="admin@example.test", password="correct horse battery", first_name="Ada", last_name="Admin"
    )


@pytest.fixture
def verified_admin_client(client, admin_user):
    """A client signed in as an administrator whose second factor is already verified."""
    device = TOTPDevice.objects.create(user=admin_user, name="default", confirmed=True)
    client.force_login(admin_user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    return client


@pytest.fixture
def editor_user(db):
    user = get_user_model().objects.create_user(
        email="editor@example.test",
        password="correct horse battery",
        first_name="Eli",
        last_name="Editor",
        is_staff=True,
    )
    user.groups.add(bootstrap.ensure_editor_group())
    return user
