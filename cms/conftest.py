import pytest
from django.contrib.auth import get_user_model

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
