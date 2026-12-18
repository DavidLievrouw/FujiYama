# syntax=docker/dockerfile:1
# Targets: `cms` (Wagtail/gunicorn, also used by `jobs`) and `web` (nginx). Base images and uv are pinned; bump deliberately.

FROM python:3.13.12-slim-bookworm AS python-base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
# Apply the distribution's security fixes that are newer than the pinned base image (R60).
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

FROM python-base AS builder
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential pkg-config libmariadb-dev \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /usr/local/bin/uv
WORKDIR /app
COPY cms/pyproject.toml cms/uv.lock ./
RUN UV_COMPILE_BYTECODE=1 UV_PROJECT_ENVIRONMENT=/app/.venv uv sync --frozen --no-dev --no-install-project --python-preference only-system

FROM python-base AS cms
RUN apt-get update \
    && apt-get install -y --no-install-recommends libmariadb3 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app
ENV PATH=/app/.venv/bin:$PATH \
    DJANGO_SETTINGS_MODULE=fujiyama.settings.production \
    MEDIA_ROOT=/app/media \
    STATIC_ROOT=/app/staticfiles
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY cms/ /app/
# Build-only settings: no database, no secrets, no bootstrap or reset. The read-only root filesystem cannot write
# bytecode at runtime (PYTHONDONTWRITEBYTECODE), so the application's is compiled here (the venv's by uv, above).
RUN DJANGO_SETTINGS_MODULE=fujiyama.settings.build python manage.py collectstatic --noinput \
    && python -m compileall -q -j 0 -x '/\.venv/|/staticfiles/' /app \
    && mkdir -p /app/media \
    && chown 10001:10001 /app/media \
    && chmod -R a+rX /app
USER 10001:10001
ENTRYPOINT ["python", "/app/entrypoint.py"]
CMD ["serve"]

FROM matomo:5.14.3-apache AS matomo
# Same security upgrade as above (R60); the image is otherwise the vendor's.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
# Response headers and Apache worker cap (R59, R62), baked in so the image runs without bind mounts (Portainer stacks).
COPY docker/matomo-headers.conf /etc/apache2/conf-enabled/fuji-yama-headers.conf
COPY docker/matomo-mpm.conf /etc/apache2/conf-enabled/fuji-yama-mpm.conf

FROM nginx:1.31.10-alpine3.24-slim AS web
# Apply the distribution's security fixes that are newer than the pinned base image (R60).
RUN apk upgrade --no-cache
COPY --from=cms /app/staticfiles /srv/static
COPY docker/errors/ /srv/_errors/
COPY docker/nginx.conf.template /etc/nginx/nginx.conf.template
COPY docker/security-headers.conf docker/security-headers-admin.conf docker/proxy-cms.conf /etc/nginx/
COPY docker/web-entrypoint.sh /usr/local/bin/web-entrypoint.sh
# The script may have been checked out with CRLF.
# /media must be owned by the cms user: a new named volume copies the ownership of whichever image mounts it first.
RUN sed -i 's/\r$//' /usr/local/bin/web-entrypoint.sh \
    && chmod 755 /usr/local/bin/web-entrypoint.sh \
    && mkdir -p /media && chown 10001:10001 /media \
    && chmod -R a+rX /srv/static /srv/_errors /etc/nginx
USER nginx
EXPOSE 80
ENTRYPOINT ["/usr/local/bin/web-entrypoint.sh"]
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD wget -qO- http://127.0.0.1/_web_ok >/dev/null || exit 1
