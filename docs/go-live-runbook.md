# Go-live runbook (M9)

First production deployment of the CMS and cutover from the phase 1 mock-up (PLAN-2.md, R53). English, with exact
commands. **The owner runs every production step.** The agent never logs in to the server, never runs a command there
and never sees a secret; it writes this runbook and runs the read-only checks of section 9 from the development machine
once you say the deployment is done.

Placeholders are written as `<like-this>`. Nothing in this file is secret. Never paste a password, key or the
contents of `.env` into a chat, an issue or a commit. If the stack is managed in Portainer, read section 3.1 first.

## 0. What goes live, and the order

| Step | What | Section |
| --- | --- | --- |
| 1 | Preflight checklist (nothing changes yet) | 1 |
| 2 | Database and user for the site and for Matomo | 2 |
| 3 | Code, `.env`, images | 3 |
| 4 | Cutover: the mock-up container makes way, the stack starts | 4 |
| 5 | nginx-proxy-manager: forward to the new stack, add the statistics host | 5 |
| 6 | Matomo first-time set-up | 6 |
| 7 | Content, accounts, e-mail (seed once, then never again) | 7 |
| 8 | Backups | 8 |
| 9 | Read-only checks by the agent, client IP check, TEST message | 9 |
| 10 | Content review and approval by the owner | 10 |
| 11 | After the first day: resources | 11 |
| 12 | Rollback | 12 |
| 13 | Later: host name move, indexing, domain and mailbox (R10), updates | 13 |

Plan the work for a quiet moment: from step 4 until step 5 is finished the site is down (a few minutes), and the
content is not ready until step 7. Optional but recommended: put an access list on the proxy host (section 5.3) for
the review window, so visitors only see the finished site.

## 1. Preflight (read-only)

Tick every line before you start.

- [ ] SSH access to the server with a user that may run `docker`; the repository can be cloned there.
- [ ] `docker --version` and `docker compose version` work; at least 5 GB free (`df -h /var/lib/docker`).
- [ ] The shared MariaDB container is running (name: `<mariadb>`), is MariaDB 10.5 or newer and is reachable from the
      network `motorsports_net` (`docker exec <mariadb> mariadb --version`). Note its container name for `DB_HOST`.
- [ ] You can sign in to MariaDB as an administrator (the password comes from your own secret store).
- [ ] The nginx-proxy-manager container name and the Docker network it shares with the mock-up. Defaults used here:
      network `motorsports_net`, database network `motorsports_net`. If they are named differently, set `PROXY_NETWORK` and
      `DB_NETWORK` in `.env`.
- [ ] DNS: `fuji-yama.dalion.eu` already points at the server (the mock-up is live there). **Create the record for
      `stats.fuji-yama.dalion.eu`** (same target) now; the certificate in section 5 needs it.
- [ ] The current mock-up container is named `fuji-yama-web` (`docker ps --filter name=fuji-yama-web`) and you know
      where its compose file lives.
- [ ] Mail: the SMTP account for the club address exists (host, port, login, sender address). The OVH settings used and
      tested locally are `ssl0.ovh.net`, port 465, SSL/TLS, sender and login `info@dalion.eu`.
- [ ] You decided the address of the first administrator (a personal address), and a second person who becomes the
      second administrator (keep at least two, see "Break-glass" in the README).
- [ ] A release reference to deploy: the approved commit or tag (`<release-ref>`). The agent never merges or tags for
      you; decide how the milestone branches reach the branch you deploy from.
- [ ] **Backups cover the new data** (section 8). Do this before step 4, not after.
- [ ] Domain check from R10 (section 13.3) is at least started: it does not block the deployment, but you must know
      where `fuji-yama-karate.be` and the `info@` mailbox live before JouwWeb is cancelled.

## 2. Databases and users (once)

Run in the MariaDB client as the MariaDB administrator. Choose two different strong passwords and keep them in your
password manager. The collations matter: `utf8mb4_unicode_ci` for the site (the container refuses to start otherwise),
`utf8mb4_general_ci` for Matomo.

