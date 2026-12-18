# Fuji-Yama Karate Wachtebeke

Website of the karate club Fuji-Yama Karate Wachtebeke (Wagtail/Django, MariaDB, nginx, Docker). The UI is Dutch; code,
docs and commits are English. Product spec: [`PLAN-2.md`](PLAN-2.md). Conventions: [`AGENTS.md`](AGENTS.md).
The approved phase 1 mock-up is in `mockup/` (tag `phase-1-mockup`).

Status: milestones M1–M6 of PLAN-2 (CMS with pages, training schedule, calendar, contact form, hardening and the
editor guide). M7 (security review and statistics), M8 (efficiency and performance) and M9 (go-live preparation) follow.

## Layout

| Path | Contents |
| --- | --- |
| `cms/` | Django/Wagtail project (`fujiyama/`, `core/`, `training/`, `club_calendar/`, `contact/`), `pyproject.toml`, `uv.lock` |
| `docker/` | nginx configuration template, security headers, web entrypoint |
| `Dockerfile` | targets `cms` (gunicorn; also runs `jobs`) and `web` (nginx) |
| `docker-compose.yml` | production (needs `.env`; no published port) |
| `docker-compose.local.yml` | local development (needs `.env.local`; Mailpit included) |

## Local database (one time)

Local development uses the existing MariaDB container `mariadb` (network `mariadb_default`). Run this as the MariaDB
administrator and replace the placeholder; put the same password in `.env.local` as `FUJIYAMA_DB_PASSWORD` and
`DB_PASSWORD`. Never commit the password.

```sql
CREATE DATABASE fujiyama CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE fujiyama_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'fujiyama'@'%' IDENTIFIED BY '<choose-a-password>';
GRANT ALL PRIVILEGES ON fujiyama.* TO 'fujiyama'@'%';
GRANT ALL PRIVILEGES ON fujiyama_test.* TO 'fujiyama'@'%';
```

Copy `.env.local.example` to `.env.local` and fill in the placeholders (git-ignored).

## Run locally

```powershell
docker compose --env-file .env.local -f docker-compose.local.yml up --build
```

- Site: <http://localhost:8080>, admin: <http://localhost:8080/beheer/>, mail catcher (Mailpit): <http://localhost:8025>
- On first start the `cms` container migrates the database, creates the base content and the initial administrator
  (`INITIAL_ADMIN_EMAIL`/`INITIAL_ADMIN_PASSWORD` from `.env.local`; a password change is forced at first login).
