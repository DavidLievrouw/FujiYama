# Fuji-Yama Karate Wachtebeke

Website of the karate club Fuji-Yama Karate Wachtebeke (Wagtail/Django, MariaDB, nginx, Docker). The UI is Dutch; code,
docs and commits are English. Product spec: [`PLAN-2.md`](PLAN-2.md). Conventions: [`AGENTS.md`](AGENTS.md).
The approved phase 1 mock-up is in `mockup/` (tag `phase-1-mockup`).

Status: milestones M1–M8 of PLAN-2 (CMS with pages, training schedule, calendar, contact form, hardening, the editor
guide, security review and statistics, and the efficiency pass). M9 (go-live preparation: runbook, `.env` template and
read-only check scripts) is built and awaits the owner's review; the deployment itself is the owner's.

## Layout

| Path | Contents |
| --- | --- |
| `cms/` | Django/Wagtail project (`fujiyama/`, `core/`, `training/`, `club_calendar/`, `contact/`), `pyproject.toml`, `uv.lock` |
| `docker/` | nginx configuration template, security headers, web entrypoint, Matomo headers and Apache worker limits |
| `scripts/` | `measure.py` (M8 measurements), `postdeploy_check.py` (read-only checks of a running site) and `lighthouse.ps1` (M9) |
| `docs/` | `go-live-runbook.md` (production procedure, M9) and `usability-test.md` |
| `.env.production.example` | template for the production `.env` (copy, fill in, `chmod 600`) |
| `Dockerfile` | targets `cms` (gunicorn; also runs `jobs`) and `web` (nginx) |
| `docker-compose.yml` | production (needs `.env`; no published port; builds the images) |
| `docker-compose.portainer.yml` | the same stack for a Portainer web-editor stack: images only, variables in the stack (runbook 3.1) |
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
   tracking returns HTTP 400 until this ran). `<matomo>` is the container name, not literal text: `fuji-yama-local-matomo`
   locally, `fuji-yama-matomo` in production.
3. Lock the installation down. `config:set` reads the value as JSON: numbers as they are, **arrays as a full JSON
   array in single quotes** (the `Key[]=value` form fails with "could not parse value as JSON"):

   ```bash
   docker exec -u www-data <matomo> php console config:delete General.installation_in_progress   # only if it is still set
   docker exec -u www-data <matomo> php console config:set General.enable_installer=0 General.enable_auto_update=0 \
     General.enable_internet_features=0 General.enable_marketplace=0 \
     General.enable_browser_archiving_triggering=0 General.browser_archiving_disabled_enforce=1
   # production only: Matomo must see the visitor's address, not the proxy's
   docker exec -u www-data <matomo> php console config:set General.force_ssl=1 General.assume_secure_protocol=1
   docker exec -u www-data <matomo> php console config:set 'General.proxy_client_headers=["HTTP_X_FORWARDED_FOR"]'
   docker exec -u www-data <matomo> php console config:set 'General.proxy_ips=["<TRUSTED_PROXY address>"]'
   ```

   Replace `<TRUSTED_PROXY address>` by the value of `TRUSTED_PROXY` (an IP address of nginx-proxy-manager on the
   `proxy` network; Matomo wants an address, not a name). Check with `config:get General.proxy_ips`; to remove one
   array value use `config:delete --section=General --key=proxy_ips --value=<address>`.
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
(`docker compose rm -sfv matomo matomo-archiver`, then `up -d --build`) and run `php console core:update --yes`. Only `config`
is a named volume (`fuji-yama_matomo_config`).

Backup and restore: include the database `matomo` and the volume `fuji-yama_matomo_config` in the host backup (same
procedure as below). The `seed_content` reset never touches Matomo (not its database, not its volume). Apache runs with
at most six workers (`docker/matomo-mpm.conf`, copied into the image); memory, limits and figures are in "Performance and
resources" below.

## Checks (all run locally, all exit non-zero on failure)