```sql
CREATE DATABASE fujiyama CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'fujiyama'@'%' IDENTIFIED BY '<site-db-password>';
GRANT ALL PRIVILEGES ON fujiyama.* TO 'fujiyama'@'%';

CREATE DATABASE matomo CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
CREATE USER 'matomo'@'%' IDENTIFIED BY '<matomo-db-password>';
GRANT ALL PRIVILEGES ON matomo.* TO 'matomo'@'%';
```

Check: `SELECT SCHEMA_NAME, DEFAULT_COLLATION_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME IN ('fujiyama','matomo');`
Do not widen the grants and do not reuse a password.

## 3. Code, `.env`, images

```bash
git clone https://github.com/DavidLievrouw/FujiYama.git fuji-yama-cms     # or fetch in an existing clone
cd fuji-yama-cms
git checkout <release-ref>
cp .env.production.example .env
chmod 600 .env
```

Edit `.env` (every variable is explained in `.env.production.example`). The values that need a decision:

- `TRUSTED_PROXY`: one name or address of the nginx-proxy-manager container on the `motorsports_net` network (default).
  `docker inspect <npm-container> --format '{{json .NetworkSettings.Networks}}'` shows its name and address there.
  Without it the real visitor address is not known (login lockout, rate limits).
- `DB_HOST`: the MariaDB container name from section 1. `FUJIYAMA_DB_PASSWORD`, `MATOMO_DB_PASSWORD`: section 2.
- `DJANGO_SECRET_KEY` and `ALTCHA_HMAC_KEY`: two different long random strings (at least 32 characters for the second).
- `INITIAL_ADMIN_EMAIL` and `INITIAL_ADMIN_PASSWORD`: the first administrator. The password is only used once and must
  pass the password rules; you change it at the first sign-in.
- `SMTP_*`: leave commented out for now. You switch e-mail on in section 7.4, after the content is in.
- `SITE_URL`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `MATOMO_URL`: the defaults are the pre-go-live host names.

Validate before building (prints nothing when `.env` is complete):

```bash
docker compose config --quiet
```

Build fresh images, so the operating system security fixes of the pinned base images are included, and keep the
mock-up image for the rollback:

```bash
docker tag fuji-yama-web:latest fuji-yama-web:mockup        # skip if the image of the mock-up has another name
docker compose build --pull --no-cache
```

The new `web` image is also called `fuji-yama-web:latest`; the tag above keeps the old one reachable.

### 3.1 Variant: Portainer stack (instead of the `.env` file and `docker compose`)

Use this when the images are already on the host (built here, saved with `docker save`, loaded in Portainer) and the
stack is managed in Portainer. Nothing is built on the server and no `.env` file exists there: the variables live in
the stack. Sections 3 and 4 then change as follows; everything else (databases, proxy, Matomo, seed, checks) is the same.

1. **Images.** Normally the release workflow publishes them (section 3.2). Without it, build them on the development
   machine from the release (`docker build --pull --no-cache --target cms -t
   fuji-yama-cms:<tag> .`, likewise `web` and `matomo`), load them in Portainer (*Images > Import*) and check *Images* shows
   `fuji-yama-cms`, `fuji-yama-web` and `fuji-yama-matomo` with the same tag. Import the Matomo image of this release: the
   response-header and worker configs are now baked into it (before, they were bind-mounted from the repository). Prefer a
   real tag (for example `1.0.0`) over `latest` and set the stack variable `VERSION` to it: `fuji-yama-web:latest` is also
   the name of the mock-up image, and an update or rollback is then only a change of `VERSION`.
2. **Stack.** *Stacks > Add stack*, name `fuji-yama` (it must match: the volumes and networks are fixed by name, the
   containers by `container_name`), build method *Web editor*, paste the contents of `docker-compose.portainer.yml`.
