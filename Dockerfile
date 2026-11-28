FROM nginx:1.31.10-alpine3.24

COPY mockup/ /site/
RUN rm -f /site/README.md
COPY docker/nginx.conf /etc/nginx/nginx.conf
COPY docker/default.conf /etc/nginx/conf.d/default.conf
COPY docker/security-headers.conf /etc/nginx/security-headers.conf
COPY docker/40-site-url.sh /docker-entrypoint.d/40-site-url.sh
# Normalise line endings in case the script was checked out with CRLF. The web root must be writable by the
# unprivileged user because the start-up script fills in SITE_URL there.
RUN sed -i 's/\r$//' /docker-entrypoint.d/40-site-url.sh \
    && chmod +x /docker-entrypoint.d/40-site-url.sh \
    && chown -R nginx:nginx /usr/share/nginx/html /etc/nginx/conf.d

ENV SITE_URL=https://fuji-yama.dalion.eu

USER nginx
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD wget -qO- http://127.0.0.1/healthz >/dev/null || exit 1