Pushing a version tag (`x.y.z`) runs lint, format check, migration check and tests in GitHub Actions and publishes the
`cms`, `web` and `matomo` images to `ghcr.io/davidlievrouw/` (`.github/workflows/release.yml`). Deployment stays manual
in Portainer: runbook section 3.2. A nightly workflow (`.github/workflows/ghcr-cleanup.yml`, also runnable by hand) removes
untagged and orphaned package versions of the three images from GHCR; tagged releases are kept. Nothing else runs in CI; the
browser checks and Lighthouse stay local.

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
ends with `NO_NAVSTART` is a Lighthouse hiccup: run it again. `scripts\lighthouse.ps1` does all of this for the five
pages (it retries, prints the scores and exits 1 below target):

```powershell
.\scripts\lighthouse.ps1 http://localhost:8080 [-Preset mobile|desktop] [-Runs 3]
```

Read-only post-deployment checks (M9): plain GETs against a running site, stdlib only, no load and no attack probes
(R60). Local: two expected failures while `DJANGO_DEBUG` is on (the technical 404 page); the https-only checks are
skipped on `http://`.

```powershell
cd cms
uv run python ..\scripts\postdeploy_check.py http://localhost:8080 --matomo-url http://localhost:8081
uv run python ..\scripts\postdeploy_check.py https://fuji-yama.dalion.eu --matomo-url https://stats.fuji-yama.dalion.eu
```

Two opt-in checks write something: `--ip-check` makes one failed sign-in as `m9-ipcheck@example.invalid`, after which
the stored client address is read from Axes (the access log has no addresses, by design) and the row is reset;
`--contact-test` sends one message named `TEST` that must be deleted afterwards. Commands: runbook, section 9.

Image builds (from the repository root):

```powershell
docker build --target cms -t fuji-yama-cms:latest .
docker build --target web -t fuji-yama-web:latest .
```

The Dockerfile upgrades the operating system packages of the `cms`, `web` and `matomo` images (`apt-get upgrade`,
`apk upgrade`) so that fixed vulnerabilities in the pinned base images are picked up. Docker caches that layer: build
with `--pull --no-cache` when you want fresh fixes (for example before a deployment).

Mock-up preview: `cd mockup; python -m http.server 8099`.

## Performance and resources (M8, R62)

A measured pass over the finished stack (local only; nothing was tuned on the server). Rule: measure, change, measure
again; a change stays only if it improves the figure it targets and every gate holds. Results of 18/12/2026 on
Rancher Desktop (dockerd), `docker-compose.local.yml`, seeded data. Medians of three runs unless noted; the 5-minute
idle is one run. Raw files are not in the repository; repeat with the helper `scripts/measure.py`.

How to repeat (stack running; run from `cms/`, not while tests or builds compete for the CPU):

```powershell
cd cms
uv run python ..\scripts\measure.py stats --seconds 60   # S1 idle (docker stats, 1 s samples)
uv run python ..\scripts\measure.py burst                # S2 600 public GETs, 8 at a time
uv run python ..\scripts\measure.py admin                # S3 admin and editor screens
uv run python ..\scripts\measure.py upload               # S4 4000 x 4000 photo just under 5 MiB
uv run python ..\scripts\measure.py jobs                 # S5 200 job runs, memory growth
uv run python ..\scripts\measure.py archive              # S6 Matomo archiving
uv run python ..\scripts\measure.py transfer             # bytes per page, plain and gzip
uv run python ..\scripts\measure.py queries              # database queries per page
uv run python ..\scripts\measure.py headers --out h.json # response headers, plain and gzip
uv run python ..\scripts\measure.py oracle --out o.json  # rendered HTML of 7 pages, frozen clock
docker exec fuji-yama-local-cms cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/pids.peak   # true peaks
```

`docker stats` samples about once a second and misses short peaks (the upload showed 230 MiB there, the cgroup
counter said 368 MiB): limits are therefore set from `memory.peak` and `pids.peak`.

### Before and after