- Stop: `docker compose --env-file .env.local -f docker-compose.local.yml down` (add `-v` to delete the media volume).
- Fill the site with the initial content (club facts, page texts, trainers, FAQ, seed images, the baseline training
  hours starting on the seeding day and the Christmas break 19/12–02/01 that has not ended yet, with the juniors restarting on 09/01,
  and the club's real calendar activities). This is a **full
  reset** of all site application data, including accounts and messages, so use it on a fresh or disposable database:
  `docker exec fuji-yama-local-cms python manage.py seed_content --confirm-reset=fujiyama`. In production it also needs
  `ALLOW_DESTRUCTIVE_RESET=yes` for that single run; stop the site services and take a backup first.

### Contact form and e-mail

- Messages are always stored and visible under *Berichten* in the admin. They are deleted after 12 months
  (*Instellingen > Technisch*, administrators only).
- E-mail notifications to the club address (*Instellingen > Contactgegevens*) are sent by the `jobs` container within
  about a minute, and only when `SMTP_HOST` is set (`SMTP_*` variables, see `.env.local.example`; locally Mailpit
  catches them). Messages received while SMTP was off are never mailed afterwards. Failed notifications are retried
  automatically (four attempts, five minutes apart); an administrator can retry a failed one from the message.
- Rate limit: nginx counts contact POSTs per client address (5 per minute, burst 5) and only reports the verdict to the
  application (`X-Limit-Req-Status`), which shows a 429 page that keeps the visitor's message. Bodies above 128 KiB get a 413.
- Spam check (R61): a self-hosted [ALTCHA](https://altcha.org) proof of work, solved invisibly in the visitor's browser
  while they type; no external service. The widget (npm `altcha` 3.9.0, MIT, vendored in `cms/static/vendor/altcha/`
  with its license) and the `altcha` Python package (`uv.lock`) are pinned. Each challenge is signed with
  `ALTCHA_HMAC_KEY` (at least 32 random characters, required; keep it secret and different from `DJANGO_SECRET_KEY`),
  bound to one form and valid for 20 minutes; single use comes from the form's submission key (R48). `ALTCHA_COST`
  (default 10000 PBKDF2 iterations per attempt, about 0.2 s on a desktop, about 1 s on a phone) sets the work; raise it
  if spam gets through. Rotating the key only invalidates forms that are open at that moment. Without JavaScript the
  form is hidden and a notice shows the club's e-mail address and phone numbers. `/contact/uitdaging/` is stateless
  (no database) and not rate limited.

### Visit statistics (Matomo, R59)

The owner-approved exception to "no third-party analytics": a self-hosted, cookieless [Matomo](https://matomo.org)
(`matomo:5.14.3-apache`, pinned) on its own host name, with its own database and user `matomo`. Nothing is measured, and
no script is loaded, unless `MATOMO_URL` is set. The public pages then load one external script (`js/stats.js`, which
loads `matomo.js` from `MATOMO_URL`) and the public CSP gains exactly that origin (`script-src`, `img-src`,
`connect-src`), generated by `docker/web-entrypoint.sh`; `MATOMO_URL` must be a bare `http(s)://host[:port]` or the
`web` and `cms` containers refuse to start. No cookies, no banner (the tracker calls `disableCookies`, and Matomo is set
to force cookieless tracking), the browser's Do Not Track is honoured, the page address is sent without query string
and hash, and the visitor's IP address is masked by two bytes before it is stored. There is no tracker for signed-in
users, in the admin or on error pages. The privacy text of the contact page gets a default sentence about it (only
the seeded text; the editor can change it).

**Local** (optional; needs `MATOMO_DB_PASSWORD`, `MATOMO_URL=http://localhost:8081` and `MATOMO_SITE_ID=1` in `.env.local`):

```sql
CREATE DATABASE matomo CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
CREATE USER 'matomo'@'%' IDENTIFIED BY '<choose-a-password>';
GRANT ALL PRIVILEGES ON matomo.* TO 'matomo'@'%';
```

```powershell
docker compose --env-file .env.local -f docker-compose.local.yml --profile stats up --build -d
```

Matomo runs on <http://localhost:8081> (the `matomo-archiver` container runs `core:archive` every hour; browser-triggered
archiving is off). **Production** has the same two services without a profile (`MATOMO_DB_PASSWORD` and `MATOMO_URL`,
`https://stats.<site host>`, are required in `.env`; nginx-proxy-manager forwards that host to `fuji-yama-matomo:80`).

**First-time setup** (once per environment; the wizard is at `MATOMO_URL`):

1. Walk through the installation wizard. The database values are prefilled from the environment. Create the first
   super user (use a personal address and a strong password), and add one site with the website URL
   (`https://fuji-yama.dalion.eu`; at go-live add `https://www.fuji-yama-karate.be` as second URL of the same site),
   time zone Europe/Brussels, currency EUR.
2. `docker exec -u www-data <matomo> php console core:update --yes` (creates the tracking columns the wizard leaves out;
   tracking returns HTTP 400 until this ran).
3. Lock the installation down:
   `docker exec -u www-data <matomo> php console config:delete "General.installation_in_progress"` if it is still set,
   then `config:set` for `General.enable_installer=0`, `General.enable_auto_update=0`,
   `General.enable_internet_features=0`, `General.enable_marketplace=0`,
   `General.enable_browser_archiving_triggering=0`, `General.browser_archiving_disabled_enforce=1`. In production also
   `General.force_ssl=1`, `General.assume_secure_protocol=1`, `General.proxy_client_headers[]=HTTP_X_FORWARDED_FOR`
   and `General.proxy_ips[]=<TRUSTED_PROXY address>` so Matomo sees the visitor's address, not the proxy's.
4. In Matomo, *Administration > Privacy > Anonymize data*: mask 2 bytes (also for enrichment), force cookieless tracking;
   delete raw visit logs after 180 days (*Regularly delete old raw data*); Do Not Track support on (default). In
   *System > General settings* require two-factor authentication for all users.
5. Only administrators get a Matomo account. Editors have none. The admin menu shows a *Statistieken* link to
   `MATOMO_URL` for administrators only.

The Matomo container is the one documented hardening exception: it runs Apache and the vendor entrypoint, which
needs `CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `SETUID`, `SETGID`, `NET_BIND_SERVICE` and `KILL` and a writable root file
system (everything else dropped, `no-new-privileges`, memory and PID limits, no published port in production, the
local one only on 127.0.0.1:8081). The official image declares `/var/www/html` as a volume: Matomo's code therefore
lives in an anonymous volume that survives `up --force-recreate`. After bumping the image tag, renew it deliberately
(`docker compose rm -sfv matomo matomo-archiver`, then `up -d`) and run `php console core:update --yes`. Only `config`
is a named volume (`fuji-yama_matomo_config`).

Backup and restore: include the database `matomo` and the volume `fuji-yama_matomo_config` in the host backup (same
procedure as below). The `seed_content` reset never touches Matomo (not its database, not its volume). Measured on
the local stack after use: Matomo about 280 MiB (limit 512), archiver about 50 MiB (limit 256), `web` 4 MiB.

## Checks (no CI; all run locally, all exit non-zero on failure)

Run from `cms/` with [uv](https://docs.astral.sh/uv/). Tests need the local MariaDB with the `fujiyama_test` database
and the `.env.local` password.

```powershell
cd cms
uv sync                                   # install (frozen by uv.lock)
uv run ruff check .                       # lint
uv run ruff format --check .              # format check
uv run python manage.py makemigrations --check --dry-run --settings=fujiyama.settings.test
uv run pytest                             # tests (MariaDB, no SQLite substitute)
uv run playwright install chromium        # once, for browser checks at 390 px and 1440 px
uv run python manage.py compile_admin_messages --settings=fujiyama.settings.test  # after editing cms/locale/*.po
```

The project catalog `cms/locale/nl/LC_MESSAGES/django.po` overrides Wagtail's and Django's own Dutch wording in the
admin. Commit the compiled `.mo` with it (a test checks they match) and re-check the list at every Wagtail upgrade.

Lighthouse (manual, no Node dependency in the image; uses Playwright's Chromium, with the local stack running):

```powershell
$env:CHROME_PATH = (Get-ChildItem "$env:LOCALAPPDATA\ms-playwright" -Recurse -Filter chrome.exe | Select-Object -First 1).FullName
npx --yes lighthouse http://localhost:8080/ --chrome-flags="--headless --no-sandbox" --view            # mobile
npx --yes lighthouse http://localhost:8080/ --chrome-flags="--headless --no-sandbox" --preset=desktop --view
```

Targets (mobile): accessibility, best practices and SEO 100, performance at least 95, on all five pages. A run that
ends with `NO_NAVSTART` is a Lighthouse hiccup: run it again.

Image builds (from the repository root):

```powershell
docker build --target cms -t fuji-yama-cms:latest .
docker build --target web -t fuji-yama-web:latest .
```

Mock-up preview: `cd mockup; python -m http.server 8099`.

## Production (owner-run; the agent never deploys)

Prerequisites: database and user `fujiyama` in the shared MariaDB (same SQL as above with a strong password), and a
`.env` next to `docker-compose.yml` with at least `FUJIYAMA_DB_PASSWORD`, `DJANGO_SECRET_KEY`, `ALTCHA_HMAC_KEY`, `TRUSTED_PROXY`,
`INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD`, `MATOMO_DB_PASSWORD` and `MATOMO_URL` (see `.env.local.example`), plus the
database and user `matomo` and the host name `stats.<site host>` for [Matomo](#visit-statistics-matomo-r59).

- `TRUSTED_PROXY` is the single host name or address of nginx-proxy-manager on the `proxy` network (no ranges). Find it
  with `docker inspect <npm-container> --format '{{json .NetworkSettings.Networks}}'`. Only that peer's
  `X-Forwarded-For` is believed; without it the real client IP is not known (login lockout and rate limits).
- Preflight: the `cms` container refuses to start when the database is unsuitable (version, charset, collation,
  privileges) and prints an English reason; nothing is migrated in that case.
- Take a database and media backup before deploying a version with migrations (the host backup script is the owner's).
- Start: `docker compose up -d --build`. nginx-proxy-manager forwards the proxy host to `fuji-yama-web:80`.

Cutover from the mock-up: replace the `fuji-yama-web` container by this stack under the same name and proxy host.
Rollback to the mock-up: `git checkout phase-1-mockup`, `docker build -t fuji-yama-web:latest .`, and start the old
container again. Rollback of a CMS version with migrations: stop the stack, restore the backup taken before the
deployment (below), and start the previous image version (`VERSION=<previous> docker compose up -d`).

Production-only checks that are not verifiable locally: real client IP behind nginx-proxy-manager, the production
MariaDB version and capabilities, and `TRUSTED_PROXY`.

### Backup and restore

The owner's host script makes the backups (PLAN-2.md, R7); this section says what it must contain and how to restore.
Back up both parts together, at least before every deployment with migrations and before a `seed_content` reset:

- the database `fujiyama` (consistent dump with `--single-transaction`);
- the media volume `fuji-yama_media` (uploaded photos and their renditions).

Also the `matomo` database and the volume `fuji-yama_matomo_config` (same commands with `--databases matomo` and
that volume). Replace `<mariadb>` by the name of the shared MariaDB
container and supply the MariaDB administrator password through `MYSQL_PWD` from the script's own secret store (not
typed into logged command lines). The dump is written inside the container and copied out, so no shell re-encodes it.

```powershell
# Backup
docker exec -e MYSQL_PWD=$dbRootPassword <mariadb> mariadb-dump -u root --single-transaction `
  --default-character-set=utf8mb4 --databases fujiyama --result-file=/tmp/fujiyama.sql
docker cp <mariadb>:/tmp/fujiyama.sql ./fujiyama.sql
docker exec <mariadb> rm /tmp/fujiyama.sql
docker run --rm --user 0 --entrypoint tar -v fuji-yama_media:/media:ro -v "${PWD}:/backup" `
  fuji-yama-cms:latest czf /backup/media.tgz -C /media .

# Restore (replaces all site data with the backup)
docker compose stop web cms jobs
docker exec -e MYSQL_PWD=$dbRootPassword <mariadb> mariadb -u root -e "DROP DATABASE fujiyama"
docker cp ./fujiyama.sql <mariadb>:/tmp/fujiyama.sql
docker exec -e MYSQL_PWD=$dbRootPassword <mariadb> sh -c "mariadb -u root < /tmp/fujiyama.sql"
docker exec <mariadb> rm /tmp/fujiyama.sql
docker run --rm --user 0 --entrypoint sh -v fuji-yama_media:/media -v "${PWD}:/backup:ro" fuji-yama-cms:latest `
  -c "find /media -mindepth 1 -delete && tar xzf /backup/media.tgz -C /media"
docker compose start web cms jobs
```

The dump recreates the database with its `utf8mb4_unicode_ci` collation; the user `fujiyama` keeps its grants. The tar
archive keeps the file owner (UID 10001), which the `cms` container needs to write media. Restore a database dump and
the media archive from the same moment. This procedure was tested on the local stack (`mariadb`,
`fuji-yama-local_media`, `fuji-yama-cms:local`).

### Break-glass: lost administrator access

Normally a 2FA-verified administrator helps another user in the admin (unlock, remove a lost authenticator). When no
administrator can sign in (forgotten password, lost phone, blocked after wrong passwords), run on the host:

```powershell
docker exec -it fuji-yama-cms python manage.py restore_access <e-mail>                  # new temporary password
docker exec -it fuji-yama-cms python manage.py restore_access <e-mail> --keep-password  # lost phone only
```

The command asks for a temporary password twice (not shown, checked against the password rules), reactivates the
account, removes all its authenticator devices and lifts a login block. The user must choose a new password at the
next sign-in, and an administrator must then set up two-factor authentication again. The command prints only counts,
never the password. Keep at least two administrators so this is rarely needed.
