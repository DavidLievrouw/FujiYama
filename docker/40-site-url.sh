#!/bin/sh
# Copies the static site to the web root and fills in the public site URL (SITE_URL).
set -eu

SITE_URL="${SITE_URL:-https://fuji-yama.dalion.eu}"
SITE_URL="${SITE_URL%/}"

case "$SITE_URL" in
  http://* | https://*) ;;
  *) echo "SITE_URL must start with http:// or https:// (got '$SITE_URL')" >&2; exit 1 ;;
esac

case "$SITE_URL" in
  *[!A-Za-z0-9:/._-]*) echo "SITE_URL contains invalid characters" >&2; exit 1 ;;
esac

rm -rf /usr/share/nginx/html/*
cp -R /site/. /usr/share/nginx/html/
find /usr/share/nginx/html -name '*.html' -exec sed -i "s|__SITE_URL__|$SITE_URL|g" {} +

echo "Site configured for $SITE_URL"
