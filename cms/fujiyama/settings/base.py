"""Settings shared by every environment. Everything environment specific comes from environment variables."""

import os
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name: str, default: str | None = None, *, required: bool = False) -> str:
    value = os.environ.get(name)
    if value is None or value == "":
        if required:
            raise ImproperlyConfigured(f"Environment variable {name} is required.")
        return default or ""
    return value


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    if value.strip().lower() in {"1", "true", "yes", "on"}:
        return True
    if value.strip().lower() in {"0", "false", "no", "off"}:
        return False
    raise ImproperlyConfigured(f"Environment variable {name} must be true or false.")


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)

SITE_URL = env("SITE_URL", "https://fuji-yama.dalion.eu").rstrip("/")
_site = urlparse(SITE_URL)
if _site.scheme not in {"http", "https"} or not _site.hostname:
    raise ImproperlyConfigured("SITE_URL must be an absolute http(s) URL.")
SITE_HOSTNAME = _site.hostname
SITE_PORT = _site.port or (443 if _site.scheme == "https" else 80)

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", SITE_HOSTNAME)
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", SITE_URL)

ADMIN_PATH = "beheer/"

INSTALLED_APPS = [
    # core comes first: its templates and hooks take precedence over those of the packages below.
    "core",
    "training",
    "club_calendar",
    "contact",
    "wagtail.contrib.redirects",
    "wagtail.contrib.routable_page",
    "wagtail.contrib.settings",
    "wagtail.sites",
    "core.apps.UsersConfig",  # wagtail.users with our user screens (core.users)
    "wagtail.snippets",
    "wagtail.images",
    "wagtail.documents",  # required by Wagtail's admin; its menu entry is hidden (core.wagtail_hooks)
    "wagtail.search",
    "wagtail.admin",
    "wagtail",
    "modelcluster",
    "taggit",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "wagtail_2fa",
    "axes",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "core.middleware.ForcePasswordChangeMiddleware",
    "core.middleware.AdminVerifyUserMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "axes.middleware.AxesMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
]

ROOT_URLCONF = "fujiyama.urls"
WSGI_APPLICATION = "fujiyama.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.site",
            ],
        },
    },
]

AUTH_USER_MODEL = "core.User"
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "nl-be"
# Our own wording for the few English words left in Wagtail's Dutch admin; it overrides the package catalogs.
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Europe/Brussels"
USE_I18N = True
USE_TZ = True
FORMAT_MODULE_PATH = ["fujiyama.formats"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
WAGTAIL_DATE_FORMAT = "%d/%m/%Y"
WAGTAIL_TIME_FORMAT = "%H:%M"
WAGTAIL_DATETIME_FORMAT = "%d/%m/%Y %H:%M"

STATIC_URL = "/static/"
STATIC_ROOT = Path(env("STATIC_ROOT", str(BASE_DIR / "staticfiles")))
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", str(BASE_DIR / "media")))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
}

DB_NAME = env("DB_NAME", "fujiyama")
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": DB_NAME,
        "USER": env("DB_USER", "fujiyama"),
        "PASSWORD": env("DB_PASSWORD", required=True),
        "HOST": env("DB_HOST", "mariadb"),
        "PORT": env("DB_PORT", "3306"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            "charset": "utf8mb4",
            "isolation_level": "read committed",
            "init_command": "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci",
        },
        "TEST": {
            "NAME": "fujiyama_test",
            "CHARSET": "utf8mb4",
            "COLLATION": "utf8mb4_unicode_ci",
        },
    }
}

SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)

# Security headers are set once, by nginx. Django must not add its own copies.
SECURE_CONTENT_TYPE_NOSNIFF = False
SECURE_REFERRER_POLICY = None
SECURE_CROSS_ORIGIN_OPENER_POLICY = None
SECURE_HSTS_SECONDS = 0
# Deliberate: nginx sends these headers (docker/security-headers.conf), verified in the R60 checklist (README).
SILENCED_SYSTEM_CHECKS = ["security.W002", "security.W004", "security.W006", "security.W022"]

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_HTTPONLY = True  # forms carry the token in a hidden field; no script reads the cookie (R60)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 12
CSRF_FAILURE_VIEW = "core.views.csrf_failure"

# Wagtail
WAGTAIL_SITE_NAME = "Fuji-Yama Karate Wachtebeke"
WAGTAILADMIN_BASE_URL = SITE_URL
WAGTAIL_ENABLE_UPDATE_CHECK = False
WAGTAIL_GRAVATAR_PROVIDER_URL = None
WAGTAIL_I18N_ENABLED = False
# Simplified admin (§6a): no moderation workflows (editors publish directly, R47) and no Wagtail release banner.
WAGTAIL_WORKFLOW_ENABLED = False
WAGTAIL_ENABLE_WHATS_NEW_BANNER = False
# One admin language and time zone: the account page then offers no language or time-zone picker (§6a).
WAGTAILADMIN_PERMITTED_LANGUAGES = [(LANGUAGE_CODE, "Nederlands")]
WAGTAIL_USER_TIME_ZONES = [TIME_ZONE]
WAGTAIL_USER_CUSTOM_FIELDS = []
WAGTAILADMIN_USER_LOGIN_FORM = "core.forms.LoginForm"
WAGTAILSEARCH_BACKENDS = {"default": {"BACKEND": "wagtail.search.backends.database"}}
# Photos (R21): JPEG, PNG or WebP, at most 5 MiB and 4000 px on the longest side (the form checks the side).
WAGTAILIMAGES_MAX_UPLOAD_SIZE = 5 * 1024 * 1024
WAGTAILIMAGES_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
WAGTAILIMAGES_IMAGE_FORM_BASE = "core.forms.ClubImageForm"

