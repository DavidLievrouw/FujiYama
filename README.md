# Fuji-Yama Karate Wachtebeke

Website of the karate club Fuji-Yama Karate Wachtebeke (Wagtail/Django, MariaDB, nginx, Docker). The UI is Dutch; code,
docs and commits are English. Product spec: [`PLAN-2.md`](PLAN-2.md). Conventions: [`AGENTS.md`](AGENTS.md).
The approved phase 1 mock-up is in `mockup/` (tag `phase-1-mockup`).

Status: milestone M1 (skeleton) of PLAN-2. The home page is a minimal placeholder; content comes in M2 onwards.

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
  `ALLOW_DESTRUCTIVE_RESET=yes` for that single run; stop the site services and take a backup first. Add
  `--sample-events` to the same reset to also create a few invented calendar activities for testing (delete them by hand).

### Contact form and e-mail

- Messages are always stored and visible under *Berichten* in the admin. They are deleted after 12 months
  (*Instellingen > Technisch*, administrators only).
- E-mail notifications to the club address (*Instellingen > Contactgegevens*) are sent by the `jobs` container within
  about a minute, and only when `SMTP_HOST` is set (`SMTP_*` variables, see `.env.local.example`; locally Mailpit
  catches them). Messages received while SMTP was off are never mailed afterwards. Failed notifications are retried
  automatically (four attempts, five minutes apart); an administrator can retry a failed one from the message.
- Rate limit: nginx counts contact POSTs per client address (5 per minute, burst 5) and only reports the verdict to the
  application (`X-Limit-Req-Status`), which shows a 429 page that keeps the visitor's message. Bodies above 128 KiB get a 413.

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
```

Image builds (from the repository root):

```powershell
docker build --target cms -t fuji-yama-cms:latest .
docker build --target web -t fuji-yama-web:latest .
```

Mock-up preview: `cd mockup; python -m http.server 8099`.

## Production (owner-run; the agent never deploys)

Prerequisites: database and user `fujiyama` in the shared MariaDB (same SQL as above with a strong password), and a
`.env` next to `docker-compose.yml` with at least `FUJIYAMA_DB_PASSWORD`, `DJANGO_SECRET_KEY`, `TRUSTED_PROXY`,
`INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD` (see `.env.local.example`).

- `TRUSTED_PROXY` is the single host name or address of nginx-proxy-manager on the `proxy` network (no ranges). Find it
  with `docker inspect <npm-container> --format '{{json .NetworkSettings.Networks}}'`. Only that peer's
  `X-Forwarded-For` is believed; without it the real client IP is not known (login lockout and rate limits).
- Preflight: the `cms` container refuses to start when the database is unsuitable (version, charset, collation,
  privileges) and prints an English reason; nothing is migrated in that case.
- Take a database and media backup before deploying a version with migrations (the host backup script is the owner's).
- Start: `docker compose up -d --build`. nginx-proxy-manager forwards the proxy host to `fuji-yama-web:80`.

Cutover from the mock-up: replace the `fuji-yama-web` container by this stack under the same name and proxy host.
Rollback: `git checkout phase-1-mockup`, `docker build -t fuji-yama-web:latest .`, and start the old container again.

Production-only checks that are not verifiable locally: real client IP behind nginx-proxy-manager, the production
MariaDB version and capabilities, and `TRUSTED_PROXY`.