| Figure | Before | After | Change |
| --- | --- | --- | --- |
| `cms` image | 477 MB | 525 MB | +48 MB (compiled bytecode) |
| `web` image | 129.8 MB | 53.4 MB | -59% (nginx Alpine slim) |
| Cold build `cms` / `web` (`--no-cache`) | 87 s / 85 s | 101 s / 97 s | +14 s (bytecode compile) |
| `cms` start until healthy | 3.2 s | 1.7 s | -47% |
| `cms` idle (60 s) | 152.0 MiB | 133.9 MiB | -11.9% |
| `cms` idle after 5 min warm (n=1) | 185.1 MiB, 0.72% CPU | 162.7 MiB, 0.7% CPU | -12.1% |
| `jobs` idle | 74.3 MiB | 68.9 MiB | -7% |
| Matomo after 600 tracking hits (restarted per run) | 218-227 MiB, cgroup peak 234-250, 16 PIDs | 96-98 MiB, cgroup peak 180-183, 10-11 PIDs | -56% |
| Burst (600 GETs): time / median / p95 | 4.8 s / 45 ms / 72 ms | 4.6 s / 43 ms / 65 ms | slightly faster |
| Database queries `/` | 29 | 19 | -34% |
| Database queries `/training/`, `/kalender/`, `/over-ons/`, `/contact/` | 20, 19, 13, 10 | 18, 17, 11, 8 | -2 each |
| Text bytes (HTML + CSS + JS), `/` | 40,985 | 11,847 | -71% |
| Text bytes `/training/`, `/kalender/`, `/over-ons/` | 38.5-41.4 kB | 11.4-11.8 kB | -70 to -72% |
| Text bytes `/contact/` (the HTML itself stays uncompressed, BREACH) | 134.8 kB | 52.3 kB | -61% |
| Lighthouse mobile, performance | home 96; others 99-100 | home 97; others 100 | not lower |

Accessibility, best practices and SEO stay 100 on all five pages. Idle figures of `mailpit` (31.3 to 7.1 MiB) and
Matomo (98.2 to 22.4 MiB) are not claimed: the baseline was taken after use, the final figure on a fresh start.
The `cms` idle goal of -15% was **not met** (-12%). Of that, only the bytecode (-3 MiB) is a demonstrated effect; the
rest is the difference between a baseline taken on a used database and the final run on a freshly seeded, freshly
restarted stack, so it is reported but not credited to a change.

### Checked after the M8 review (closing the contract gaps)

- **Lighthouse desktop and the tracker** (n=3 per page; accessibility, best practices and SEO 100 in every run).
  "Without tracker" blocks `stats.js` and the Matomo origin on a stack that has `MATOMO_URL` set:

  | Preset | Tracker | Performance | Transfer per page |
  | --- | --- | --- | --- |
  | Mobile | with | home 97; others 100 | home 537 KiB; training, kalender 115; over-ons 240; contact 157 |
  | Mobile | without | home 97; others 100 | home 512; training, kalender 90; over-ons 215; contact 132 |
  | Desktop | with | 100 on all five | home 460; training, kalender 115; over-ons 476; contact 157 |
  | Desktop | without | 100 on all five | home 435; training, kalender 90; over-ons 451; contact 132 |

  Matomo costs about 25 KiB per page and has no effect on the scores.
- **First view after a reseed.** Renditions are made on first use. With all renditions deleted and a fresh process,
  the first request took 1.2 s for `/` and 1.0 s for `/over-ons/` (55 renditions made in total), the second 15 and
  11 ms; the other pages need none (10-13 ms). That is under the 1.5 s threshold, so `seed_content` does not need to
  prerender. Do not measure this against a running gunicorn: Wagtail keeps renditions in a per-process cache.