# Two-factor authentication: required for administrators, optional for editors (who lack wagtailadmin.enable_2fa).
WAGTAIL_2FA_REQUIRED = True
WAGTAIL_2FA_OTP_TOTP_NAME = "Fuji-Yama Karate Wachtebeke"

# Password-login lockout: five failures block the IP/e-mail combination for 15 minutes (R39).
AXES_ENABLED = True
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["ip_address", "username"]]
AXES_RESET_ON_SUCCESS = True
AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False
AXES_USE_ATTEMPT_EXPIRATION = False
AXES_ONLY_ADMIN_SITE = False
AXES_ENABLE_ADMIN = False
AXES_USERNAME_FORM_FIELD = "username"
AXES_USERNAME_CALLABLE = "core.axes.canonical_username"
AXES_HANDLER = "core.axes.FujiYamaAxesHandler"
AXES_DISABLE_ACCESS_LOG = True
AXES_ENABLE_ACCESS_FAILURE_LOG = False
AXES_HTTP_RESPONSE_CODE = 429
AXES_LOCKOUT_TEMPLATE = "errors/429_login.html"
AXES_VERBOSE = False
AXES_IPWARE_META_PRECEDENCE_ORDER = ("HTTP_X_REAL_IP",)

# Mail is only used when SMTP is configured (SMTP_HOST); without it, nothing is sent and the site says so.
SMTP_HOST = env("SMTP_HOST")
SMTP_ENABLED = bool(SMTP_HOST)
if SMTP_ENABLED:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = SMTP_HOST
    EMAIL_PORT = int(env("SMTP_PORT", "587"))
    EMAIL_HOST_USER = env("SMTP_USER")
    EMAIL_HOST_PASSWORD = env("SMTP_PASSWORD")
    EMAIL_USE_TLS = env_bool("SMTP_USE_TLS", True)
    EMAIL_USE_SSL = env_bool("SMTP_USE_SSL", False)
    EMAIL_TIMEOUT = 10
    DEFAULT_FROM_EMAIL = env("SMTP_FROM_EMAIL", required=True)
    if EMAIL_USE_TLS and EMAIL_USE_SSL:
        raise ImproperlyConfigured("SMTP_USE_TLS and SMTP_USE_SSL cannot both be true.")
else:
    EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
WAGTAIL_PASSWORD_RESET_ENABLED = SMTP_ENABLED

# Contact form spam check (R61): the ALTCHA proof of work is signed with this key. There is no default on purpose.
ALTCHA_HMAC_KEY = env("ALTCHA_HMAC_KEY", required=True)
if len(ALTCHA_HMAC_KEY) < 32:
    raise ImproperlyConfigured("ALTCHA_HMAC_KEY must be at least 32 characters long.")
# PBKDF2 iterations per attempt; the browser needs about 256 attempts on average (about one second on a phone).
ALTCHA_COST = int(env("ALTCHA_COST", "10000"))

# Visit statistics (R59): the origin of the self-hosted Matomo and the id of its site. Unset URL = no tracker at all.
MATOMO_URL = env("MATOMO_URL").rstrip("/")
MATOMO_SITE_ID = env("MATOMO_SITE_ID", "1")
if MATOMO_URL:
    # The origin also goes into the public CSP, so only a plain scheme, host name and optional port are accepted.
    if not re.fullmatch(r"https?://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:[0-9]{1,5})?", MATOMO_URL):
        raise ImproperlyConfigured(
            "MATOMO_URL must be an http(s) origin without a path, for example https://stats.example.org."
        )
    if not (MATOMO_SITE_ID.isascii() and MATOMO_SITE_ID.isdigit() and int(MATOMO_SITE_ID) > 0):
        raise ImproperlyConfigured("MATOMO_SITE_ID must be a positive whole number.")

INITIAL_ADMIN_EMAIL = env("INITIAL_ADMIN_EMAIL")
INITIAL_ADMIN_PASSWORD = env("INITIAL_ADMIN_PASSWORD")

HEALTHCHECK_BIND = "127.0.0.1:8000"


class _DropAxesNoise:
    """Axes logs e-mail addresses and IPs below ERROR level; those records are dropped (privacy)."""

    def filter(self, record):
        return record.levelno >= 40


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"drop_axes_noise": {"()": _DropAxesNoise}},
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "axes": {"handlers": ["console"], "level": "ERROR", "filters": ["drop_axes_noise"], "propagate": False},
        "django.db.backends": {"level": "WARNING"},
    },
}
