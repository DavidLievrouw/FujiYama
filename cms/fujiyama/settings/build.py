"""Build-only settings for collectstatic: no real database, no secrets, no bootstrap."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "build-only-not-a-secret")
os.environ.setdefault("DB_PASSWORD", "build-only")

from .base import *  # noqa: E402, F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