- **Admin query counts** (administrator and editor, large dataset; ceilings in `test_query_counts.py`). Flat on every
  list: dashboard 32-33, slots, trainers, FAQ, groups and messages 15-18, images 20-21, account 21-23, handleiding
  14-15. Found and fixed: the closure and one-off change lists asked for "Voor wie?" once per row (66 queries against
  17 on seeded data); `get_queryset` with `prefetch_related("groups")` brings both to 17. The Home page edit form
  costs 57 queries (Wagtail's own, not changed). The running stack needs a rebuild to get the fix.
- **Schedule engine.** `sessions_between` over 13 months on the large dataset (394 sessions): median 9.1 ms, maximum
  11.5 ms (baseline 7.8 ms for 12 months; goal under 50 ms).
- **Clean checkout.** `git archive HEAD` built into a temporary folder builds both targets (`cms`, `web`). No
  dependency changed since the M7 baseline (`uv.lock` and `pyproject.toml` are identical); the only new fetch is
  the pinned `nginx:1.31.10-alpine3.24-slim` tag. A build without network access was not tried.
- **`cms` image layers:** base Python 41 MB plus 65 MB system packages (+1.3 MB), virtual environment 196 MB,
  application 4.2 MB, compiled bytecode and static files 10 MB.

### Adopted

- **Tests out of the image** (`.dockerignore`): -315 KB; nothing in production imports them.
- **Bytecode compiled at build** (`UV_COMPILE_BYTECODE`, `compileall`): start-up 3.2 s to 1.7 s, idle -3 MiB, image
  +48 MB, build +14 s. Accepted: start-up and the first request after a restart matter more than disk.
- **`web` on `nginx:1.31.10-alpine3.24-slim`** (same pinned versions): 129.8 to 53.4 MB. `nginx -t`, the hardening,
  headers, client IP handling, rate limits, healthcheck and error pages are unchanged.
- **gzip for text** in `docker/nginx.conf.template` (level 5, from 512 bytes; HTML, CSS, JS, JSON, manifest, SVG, XML,
  plain text). **Off** for `/beheer/` and the contact page (per-visitor secrets and reflected input: BREACH). The
  ALTCHA challenge at `/contact/uitdaging/` reflects nothing and stays compressible. Decompressed bytes equal the plain
  ones; the only header differences are `Content-Encoding`, `Vary`, and, for compressed responses, a **weak ETag** and
  no `Accept-Ranges` (both are nginx's standard behaviour for on-the-fly compression).
- **Query fixes** (`HomePage.get_context`, `ClubInformation.select_related`): the home cards fetch their image,
  group and link page with the cards, the club information fetches its two page/image relations with it. The
  rendered HTML of the five pages and three calendar views is byte-identical. `core/tests/test_query_counts.py` holds
  ceilings against a large dataset (`core/tests/large_dataset.py`): counts stay flat as data grows.
- **Compose:** `json-file` log rotation (10 MB x 3) on every service, explicit `tmpfs` sizes (`cms` 64m, `jobs` 16m,
  `web` 32m; proven with the upload, sign-in and a 9 MB body that gets the Dutch 413 page: no "no space left"), limits
  from the table below.
- **Matomo Apache workers** (`docker/matomo-mpm.conf`, copied into the image): prefork with at most 6 workers instead of
  150, recycled after 1000 requests. Latency unchanged (median 21 ms, p95 24-25 ms); a burst of 600 hits takes 0.7 s
  longer in total because workers are capped. R59's settings are unchanged.

### Rejected (measured, reverted or not applied)

| Change | Figure | Why not |
| --- | --- | --- |
| BuildKit cache mounts for uv | dependency-change rebuild 58.6 s with, 60.9 s without (-4%) | Gain too small for the extra complexity. |
| `--preload` | cold idle 128.8 vs 148.0 MiB, but after five bursts 176.0 vs 161.0 MiB (copy-on-write) | Worse in steady state. |
| `--max-requests 1000` | warm idle 158.7 vs 161.0 MiB (-1.4%) | Inside the noise. |
| `MALLOC_ARENA_MAX=2` | idle 148.1 vs 148.0, same peaks | No effect. |
| gunicorn `gthread` 2 / 4 threads | CPU peak 194 / 189 vs 164%, DB connections 6 / 10 vs 4, upload peaks 214 / 228 vs 159-220 MiB; p95 not better | Costs more, gains nothing. |
| `WAGTAILIMAGES_MAX_IMAGE_PIXELS = 16 M` | an animated WebP is accepted either way (Willow reports one frame); the 4000 px side check already caps single frames at 16 MP | Would only change an error text. |
| `gzip_static` (pre-compressed files) | dynamic gzip costs 0.25 ms per request on the largest static file (0.43 vs 0.68 ms) | Not measurable by a visitor; extra build step. |
| PHP tuning in Matomo | all 4,236 PHP files fit in OPcache; `memory_limit` 256M is Matomo's own requirement | Nothing to gain. |
| Index migration | no table scanned by public pages has 1,000 or more rows without an index; `ContactMessage` is indexed | None needed (no migration in M8). |
| Remaining query | the second `core_clubinformation` query (`training/venue.py`) and the two home button pages cost one flat query each | Needs request plumbing for one cached query; accepted. |

Verified and unchanged: the template loader is the cached one even with `DJANGO_DEBUG=true`, static files use the
manifest storage in strict mode, and `DJANGO_DEBUG=false` showed no material difference in memory or speed.
Caching headers (audit only): hashed static files `immutable` for one year, other static files one hour, media one
day, dynamic pages and the admin carry no cache lifetime from nginx.

### Limits (R20)

Formula: `mem_limit` = 1.3 x the highest peak in S1-S6 (cgroup counters), rounded up to 32 MiB; `pids_limit` = 2 x the
highest PID count, at least 64; never below what S4 needs.

| Service | Old (memory / PIDs) | Highest peak | New | Decided by |
| --- | --- | --- | --- | --- |
| `cms` | 512m / 256 | 368.5 MiB, 10 PIDs | **480m / 64** | S4 upload of a 4000 x 4000 photo |
| `jobs` | 192m / 128 | 134.4 MiB, 9 PIDs | **192m / 64** | S5 (formula gives 192m) |
| `web` | 96m / 64 | 18.4 MiB, 8 PIDs | **64m / 64** | S4; the formula gives 32m, but the 32 MiB `tmpfs` counts as memory |
| `mailpit` (local) | 128m / 64 | 16.0 MiB, 19 PIDs | 128m / 64 | Unchanged: a development tool whose memory grows with stored mails |
| `matomo` | 512m / 256 | 250 MiB before, 183 MiB after the worker cap, 11 PIDs | **512m / 64** | The formula gives 256m; kept at 512m because the local data set is tiny and PHP may use 256 MiB per request |
| `matomo-archiver` | 256m / 64 | 87.1 MiB, 8 PIDs | 256m / 64 | The formula gives 128m; kept for the same reason |

M9: compare the first real `docker stats` and `memory.peak` of production with this table before touching a limit.
Matomo and the archiver are the two limits where real data may justify the formula's lower values.

## Security checklist (R60, M7)

Scope: the repository and the local stack. Production, nginx-proxy-manager, the shared MariaDB and the host are the
owner's (production-only checks stay open until the first deployment, R53). Results of 18/12/2026; repeat before every
go-live. No secrets or visitor data appear below.

| Area | How to repeat | Result |
| --- | --- | --- |
| Dependencies | `uv export --no-hashes --no-emit-project -o req.txt`, then `uvx pip-audit -r req.txt --no-deps` | No known vulnerabilities. |
| Images | Trivy (`aquasec/trivy`, `image --severity HIGH,CRITICAL --scanners vuln`) on `cms`, `web`, `matomo` | `web` 0. `cms` 23 and `matomo` 107, **none with a fix upstream** (Debian packages such as dpkg, gzip, systemd, sqlite3, perl-base; zlib `minizip` CVE-2023-45853 concerns a component our code does not use). Re-scan at every base image bump. |
| Image secrets | Trivy `--scanners secret` on the three images; `docker history` | 0 findings. |
| Repository secrets | gitleaks `git` over the history (not the working tree) | 1 finding, a dummy password constant in a test: false positive. |
| Django settings | `manage.py check --deploy` with production settings | Clean except W002, W004, W006 and W022, which are silenced on purpose: nginx sets those headers (`SILENCED_SYSTEM_CHECKS`). |
| Authorisation | `cms/core/tests/test_security.py` walks every admin URL as anonymous, editor and administrator, plus forged POSTs, uploads and the 2FA device rules (R42) | Anonymous: everything redirects to the login (except login, `jsi18n`, sprite). Editor: no users, groups, collections, documents, redirects, sites, workflows, messages-add or group-add. **Accepted low finding:** an editor can open a few report pages by URL (page-level data only); they are hidden from the menu. |
| Uploads | `test_security.py` | Type, size and pixel limits, filename handling and damaged files. Media is served as an image with `nosniff`, `Content-Security-Policy: default-src 'none'` and read-only. |
| Attack probes | curl against the local stack | Path traversal, bad `Host`, null byte: 400. `X-Forwarded-Host` is not reflected. No open redirect. TRACE 405, PUT 403. Contact POST without CSRF 403, forged `X-Limit-Req-Status` 403, oversized body 413, very long URL 414. `.env`, `.git`, `/admin/` and `/api/` 404; directory listings 403. gunicorn is unreachable from the database network. |
| Web scan | OWASP ZAP baseline from its own container: `docker run --rm --network container:fuji-yama-local-web -v <dir>:/zap/wrk ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t http://localhost/ -r zap.html` | 0 failures, 10 warnings, 58 passes. Fixed: CSRF cookie without HttpOnly. Accepted: `unsafe-inline` in the **admin** CSP (Wagtail needs it; the public CSP is strict), no COEP (it would block the cross-origin Matomo script). The rest are false positives (comments in vendor scripts, escaped `next`) or informational. |
| Headers and cookies | `curl -I` on public, admin and Matomo | CSP, HSTS, `nosniff`, frame options, referrer, permissions, COOP and CORP as in R16 and §9c.7. Admin responses are `no-store`. Session and CSRF cookies are Secure, HttpOnly and SameSite. |
| Containers | `docker inspect` | `cms`, `jobs`, `web`: non-root, read-only root, all capabilities dropped, `no-new-privileges`, memory and PID limits, no published port in production. Matomo: documented exceptions (R59). |
| Logs | `docker logs` of every container | Access log has no address or query string; the application logs no message content. nginx's error log is set to `crit` because its lines carry the visitor address and the request line: failed upstream requests therefore only show as status codes in the access log. |

Fixed during the pass: `/_web_ok` was reachable from outside (now only loopback), a damaged image upload caused a 500
(`DamageSafeImageField`), deleting an authenticator device without `user_id` caused a 500, the CSRF cookie was not
HttpOnly, and the images now pick up OS security updates.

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
- Take a database and media backup before deploying a version with migrations (`scripts/backup-fujiyama.ps1`, see "Backup and restore").
- Start: `docker compose up -d --build`. nginx-proxy-manager forwards the proxy host to `fuji-yama-web:80`.

Cutover from the mock-up: replace the `fuji-yama-web` container by this stack under the same name and proxy host.
Rollback to the mock-up: `git checkout phase-1-mockup`, `docker build -t fuji-yama-web:latest .`, and start the old
container again. Rollback of a CMS version with migrations: stop the stack, restore the backup taken before the
deployment (below), and start the previous image version (`VERSION=<previous> docker compose up -d`).

Production-only checks that are not verifiable locally: real client IP behind nginx-proxy-manager, the production
MariaDB version and capabilities, `TRUSTED_PROXY`, real SMTP, and compression passing through the proxy only once.
They are part of the runbook (section 9) and of `scripts/postdeploy_check.py`.

**The full, step-by-step procedure (M9) is [`docs/go-live-runbook.md`](docs/go-live-runbook.md):** preflight,
databases, `.env` (template: [`.env.production.example`](.env.production.example)), build, cutover, proxy settings, Matomo,
the one-time seed, backups, the read-only checks, content review, rollback and updates. Section 3.1 covers running the
stack from Portainer with `docker-compose.portainer.yml` and the variables entered in the stack. The summary above is
only the outline.

### Backup and restore

`scripts/backup-fujiyama.ps1` makes the backups in one run (PLAN-2.md, R7): copy it to the host and run
`pwsh ./backup-fujiyama.ps1`. It asks for the MariaDB password (or reads `MARIADB_ROOT_PASSWORD`), dumps `fujiyama` and
`matomo`, and archives both volumes into `./backup/` with a timestamp (`-SkipMissingVolumes` before the first
deployment). The password never appears on a command line. `scripts/restore-fujiyama.ps1` restores a run
(`pwsh ./restore-fujiyama.ps1 [-Stamp 20261218-174856]`, newest by default): it checks all files, asks you to type
`RESTORE`, stops the five Fuji-Yama containers, reloads both databases, replaces both volumes (keeping UID 10001) and
starts the containers again; after a failure they stay stopped. The commands below are what the scripts do, as a manual fallback.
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
