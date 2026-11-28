# Fuji-Yama Karate Wachtebeke: website mock-up

Static, mobile-first mock-up of a redesigned club site. Plain HTML, CSS and a little vanilla JavaScript. There is no
build step and no dependencies. Planning and decisions: [`../PLAN.md`](../PLAN.md).

## Preview

Open `index.html` in a browser (double-click), or serve the folder over HTTP:

```powershell
cd mockup
python -m http.server 8099      # or: npx http-server . -p 8099
```

Then browse to <http://localhost:8099>. Check the layout at 390 px (phone) and 1440 px (desktop) with the browser
dev tools.

## Structure

| Path | Content |
|------|---------|
| `index.html`, `training.html`, `kalender.html`, `over-ons.html`, `contact.html` | The five pages (Dutch, nl-BE) |
| `css/style.css` | All styling: design tokens in `:root`, dark theme, red accent |
| `js/main.js` | Mobile menu and the (mock) contact form validation |
| `assets/` | Logo, photos, icons, `og-image.jpg` |
| `assets/fonts/` | Self-hosted Inter (SIL OFL, licence included) |
| `favicon.ico`, `site.webmanifest` | Favicon and web manifest |

Header and footer are repeated in every page: when you change the menu, contact details or footer, update all five
files.

## Mock-up limitations

- The contact form sends nothing; it only validates and shows a "thanks" message. A real form needs a backend or a
  form service.
- The Kalender events and the FAQ answers are sample content. The club history text is still to be written.
- No external requests: fonts, images and scripts are all local. Only the map and Facebook links go to other sites.

## Docker

The repository root contains a `Dockerfile` (nginx, port 80), `docker-compose.yml` and `docker/` (nginx config and the
start-up script). TLS is not handled by the container: nginx-proxy-manager terminates it.

### Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `SITE_URL` | `https://fuji-yama.dalion.eu` | Public base URL, filled into `og:image`, `og:url` and `<link rel="canonical">` when the container starts. No trailing slash needed. |
| `PROXY_NETWORK` | `proxy` | (compose only) Name of the existing Docker network shared with nginx-proxy-manager. |

The pages contain the placeholder `__SITE_URL__`; the start-up script replaces it, so one image works for any host name.
When you open the files directly (without Docker) the social-image and canonical URLs are not resolved, which does not
affect the page itself.

### Build and run

```powershell
# plain Docker
docker build -t fuji-yama-web:latest .
docker run -d --name fuji-yama-web -p 8080:80 -e SITE_URL=https://fuji-yama.dalion.eu fuji-yama-web:latest
# browse to http://localhost:8080  (health check: /healthz)

# or with compose (needs the external proxy network, see below)
$env:SITE_URL = "https://fuji-yama.dalion.eu"   # optional, this is the default
docker compose up -d --build
```

For a quick local test with compose, create the network once (`docker network create proxy`) or point `PROXY_NETWORK` to
an existing one, and add `ports: ["8080:80"]` temporarily (the compose file publishes no port).

### Security hardening

- **Image:** pinned to `nginx:1.31.10-alpine3.24` (bump deliberately, rebuild regularly for Alpine/nginx fixes).
- **nginx:** runs as the unprivileged `nginx` user (uid 101); `server_tokens off`; only GET/HEAD allowed; hidden and
  backup files return 404; small header/body limits, short timeouts, per-IP connection and rate limits; real client IP
  taken from `X-Forwarded-For` for private proxy networks only.
- **Headers** (`docker/security-headers.conf`): strict Content-Security-Policy (everything `'self'`, no inline
  scripts/styles, no framing), HSTS, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`,
  `Permissions-Policy`, COOP/CORP. Adding third-party scripts, fonts or embeds later requires relaxing the CSP there.
- **Compose:** read-only root filesystem (tmpfs for `/tmp` and the web root), `no-new-privileges`, all capabilities
  dropped, PID and memory limits, no published port.
- **Proxy:** in nginx-proxy-manager, enable "Force SSL" and "HTTP/2"; the container already sends HSTS.

### nginx-proxy-manager

Add a proxy host for `fuji-yama.dalion.eu`: scheme `http`, forward host `fuji-yama-web`, port `80`, enable
"Force SSL" and a Let's Encrypt certificate. The NPM container must be on the same Docker network as this service.

## Publishing

1. Replace the sample content (Kalender, FAQ, club history) and check the trainingsuren and contact details.
2. Wire up the contact form (backend or form service) and keep the hidden honeypot field.
3. Build and deploy the container as described above (or upload the contents of `mockup/` to any static host and replace
   `__SITE_URL__` yourself).
4. Serve over HTTPS.

## Quality checks

Lighthouse (mobile): accessibility 100, best practices 100, SEO 100 and performance 99–100 on all pages. Run it from Edge or Chrome dev tools, or `npx lighthouse <url>`.
