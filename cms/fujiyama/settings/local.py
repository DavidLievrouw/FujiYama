"""Explicit localhost configuration (plain HTTP behind the local nginx). Never used in production."""

from .production import *  # noqa: F403

SECURE_SSL_REDIRECT = False
SECURE_PROXY_SSL_HEADER = None
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
