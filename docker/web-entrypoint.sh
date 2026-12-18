#!/bin/sh
# Entrypoint of the `web` image. The root file system is read-only, so the nginx configuration is generated
# under /tmp. Replaces the official image's /docker-entrypoint.sh (and its templating step).
set -eu

OUT=/tmp/nginx
mkdir -p "$OUT/body" "$OUT/proxy" "$OUT/fastcgi" "$OUT/uwsgi" "$OUT/scgi"
: > "$OUT/real-ip.conf"
: > "$OUT/trusted-peers.conf"

if [ -n "${TRUSTED_PROXY:-}" ]; then
  case "$TRUSTED_PROXY" in
    */* | *[!A-Za-z0-9._-]*)
      echo "web: TRUSTED_PROXY must be one host name or address, not a range or list." >&2
      exit 1
      ;;
  esac
  addresses=$(getent ahostsv4 "$TRUSTED_PROXY" | awk '{print $1}' | sort -u)
  if [ -z "$addresses" ]; then
    echo "web: TRUSTED_PROXY cannot be resolved." >&2
    exit 1
  fi
  for address in $addresses; do
    case "$address" in
      0.0.0.0 | 127.* | 255.*)
        echo "web: TRUSTED_PROXY resolves to an unsafe address." >&2
        exit 1
        ;;
    esac
    echo "set_real_ip_from $address;" >> "$OUT/real-ip.conf"
    echo "$address 1;" >> "$OUT/trusted-peers.conf"
  done
  {
    echo "real_ip_header X-Forwarded-For;"
    echo "real_ip_recursive on;"
  } >> "$OUT/real-ip.conf"
fi

RESOLVER=$(awk '/^nameserver/ {print $2; exit}' /etc/resolv.conf)
if [ -z "$RESOLVER" ]; then
  echo "web: no DNS resolver configured." >&2
  exit 1
fi
export RESOLVER

# Public Content-Security-Policy (R16, R59): fixed, plus the origin of the club's own Matomo when MATOMO_URL is set.
# The value ends up in a header, so only a plain origin is accepted.
STATS=""
if [ -n "${MATOMO_URL:-}" ]; then
  MATOMO_ORIGIN=${MATOMO_URL%/}
  if ! printf '%s' "$MATOMO_ORIGIN" | grep -Eq '^https?://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:[0-9]{1,5})?$'; then
    echo "web: MATOMO_URL must be an http(s) origin without a path." >&2
    exit 1
  fi
  STATS=" $MATOMO_ORIGIN"
fi
echo "add_header Content-Security-Policy \"default-src 'none'; script-src 'self'$STATS; style-src 'self'; img-src 'self' data:$STATS; font-src 'self'; manifest-src 'self'; connect-src 'self'$STATS; form-action 'self'; base-uri 'none'; frame-ancestors 'none'\" always;" > "$OUT/csp-public.conf"

envsubst '${RESOLVER}' < /etc/nginx/nginx.conf.template > "$OUT/nginx.conf"
nginx -t -c "$OUT/nginx.conf"
exec nginx -c "$OUT/nginx.conf" -g 'daemon off;'
