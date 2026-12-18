"""Settings for the test suite: real MariaDB, test database `fujiyama_test` (never `fujiyama`)."""

import os
from pathlib import Path


def _load_local_env() -> None:
    """Developer convenience: read the git-ignored .env.local from the repository root (no overrides)."""
    path = Path(__file__).resolve().parents[3] / ".env.local"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"'))


_load_local_env()
os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")
os.environ["DB_PASSWORD"] = os.environ.get("FUJIYAMA_DB_PASSWORD", "")
os.environ["DB_HOST"] = os.environ.get("TEST_DB_HOST", "127.0.0.1")
os.environ["DJANGO_DEBUG"] = "false"
os.environ["SITE_URL"] = "http://testserver"
os.environ["ALLOWED_HOSTS"] = "testserver,localhost"
os.environ["CSRF_TRUSTED_ORIGINS"] = "http://testserver"
os.environ.pop("SMTP_HOST", None)
os.environ.pop("MATOMO_URL", None)
os.environ["ALTCHA_HMAC_KEY"] = "test-only-altcha-key-not-a-secret-0123456789"
os.environ["ALTCHA_COST"] = "10"

from .base import *  # noqa: E402, F403

SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
MEDIA_ROOT = Path(os.environ.get("TEST_MEDIA_ROOT", str(BASE_DIR / ".test-media")))  # noqa: F405
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
INITIAL_ADMIN_EMAIL = ""
INITIAL_ADMIN_PASSWORD = ""