3. **Variables.** Under *Environment variables* use *Advanced mode* and paste the lines of `.env.production.example`, filled
   in as in section 3 (or *Load variables from .env file* with a file you keep on your own machine, never in the
   repository). The error texts that say "set X in .env" mean "set X under Environment variables". No quotes and no `$`
   in a value (the secret generator in `.env.production.example` produces safe characters). Leave the `SMTP_*`
   lines out for now.
4. **Cutover (section 4).** In *Containers*, stop `fuji-yama-web` (the mock-up) and rename it to `fuji-yama-web-mockup`,
   then *Deploy the stack*. Containers and health show in *Containers*; the logs of `fuji-yama-cms` are the ones to
   read.
5. **Commands.** Every `docker exec` of this runbook is a *Containers > <name> > Console* session (command `/bin/sh`,
   user `root`; for Matomo's `php console` choose user `www-data`). Example of the seed, typed in the console of
   `fuji-yama-cms`: `ALLOW_DESTRUCTIVE_RESET=yes python manage.py seed_content --confirm-reset=fujiyama`.
6. **Changing a variable** (removing `INITIAL_ADMIN_PASSWORD` after the first sign-in, switching on `SMTP_*`, a new
   `VERSION`): edit it under *Stacks > fuji-yama > Environment variables* and use *Update the stack*; the data stays.
7. **Rollback (section 12).** Stop and remove the stack (*Remove this stack*; leave "remove volumes" unticked), then
   rename `fuji-yama-web-mockup` back to `fuji-yama-web` and start it. A bad CMS update: set `VERSION` to the previous tag
   and update the stack, after restoring the backup of section 8 when a migration ran.

Keep `docker-compose.portainer.yml` identical to `docker-compose.yml` except for the `build:` lines. Check after any
edit of either file: `docker compose --env-file .env.production.example -f <file> config` must print the same for both
once the `build:` blocks are ignored.

### 3.2 Releases through GitHub Actions (images from GHCR, manual deploy)

Pushing a tag `x.y.z` (for example `git tag 1.0.0 && git push origin 1.0.0`) starts `.github/workflows/release.yml`:
lint, format check, migration check and the tests on MariaDB, then a fresh `--pull --no-cache` build of `cms`, `web`
and `matomo`, pushed as `ghcr.io/davidlievrouw/fuji-yama-<name>:<x.y.z>`. Nothing is deployed: Portainer is not reachable
from GitHub, so the run summary only repeats the next step. If a check fails, no image is published; fix, then tag a new
version (do not move a published tag).

One-time set-up:

- After the first run, open the three packages under *GitHub > Packages* and either make them public (the images hold no
  secrets: configuration comes from the environment) or keep them private and add a registry in Portainer (*Registries >
  Add registry > Custom*, `ghcr.io`, your GitHub user name, a personal access token with only `read:packages`).
- Add `IMAGE_PREFIX=ghcr.io/davidlievrouw/` (with the trailing slash) to the stack variables.

Each release: back up first when it has migrations (section 8), set `VERSION` to the tag under *Stacks > fuji-yama >
Environment variables*, then *Update the stack* with *Re-pull image* on. Run the checks of section 9 afterwards
(`scripts/postdeploy_check.py` can run from anywhere: the site is public). Rollback is the previous tag in `VERSION`
(section 12).

The test job uses `mariadb:12.3.3` as the database. Change it in the workflow if the production server runs another series.

## 4. Cutover (the site is down from here until section 5.1 is done)

The new `web` service uses the same container name as the mock-up. Move the old container out of the way instead of
deleting it, so the rollback is one command:

```bash
docker stop fuji-yama-web
docker rename fuji-yama-web fuji-yama-web-mockup
docker compose up -d
```

Do **not** use `--remove-orphans` (it would delete the renamed mock-up container).

Wait until everything is healthy (about two minutes; the first start migrates the database and creates the base
content and the first administrator):

```bash
docker compose ps
docker logs --tail 40 fuji-yama-cms
docker logs --tail 20 fuji-yama-web
```

Expected: `fuji-yama-cms`, `fuji-yama-web`, `fuji-yama-jobs` and `fuji-yama-matomo` healthy, `fuji-yama-matomo-archiver`
up, no restarts. If `cms` stops with an English reason (database version, charset, collation, privileges, media
permissions), nothing was migrated: fix the cause named in the message, then `docker compose up -d` again. If `web`
refuses to start, the message names `TRUSTED_PROXY` or `MATOMO_URL`.

The `web` container publishes no port. Its own check must print `ok`:

```bash
docker exec fuji-yama-web wget -qO- http://127.0.0.1/_web_ok
```

## 5. nginx-proxy-manager

### 5.1 The site (`fuji-yama.dalion.eu`)

The existing proxy host already forwards to `fuji-yama-web:80`, the name the new stack took over, so nothing has to
change. Check these settings in the proxy host:

- Forward scheme `http`, host `fuji-yama-web`, port `80`.
- SSL: certificate valid, **Force SSL** on, **HTTP/2** on.
- **HSTS off** here. The site already sends `Strict-Transport-Security`; a second header would appear twice (the check
  of section 9 reports it).
- **Cache Assets** off, **Block Common Exploits** off, **Websockets** off. Custom Nginx configuration under
  *Advanced*, two lines at most:
  - `gzip off;` **always**. The proxy compresses responses that arrive uncompressed, which would also compress the
    contact page and
    the admin login that `web` deliberately sends uncompressed (BREACH, R62); `web` compresses everything else itself,
    once (the section 9 script checks both).
  - `client_max_body_size 10m;` only if uploading a 5 MB photo in the admin (section 7.2) is rejected with *413 Request
    Entity Too Large* from the proxy. The site itself accepts 8 MB uploads.

Open `https://fuji-yama.dalion.eu/`: the CMS answers (empty base content until section 7).

### 5.2 Statistics (`stats.fuji-yama.dalion.eu`)

Add a proxy host: domain `stats.fuji-yama.dalion.eu`, scheme `http`, forward host `fuji-yama-matomo`, port `80`. SSL:
request a new Let's Encrypt certificate, **Force SSL** on, **HTTP/2** on, **HSTS off** (Matomo sends its own). Same
exclusions as in 5.1 (no cache, no exploit blocking, no websockets); no custom configuration needed.

**Access list:** until the Matomo installation wizard is finished (section 6), assign an *Access List* that only allows
your own public IP address. The wizard is public until the first super user exists.

### 5.3 Optional private review window

To keep visitors from seeing unfinished content, give the **site** proxy host the same kind of access list (your own IP,
and the editors' if they help) until you approve in section 10. Remove it at go-live. The agent's read-only checks
cannot run through an access list that excludes the development machine: add that address for the check, or remove the
list first.

## 6. Matomo first-time set-up

Follow "First-time setup" in the README (section "Visit statistics (Matomo, R59)"), with these production values:

- Wizard at `https://stats.fuji-yama.dalion.eu`. The database fields are prefilled from the environment.
- Site URL `https://fuji-yama.dalion.eu`, time zone Europe/Brussels, currency EUR. It must become site **1**
  (`MATOMO_SITE_ID=1`). At the host name move (section 13.1) add the new URL to the same site.
- Container name in the commands: `fuji-yama-matomo`.
- Step 3 of that list includes the production-only settings (`force_ssl`, `assume_secure_protocol`, the proxy headers
  and `proxy_ips` = the `TRUSTED_PROXY` address, as JSON arrays): do not skip them. In a Portainer console type the
  commands without `docker exec -u www-data fuji-yama-matomo` and choose user `www-data`.
- Step 4 includes requiring two-factor authentication for all Matomo users.

Afterwards remove the access list of 5.2 from the statistics host (the login is protected by Matomo's own password and
two-factor), and check that `https://stats.fuji-yama.dalion.eu/index.php?module=Installation` no longer shows the
wizard.

## 7. Content, accounts and e-mail

### 7.1 Load the initial content (once)

This is the **only** time the full reset is meant to run in production. It erases all site data (there is none worth
keeping yet), fills in the club facts, page texts, trainers, FAQ, images, baseline training hours (starting on the day
you run it), the Christmas break and the real calendar activities, and recreates the first administrator from `.env`.
It never touches Matomo.

```bash
docker exec -e ALLOW_DESTRUCTIVE_RESET=yes fuji-yama-cms python manage.py seed_content --confirm-reset=fujiyama
```

The command prints `Reset complete`. **Never run it again after this point**: it would delete all accounts, messages
and uploaded media (see the README "Backup and restore" for any later restore).

### 7.2 First sign-in

1. Open `https://fuji-yama.dalion.eu/beheer/` and sign in with `INITIAL_ADMIN_EMAIL` and `INITIAL_ADMIN_PASSWORD`.
2. Choose a new password when asked, then set up two-factor authentication (required for administrators).
3. Remove the `INITIAL_ADMIN_PASSWORD` line from `.env` and run `docker compose up -d` (recreates `cms` and `jobs`; the
   data stays).
4. Upload a photo of about 5 MB in the admin (a trainer photo, then undo) to prove the proxy accepts uploads.
5. Create the second administrator (*Instellingen > Gebruikers*, role administrator) and let that person set up
   two-factor. Create the editor accounts (two-factor optional for editors).

### 7.3 Club information

*Instellingen > Contactgegevens*: check the club address, e-mail address and phone numbers. The e-mail address there is
both shown on the contact page and the recipient of contact notifications. Check the training hours, trainers and the
Christmas break.

### 7.4 Switch e-mail on

Uncomment and fill the `SMTP_*` lines in `.env` (OVH example, as tested locally):

```bash
SMTP_HOST=ssl0.ovh.net
SMTP_PORT=465
SMTP_USER=info@dalion.eu
SMTP_PASSWORD=<from-your-secret-store>
SMTP_FROM_EMAIL=info@dalion.eu
SMTP_USE_SSL=true
SMTP_USE_TLS=false
```

Then `docker compose up -d` (recreates `cms` and `jobs`; the data stays). The sender must be the authenticated mailbox,
or OVH refuses the mail. Section 9 sends a TEST message; it must arrive at the address of 7.3.

## 8. Backups (before step 4, and kept up)

Use `scripts/backup-fujiyama.ps1` (PLAN-2.md, R7). Copy it to the host and run `pwsh ./backup-fujiyama.ps1`; it asks for
the MariaDB password, so nothing secret is typed into the command line or stored in the file. In one consistent run it
writes to `./backup/`:

- the database `fujiyama` and the database `matomo` (`mariadb-dump --single-transaction`);
- the volumes `fuji-yama_media` and `fuji-yama_matomo_config`.

Before the first deployment the volumes do not exist yet: add `-SkipMissingVolumes`. To restore, run
`pwsh ./restore-fujiyama.ps1` (copy it next to the backup script; add `-Stamp <yyyyMMdd-HHmmss>` for an older run). It
asks you to type `RESTORE`, because it replaces the current data. The manual commands are in the README ("Backup and
restore"). **Test the pair once before go-live** on a throwaway database: create `fuji_scratch`, run
`./backup-fujiyama.ps1 -Databases fuji_scratch -Volumes @()`, change something in it, then run
`./restore-fujiyama.ps1 -Databases fuji_scratch -Volumes @() -StopContainers @()` and check that the change is gone
(drop `fuji_scratch` afterwards). Also run a backup
before every update with migrations (section 13.4). The folder holds password hashes and visitor messages: keep it private.

## 9. Read-only checks by the agent (after you report the deployment done)

Tell the agent that sections 4 to 7 are done and give the host name (and whether the statistics are on). From the
development machine, in `cms/`, the agent runs:

```powershell
uv run python ..\scripts\postdeploy_check.py https://fuji-yama.dalion.eu --matomo-url https://stats.fuji-yama.dalion.eu
..\scripts\lighthouse.ps1 https://fuji-yama.dalion.eu -Runs 3
```

The first script is plain GETs: the five pages, `robots.txt`, `sitemap.xml`, the 404 page, `/beheer/`, headers and CSP
(public and admin), compression headers, the old no-slash addresses (one 301, no `http://` hop), certificate and
HTTP-to-HTTPS redirect, cookies, and the statistics host.
Lighthouse runs on mobile; the targets are accessibility, best practices and SEO 100 and performance 95 or higher. No
load, no scans, no attack probes against production (R60).

Two opt-in checks write something, so the agent asks before running them:

**Client IP (R19).** The access log deliberately has no addresses, so the check uses the one place that stores one.
`--ip-check` makes one failed sign-in for the made-up address `m9-ipcheck@example.invalid`. Afterwards you read the stored
address and compare it with the public address of the development machine (search "what is my IP" in its browser):

```bash
docker exec fuji-yama-cms python manage.py shell -c "from axes.models import AccessAttempt as A; [print(a.attempt_time, a.ip_address) for a in A.objects.filter(username='m9-ipcheck@example.invalid')]"
docker exec fuji-yama-cms python manage.py axes_reset_username m9-ipcheck@example.invalid   # clean up
```

A public address that equals the machine's: `TRUSTED_PROXY` works. A private address (`10.x`, `172.16-31.x`,
`192.168.x`) is the proxy's own: fix `TRUSTED_PROXY`, `docker compose up -d`, and repeat.

**Contact form.** `--contact-test` sends one message named `TEST`. It must appear under *Berichten* and, with e-mail
on, in the club mailbox within about a minute. Delete the message afterwards (open it, *Verwijderen*).

If a check fails, the agent reports it and does not change anything on the server.

## 10. Content review and approval (owner)

Sign in as administrator and look at every page on a phone and a computer. At minimum:

- [ ] Home: hero, hours block, cards, trainers; the "Nu training" and next-training lines make sense.
- [ ] Training: weekly hours per group, location, the Christmas break and its restart date, the proefles text.
- [ ] Kalender: only real activities, dates and times correct, past and future months, "Toon meer".
- [ ] Over ons: history text, trainers (names, roles, photos), club facts.
- [ ] Contact: address, phone numbers, e-mail, map link, privacy sentence, the form (send one yourself).
- [ ] FAQ answers, every text spelled correctly in Dutch, no leftover mock-up wording.
- [ ] Photos: alt texts are meaningful, nothing shows people who did not agree.
- [ ] Browser tab titles and the search description of each page (*Pagina-instellingen > SEO*), the share image.
- [ ] Editors can sign in, see the quick-start panel and the *Handleiding*.
- [ ] A test message arrived by e-mail.

When everything is right: remove the access list of 5.3 (if you used it), and approve. The agent records the result and
the handover (PLAN-2.md).

## 11. After the first day of real traffic

Paste the output of these two commands (no secrets in them) so the agent can compare them with the figures in the
README ("Performance and resources", table "Limits"):

```bash
docker stats --no-stream
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.RunningFor}}'
for c in fuji-yama-cms fuji-yama-web fuji-yama-jobs fuji-yama-matomo fuji-yama-matomo-archiver; do
  echo "$c $(docker exec $c cat /sys/fs/cgroup/memory.peak 2>/dev/null)"; done
docker inspect --format '{{.Name}} restarts={{.RestartCount}} oom={{.State.OOMKilled}}' $(docker ps -q)
```

Limits are changed only on that evidence (Matomo 512m and the archiver 256m are the ones the measurements would
lower). Also check: `docker logs --tail 5 fuji-yama-web` shows no errors, container logs rotate (10 MB x 3), and the
compressed responses reach a browser once-encoded (the section 9 script checks `Content-Encoding` through the proxy).

## 12. Rollback

**Back to the mock-up** (the CMS cannot be repaired quickly; data written since go-live is kept in the database, not in
the mock-up):

```bash
docker compose down            # removes the containers of the CMS stack; volumes and databases stay
docker rename fuji-yama-web-mockup fuji-yama-web
docker start fuji-yama-web
```

The proxy host keeps pointing at `fuji-yama-web`, so the mock-up answers again within seconds. If the container was
removed, rebuild it from the tag: `git checkout phase-1-mockup && docker build -t fuji-yama-web:latest . && docker compose up -d`
(or start the image `fuji-yama-web:mockup` you tagged in section 3). Switch the stats host off in the proxy.

**A bad update of the CMS** (after go-live): stop the stack, restore the backup taken before the update (README
"Backup and restore": database and media from the same moment), and start the previous image: `VERSION=<previous-tag> docker compose up -d`.
That is why every update starts with a backup and a version tag (section 13.4).

## 13. Later

### 13.1 Host name move to `www.fuji-yama-karate.be` (out of scope here; the checklist)

DNS and the new proxy host are yours. In the code nothing changes except `.env`: `SITE_URL`, `ALLOWED_HOSTS`,
`CSRF_TRUSTED_ORIGINS` (and `MATOMO_URL` if the statistics host moves too; it then needs a new certificate and an extra URL
in the Matomo site), followed by `docker compose up -d`. Canonical URLs, `og:` tags, the sitemap and `robots.txt` follow
`SITE_URL`. The search-engine steps of this move are in 13.2: do them together with this section.

### 13.2 Search engines (SEO) at the move (R52, R9)

`www.fuji-yama-karate.be` is the address Google already knows: the JouwWeb site lives there today. The new site takes over
the **same host name**, so this is a replacement, not a change of address. That is the good case: the ranking stays, as
long as the old addresses keep working. Checked on the live old site (18/12/2026): its sitemap lists `/`, `/karate`,
`/training`, `/kalender`, `/over-ons` and `/contact` (**no trailing slash**), `http://` and the bare domain redirect to
`https://www.`, and the page titles are just "Training", "Kalender" and so on.

**Before the switch**

- [ ] **Search Console.** Make sure `www.fuji-yama-karate.be` is a verified property you control (a *URL prefix* property
      for `https://www.fuji-yama-karate.be/`, or a *Domain* property). Verification by DNS TXT record survives the move;
      verification by an HTML file or a meta tag on JouwWeb does **not**: verify by DNS first. Check that the property has
      data, so you can compare afterwards.
- [ ] **Write down the baseline:** in Search Console, the indexed pages (*Pages* report), the last 3 months of clicks and the
      top queries. Export them. Matomo only counts from the day of the switch; JouwWeb's own statistics disappear when it
      is cancelled.
- [ ] **Lower the DNS TTL** of the `www` and bare-domain records to 300 seconds a day before the switch, so a mistake is
      undone quickly. Leave the MX, SPF, DKIM and DMARC records alone (13.3).
- [ ] **Add the `/karate` redirect** (owner decision 18/12/2026: an exception to R9, to avoid a 404). The old site has a page
      `/karate` (history of karate and the belt colours) that the new site does not have; its history text lives on *Over
      ons*. A new or reset database gets the redirect from the seed; **the live database does not** (startup never changes
      existing data), so add it by hand: as administrator open *Instellingen > Doorverwijzingen*, add one with *Verwijs door
      vanaf* `/karate`, *Stuur door naar een pagina* = *Over ons*, and *Permanent* on. Check
      `curl -I https://www.fuji-yama-karate.be/karate` after the switch: 301 to `/over-ons/`. The belt colours of the old
      page are not on the new site. Keep it for at least a year.
- [ ] **Certificate** for `www.fuji-yama-karate.be` **and** `fuji-yama-karate.be` in nginx-proxy-manager (Let's Encrypt).

**At the switch** (in this order, a short outage is acceptable)

1. Update the stack variables (`SITE_URL`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`) and the proxy host to the new name; point
   `www` at the server (replacing the CNAME to `website-rendering.jouwweb.nl`).
2. **The bare domain must keep redirecting:** `fuji-yama-karate.be` and `http://` of both names go with a **301** to
   `https://www.fuji-yama-karate.be/`, **keeping the path** (nginx-proxy-manager: *Redirection Host*, scheme `https`,
   forward `www.fuji-yama-karate.be`, *Preserve Path* on, status 301, with the certificate). JouwWeb does this today; if it
   is forgotten, the bare domain stops working.
3. **The staging host.** Make `fuji-yama.dalion.eu` a 301 *Redirection Host* to `https://www.fuji-yama-karate.be/` with
   *Preserve Path* on (R52: it may have been indexed; two hosts with the same content compete with each other). Keep this
   redirect for good.
4. Run the section 9 script against the new host. It also checks that the old no-slash addresses (`/training`, `/kalender`,
   `/over-ons`, `/contact`) answer one **301** to the new address and stay on `https`. The home page canonical must be
   `https://www.fuji-yama-karate.be/`, and every page must be indexable (no `noindex`).
5. Add the new host as an extra URL in the Matomo site (section 6) and reload the home page once to see the visit.

**After the switch**

- [ ] **Search Console:** submit `https://www.fuji-yama-karate.be/sitemap.xml` again (same address as the old sitemap, now with
      the five new addresses), and use *URL inspection* on `/` and `/training/`: *Request indexing*. Google follows the 301s
      by itself; expect the results to change over days to a few weeks. No "change of address" tool is needed (same host).
- [ ] **Watch for two weeks:** *Pages* (404 or redirect errors, "Duplicate, Google chose a different canonical"),
      *Sitemaps* (all five discovered) and clicks against the baseline. A short dip is normal; a lasting drop means
      an address was missed: the *Pages* report names it, and an administrator can add it under *Doorverwijzingen*.
- [ ] **Search results text:** the new titles and descriptions are written for the search results (for example "Shotokan
      karate voor jong en oud | Fuji-Yama Karate Wachtebeke"). Reword them under *Pagina-instellingen > SEO* if the club
      wants other words; keep "karate" and "Wachtebeke" in them.
- [ ] **Links from elsewhere:** the host stays the same, so only paths without a trailing slash or `/karate` differ, and
      those redirect. Still, update the club's own listings to the new addresses: the Facebook page, a Google Business
      Profile if the club has one, any club directory or federation page, and flyers.
- [ ] **Keep the redirects for at least a year.** Never switch indexing off or use `noindex` on a live host (R52).
- [ ] Raise the DNS TTL again after a week of stable running.

### 13.3 Domain and mailbox (R10)

Before JouwWeb is cancelled: find out where `fuji-yama-karate.be` is registered (a WHOIS lookup on dnsbelgium.be names the
registrar), where its DNS is managed, and where the `info@` mailbox lives (the JouwWeb Pro plan includes one mailbox;
`www` currently has a CNAME to `website-rendering.jouwweb.nl`). Cancelling JouwWeb must not remove the domain or the
mailbox. Also set up SPF, DKIM and DMARC for the sender domain of the contact notifications: `dalion.eu` already has SPF
(`include:mx.ovh.com`) and a strict DMARC policy; add DKIM in the OVH panel if offered, and do the same for the club domain
once mail is sent from it.

### 13.4 Updating the site

Portainer stack: tag a release and change `VERSION` as described in section 3.2. With plain `docker compose`:

```bash
# 1. back up (section 8)  2. then:
git fetch && git checkout <new-release-ref>
docker tag fuji-yama-cms:latest fuji-yama-cms:<previous-tag>; docker tag fuji-yama-web:latest fuji-yama-web:<previous-tag>
docker compose build --pull
docker compose up -d
```

Migrations run at start-up of `cms` (under a database lock, never at build). After bumping the Matomo image tag follow
the README ("Visit statistics") to renew its code volume and run `core:update`. Never run `seed_content` on a live site.

## 14. Stop and ask

Stop and tell the agent (do not improvise on the server) when: `cms` refuses to start with a message you do not
understand, the stored client address is private after fixing `TRUSTED_PROXY`, a check of section 9 fails twice, a
migration reports an error, or anything asks you to run the reset again.
