# Fuji-Yama Karate Wachtebeke – Phase 2: responsive site with a CMS

Status: **M1–M8 built and approved** (see the status paragraphs under §8); M9 is deployed and its content is approved,
with the day-1 resource check and the e-mail switch-on still open (M8 was the efficiency and
performance pass, R62; go-live is M9). Owner decisions and analyst review are
complete; the analyst review of M6–M9 (after M5; M8 added later) is recorded in §9b/§9c and the milestone texts. Phase 1 (the
approved mock-up) is described in [`PLAN.md`](PLAN.md). **§9b holds the accepted decisions: where it differs from an
older sentence in this document, §9b wins.** Accepted refinements are merged into the relevant sections; §9c supplies
the implementation contracts. Deployment prerequisites and manual acceptance are explicit milestone checks, not
unanswered product decisions.

## 1. Goal and constraints

- Turn the approved mock-up (`mockup/`, 5 pages, dark and bold, Dutch nl-BE) into a responsive, production site.
  The look and markup of the mock-up stay as they are; its CSS and assets are reused.
- Page sections and their order are fixed, not a page builder. Content within those sections is editable.
  Structured lists such as trainers can grow or shrink; the trainer count is not fixed (R36).
- Content is edited by non-developers in a **FOSS CMS** (Dutch admin UI).
- The training schedule is **data**, not text: fixed weekly slots, with weeks off, a summer break and one-off
  overrides. The recurring hours are also shown on the home page, from the same source.
- The calendar looks like the mock-up, with month navigation and a "Toon meer" button (no paging).
  It is available on the website only; calendar exports and subscriptions are removed from scope (R35).
- Home, Over ons and Contact content is editable in the CMS (§6).
- Keep what the mock-up already has: strict CSP, no CDNs, no third-party services (visit statistics come from a self-hosted, cookieless Matomo, R59), self-hosted fonts, Lighthouse 100/100/100, Docker behind
  nginx-proxy-manager (TLS), a small memory footprint, one image per release (the pinned Matomo image of M7 is the only extra one).

## 2. Recommended CMS: Wagtail (Python/Django, BSD)

Why it fits this site better than a generic page builder: the hard part is not pages, it is **structured data with
rules** (weekly slots, closures, overrides, events). Wagtail is a CMS on top of Django, so custom models get a proper
admin UI (lists, filters, date pickers, validation) next to the normal page editor, and the front end is plain
server-rendered HTML templates, so the mock-up markup carries over almost 1:1.

| Option | Licence | Verdict |
|--------|---------|---------|
| **Wagtail** | BSD | **Recommended.** Best editor UX for pages (StreamField blocks, preview, drafts, revisions, roles), custom models are first class, runs on MariaDB, Dutch admin included, server-rendered (no JS framework needed, CSP stays strict). |
| Strapi | MIT (community) | Good admin and content types, but headless: needs a second app (Node front end) to render pages, plus API glue. More moving parts for a 5-page site. |
| Umbraco | MIT | Same .NET stack as the owner's other apps, but MariaDB/MySQL is not officially supported (SQL Server/SQLite), heavier, and custom scheduling models are more work. |
| Orchard Core | BSD | .NET and MySQL capable, but the editor experience is weaker for non-developers. |
| Decap CMS / static generator | MIT | Git-based, no server. Fine for pages, a poor fit for recurring schedule + override logic and date-aware calendar paging. |
| Directus, Payload (cloud-led licensing) | BSL / MIT | Directus is not FOSS (BSL). Payload is headless like Strapi. Not preferred. |

Cost of the choice: the stack is Python (the owner's other apps are .NET). It is a self-contained container, so the
operational surface is the same (Docker, MariaDB, nginx-proxy-manager), but future code changes need Django knowledge.
If staying in .NET matters more than editor UX, the fallback is Umbraco on SQLite (see §9, question 1).

## 3. Architecture

```
Browser ──TLS──> nginx-proxy-manager ──> fuji-yama-web (nginx: static + media, security headers)
                                              └──> fuji-yama-cms (Wagtail/Django, gunicorn, port 8000)
                                                        └──> MariaDB (shared instance, database `fujiyama`)
```

- **Rendering:** Django templates, server-rendered; no client framework. A few lines of vanilla JS stay (menu,
  tooltips, contact form enhancement). No nginx micro-cache at first (R18).
- **Static/media:** CSS, fonts and icons are collected at build time (`collectstatic`, hashed names) and served by
  nginx. CMS uploads (photos) are resized by Wagtail into responsive `srcset` WebP/JPEG renditions (R21). The `media`
  volume is written by `cms` only and mounted read-only in `web`; PNG fallbacks preserve transparency (R21).
- **Security:** admin only at `/beheer/` (renamed from `/admin/`), HTTPS only, strong passwords, TOTP 2FA (required for
  administrators, optional for editors), login throttling (R17, R19). The strict CSP applies to the public site; the
  admin path gets its own, relaxed header block (R16).
- **Repository layout:** `mockup/` stays untouched as the approved reference (R23). New code lives in `cms/` (Django
  project, apps `core`, `training`, `club_calendar`, `contact`, templates, static, seed data), with a new `Dockerfile`,
  compose files and `docker/`, replacing the mock-up ones in M1.
- **Background jobs:** a `jobs` service (R7) runs the scheduled commands, including contact-notification retries (R27).
- **Config:** secrets and `SITE_URL` via environment variables, same convention as today. No secrets in the repo.
- **Backups:** out of scope (R7): the owner runs a PowerShell Core script on the Ubuntu host. The README documents
  what to back up (database `fujiyama`, volume `fuji-yama_media`) and how to restore.

## 3a. Docker Compose: dalion.eu and localhost (Rancher Desktop)

Two compose files, same images, different wiring. The mock-up's `docker-compose.yml`, `Dockerfile` and `docker/` are replaced in M1 by new ones (R23).
Both are drafts here; the real files, with the Dockerfiles, are created in M1 and tested on both targets.

| | `docker-compose.yml` (production, dalion.eu) | `docker-compose.local.yml` (Rancher Desktop) |
|---|---|---|
| Run | `docker compose up -d --build` on the Ubuntu host | `docker compose --env-file .env.local -f docker-compose.local.yml up --build` |
| Entry | nginx-proxy-manager → `fuji-yama-web:80`, no published port | `http://localhost:8080`, admin at `/beheer/` |
| Database | shared MariaDB over the external network `motorsports_net`, database/user `fujiyama` | the existing local MariaDB container (`mariadb`) on the external bridge `mariadb_default`, database/user `fujiyama` (create once, like the other apps) |
| Mail | none until SMTP is known (§9 question 4) | Mailpit catcher (pinned image version), UI at `http://localhost:8025`, ports bound to `127.0.0.1` only; confirmed by the owner |
| Secrets | environment / `.env` on the server (git-ignored), never in the repo | dummy values in `.env.local.example`, copied to `.env.local` |
| Hardening | read-only root FS, `cap_drop: ALL`, `no-new-privileges`, memory and PID limits, non-root | same, except relaxed where debugging needs it |
| Debug | `DJANGO_DEBUG=false` | `DJANGO_DEBUG=true`; explicit manual reset/seed with `seed_content --confirm-reset=fujiyama` (R49), never automatically at startup |

Rancher Desktop: use the **dockerd (moby)** container engine so `docker compose` works as on the server (with
containerd/nerdctl, use `nerdctl compose` and re-test). Both files only use features common to Docker Compose v2.

Draft of the production file:

```yaml
services:
  web: # nginx: static files, media, security headers, proxies to cms
    build: { context: ., target: web }
    image: fuji-yama-web:${VERSION:-latest}
    container_name: fuji-yama-web
    restart: unless-stopped
    depends_on: { cms: { condition: service_healthy } }
    expose: ["80"]
    networks: [proxy, internal]
    volumes:
      - media:/media:ro
    mem_limit: 64m # M8: measured peak 18 MiB; its 32m tmpfs counts as memory
    pids_limit: 64
    read_only: true
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    sysctls: { net.ipv4.ip_unprivileged_port_start: "0" }
    tmpfs: ["/tmp:size=32m"]
    logging: { driver: json-file, options: { max-size: 10m, max-file: "3" } } # every service (M8)
    environment:
      TRUSTED_PROXY: ${TRUSTED_PROXY:?set the actual nginx-proxy-manager network alias or IP}

  cms: # Wagtail / gunicorn (2 workers), non-root; the only service that writes media
    build: { context: ., target: cms }
    image: fuji-yama-cms:${VERSION:-latest}
    container_name: fuji-yama-cms
    restart: unless-stopped
    expose: ["8000"]
    networks:
      internal: { aliases: [cms-http] }
      db: {}
    environment: &cms-env
      SITE_URL: ${SITE_URL:-https://fuji-yama.dalion.eu}
      ALLOWED_HOSTS: ${ALLOWED_HOSTS:-fuji-yama.dalion.eu}
      CSRF_TRUSTED_ORIGINS: ${CSRF_TRUSTED_ORIGINS:-https://fuji-yama.dalion.eu}
      DB_HOST: ${DB_HOST:-mariadb}
      DB_NAME: fujiyama
      DB_USER: fujiyama
      DB_PASSWORD: ${FUJIYAMA_DB_PASSWORD:?set in .env}
      DJANGO_SECRET_KEY: ${DJANGO_SECRET_KEY:?set in .env}
      DJANGO_DEBUG: "false"
      INITIAL_ADMIN_EMAIL: ${INITIAL_ADMIN_EMAIL:-}
      INITIAL_ADMIN_PASSWORD: ${INITIAL_ADMIN_PASSWORD:-}
      SMTP_HOST: ${SMTP_HOST:-}
      SMTP_PORT: ${SMTP_PORT:-587}
      SMTP_USER: ${SMTP_USER:-}
      SMTP_PASSWORD: ${SMTP_PASSWORD:-}
      SMTP_FROM_EMAIL: ${SMTP_FROM_EMAIL:-}
      SMTP_USE_TLS: ${SMTP_USE_TLS:-true}
      SMTP_USE_SSL: ${SMTP_USE_SSL:-false}
    volumes:
      - media:/app/media
    healthcheck: # HTTP /healthz view, not manage.py
      test: ["CMD", "python", "healthcheck.py"] # HTTP with the configured Host; see §9c.1
      interval: 30s
      timeout: 5s
      start_period: 60s
    mem_limit: 480m # M8: measured peak 368.5 MiB (4000 x 4000 upload), 1.3 x, next 32 MiB
    pids_limit: 64
    read_only: true
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    tmpfs: ["/tmp:size=64m"]
  jobs: # same image as cms; scheduled commands (R7), including notification retries (R27)
    image: fuji-yama-cms:${VERSION:-latest}
    container_name: fuji-yama-jobs
    restart: unless-stopped
    command: ["python", "manage.py", "run_jobs"]
    depends_on: { cms: { condition: service_healthy } }
    networks: [db]
    environment:
      <<: *cms-env
      INITIAL_ADMIN_EMAIL: ""
      INITIAL_ADMIN_PASSWORD: ""
    mem_limit: 192m
    pids_limit: 64
    read_only: true
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    tmpfs: ["/tmp:size=16m"]
    healthcheck:
      test: ["CMD", "python", "jobs_healthcheck.py"] # stdlib-only heartbeat/state check, §9c.3
      interval: 30s
      timeout: 5s
      start_period: 120s

volumes:
  media: { name: fuji-yama_media } # fixed name: the host backup script refers to it

networks:
  proxy: { name: "${PROXY_NETWORK:-proxy}", external: true }
  db: { name: "${DB_NETWORK:-motorsports_net}", external: true } # network of the shared MariaDB
  internal: { internal: true }
```

The local file defines the same `web`, `cms` and `jobs` services plus `mailpit`. It joins the existing external network
`mariadb_default` (`DB_NETWORK`, `DB_HOST=mariadb`) instead of starting its own database, and publishes
`ports: ["127.0.0.1:8080:80"]` on `web`. Local `web` does not trust incoming forwarded headers; local `jobs` also joins
`internal` to reach Mailpit. The `fujiyama` database and user are created once in the local MariaDB by the owner
(a documented SQL snippet without password; the password goes in `.env.local`). Migrations run at container start
under a lock (R24); a first-run step creates the administrator from environment variables, which must be changed on
first login. The Dockerfile has three targets: `cms` (Python, installs pinned requirements, runs `collectstatic`),
`web` (nginx, copies the collected static files from the `cms` stage) and the shared base. The `web` nginx proxies
`/healthz` and every application URL to `cms-http:8000`; `/static/` and `/media/` remain file-serving locations.
It forwards the client address as described in R19; its former mock-up configuration (GET/HEAD only, static site root)
is replaced. Binding, health, ownership and maintenance requirements in §9c.1 are part of the final compose files.
The local `web` service also needs a non-internal network for its published port (§9c.10).
The memory limits above are starting points (R20): measure with `docker stats` and adjust. Networks: production
`proxy` (nginx-proxy-manager) and `motorsports_net` (shared MariaDB); local `mariadb_default`.

From M7 (R59) the stack gains the self-hosted Matomo service and its archiving sidecar, both from the pinned official
Matomo image and outside the site images. In the compose files they join `proxy` and the database network and publish no
host port in production; the local stack starts them only with the compose profile `stats` and publishes Matomo on
`127.0.0.1:8081` (R59). The YAML above shows the M1 stack.

## 4. Training page

### 4.1 Data model (all editable in the CMS)

| Model | Purpose | Key fields |
|-------|---------|------------|
| `TrainingGroup` | Exactly two **fixed, seeded** groups: "Senioren 12+", "Junioren 6+" (R50) | name (read-only for editors), age label, note (e.g. "De woensdagtraining is vanaf het 5de leerjaar."), order |
| `TrainingSlot` | A **recurring** weekly slot | group, weekday, start time, end time, location (default: club location), active-from / active-until (optional). Permanent changes create a new validity period through "Wijzig vanaf datum" (R30). |
| `ClosurePeriod` | No training for a date range: summer break, Christmas, a single week or day off | title, start date, end date, groups (R5: all by default), public message, "show on calendar" (default on) |
| `SessionOverride` | A change for **one date** (R5: for the selected groups, all by default) | unique date, groups, kind: *cancelled* / *changed time* / *replaced by activity*, new start/end times (a pair, R44), category (for *replaced*, the same four activity categories as events, R41), title and text (e.g. "Gordelexamen", "Vriendjestraining"), optional location, "show on calendar" (default on). No link to a calendar event (R4). |

Moving a training to **another date** is not an override kind: enter *cancelled* (or a closure) on the old date and an
event on the new date. Every group-based field uses the same "Voor wie?" control (R5).

### 4.2 How the schedule is computed

One function, `sessions_between(from, to)`, is the single source of truth:

1. Expand every active `TrainingSlot` into dated sessions in the range (using the club time zone, `Europe/Brussels`).
2. Remove sessions that fall in a `ClosurePeriod` for their group (R6).
3. Apply `SessionOverride`s to the remaining sessions of the selected groups: cancel, change the time, or replace.
4. Apply the precedence rule of R4 once in the shared function: an event with the same date and start time wins over
   a replacement only for the groups covered by that event. Other groups retain their replacement. Calendar entries
   (§5), Training page details and the home page use this same resolved result. A cancelled winning event cancels
   the matched replacement for those groups; it never restores the original training (R33).
5. Return a `ScheduleWindow` containing resolved sessions (including cancellations) and overlapping closure metadata,
   with the precise contract in §9c.4. Closed occurrences are absent from its sessions, not from its closure metadata.

Everything below uses this function, so nothing is entered twice:

- **Training page:** (a) the normal weekly hours per group, exactly like the mock-up, generated from the slots;
  (b) a block "Komende trainingen" for today through today + 41 days (42 dates) showing only what deviates (week off, exam, open
  training), with a clear label per item; (c) the active break banner, e.g. "Zomervakantie: hervatting op zaterdag
  11/09/2027", with restart dates per group computed from the actual closure dates (R6).
- **Home page:** the existing hours block is rendered from the same slots (so it can never disagree with the Training
  page), plus "Volgende training" lines per group (R12) and the restart date after a break. While a session is in
  progress, its line says "Nu training — tot 21:00"; only after it ends does the highlight select the next session
  (R29).
- **Calendar:** closures and overrides show up as entries automatically (§5).

Normal weekly tables use the slots valid **today**. Future effective-dated changes within the 42-day window are also
shown in the upcoming-changes block; the home page's next dated session already uses its applicable future hours.
A replacement inherits the normal hours on its date unless both new times are supplied (R44). An event that wins
under R4 can have no end time: do not invent one or claim it is currently in progress (§9c.4).

### 4.3 Editor workflow (examples)

- Summer break: add one `ClosurePeriod`, **typically around 20/06 – 10/09** (June through September). The editor
  enters the actual dates for that year; these approximate dates are not hard-coded or an automatic annual rule.
  No per-week or per-month work (R32).
- A week or a single day without training: add a `ClosurePeriod` of that week or day.
- Exam instead of the Saturday training (both groups): add a `SessionOverride` for that date, kind *replaced by
  activity*, title "Gordelexamen". Both Saturday slots are replaced and the activity appears in the calendar.
  Keep their normal hours, or enter both a new start and end to change them (R44).
- Friends training (vriendjestraining): same, with title "Vriendjestraining: neem een vriend(in) mee".
- Permanent change of day/hours: use **"Wijzig vanaf datum"**, enter the new day/hours and effective date. The CMS
  ends the old slot the day before and creates its replacement automatically. The editor does not maintain two
  records by hand, and historical hours are never rewritten (R30).

Validation in the admin: end after start, no overlapping slots for the same group, an override must fall on a date on
which at least one selected group has a slot and which is not inside a closure for those groups (R6), and closures
cannot be inverted. Messages are Dutch and say what to fix.

Historical weekly schedule data is protected on the server, including against deletion and revision restoration.
An effective date cannot be in the past or change a training that has already started on that date. Validate the
complete change before saving; the old and new validity periods are saved together or neither is saved (R30).

**Past breaks and one-off changes may be corrected:** editors can add missing `ClosurePeriod` or `SessionOverride`
records, edit them or delete mistaken records after their dates have passed. Edits have revision history (R15);
deletion requires the normal confirmation. A past date is not itself an error for these models. For historical
overrides, offer a past-date picker as well as the normal upcoming-date list, and validate against the stored slots
on the chosen date with the same group/closure rules (R5, R6). These corrections update derived calendar entries;
they do not create, backdate or rewrite recurring weekly slots (R38).

Changing the club's default venue never rewrites saved activities or one-off changes. They retain their announced
location until deliberately edited; new entries and recurring slots using the default follow the new value (R45).
The explicit full-reset command is the sole exception to preserving stored history: it deliberately erases all site
data, rather than being a schedule edit, migration or ordinary startup step (R49).

## 5. Calendar

### 5.1 Data

`CalendarEvent`: title, category (*gordelexamen*, *open training*, *clubfeest*, *andere*),
**one date** (`date`), **required start time**, optional end time (R43), "Voor wie?" (R5), location, description, "Zichtbaar op de
website" flag and **"Geannuleerd" checkbox** (default off). A cancelled activity stays visible with the label
"Geannuleerd"; hiding is a separate action (R33).
**Activities are single-day: an end time must be later than the start on the same date; no event end-date field or
multi-day activity handling** (R40, R43). Training breaks remain
`ClosurePeriod` date ranges, including the June–September summer break.
**No "vakantie/geen training" category for manual activities or replacements** (R41). Enter periods without training
as closures, or cancel a particular training through an override. Their calendar entries and "geen training" labels
are derived automatically. An ordinary calendar activity does not cancel regular training; cancelling the activity
itself still uses "Geannuleerd" (R33).
**Past events remain editable for corrections**, with revision history; this does not change
historical recurring training hours (R31). Events may fall inside a closure (R6). Closures and all `SessionOverride`s
(cancelled, changed, replaced) appear in the calendar automatically (no double entry; their "show on calendar" flag
can hide them), with the group-aware precedence rule of R4. A replacement remains visible for groups not covered by
a matching event; it is hidden completely only when no affected groups remain. Derived entries are not stored;
they are computed from the schedule function.

### 5.2 Presentation and navigation

- Same look as the mock-up (date block + title + details), **grouped per month** with a month heading.
- An activity appears in the month containing its single date (R40).
- A closure appears **once in each visible month it overlaps**, with its full date range, even
  when it started before the visible window. A summer break around 20/06 – 10/09 therefore appears under June,
  July, August and September when those months are visible. This repeats the presentation, not the stored item (R32).
  The default view shows it only once (owner decision, M5 review, see R32).
- Entries are sorted by date; a closure sorts under its start day, or at the top of a month it continues into (R51).
- Every training that goes ahead as planned is a quiet row (weekday, day, month and "Training 19:30 – 21:00", the
  groups in brackets when not everyone trains). A training covered by a break, a one-off change or a "Beperkte
  training" entry has no row (owner decision, M5 review). There is no toggle to hide them (R25).
- **Default view:** "Komende activiteiten": from today (including closures already running) to the end of the
  **next** calendar month. **No paging.** "Toon meer" (`?maanden=N`, plain link) adds one month per click, up to 12
  months ahead (R3).
- **Month selector:** previous/next month buttons and a month/year dropdown, from the month of the earliest item up to
  12 months ahead. URLs are real and shareable: `/kalender/` (upcoming), `/kalender/2027/01/`. Works without
  JavaScript (plain GET form and links). Past events are reachable through the month selector (archive).
- Items limited to some groups show a badge naming the groups they apply to ("Senioren"), never the groups they leave
  out (owner decision during the M4 review, see R5).
- Cancelled activities remain in the appropriate upcoming/month/archive view with a visible text label
  **"Geannuleerd"**; cancellation is not conveyed by colour alone (R33).
- Mobile first: the month dropdown and buttons stack on narrow screens. A grid month view (7-column), a category
  filter and a "show regular trainings" toggle are **not** in phase 2 (R25).

## 6. Editable pages and shared content

The idea for non-technical editors: **every page is a form in the CMS** with labelled fields in fixed sections. The editor
clicks Pages → Over ons → Edit, changes text or photos, previews, and publishes. The design cannot be broken because
text goes into predefined fields, not free HTML. Editors cannot add, remove or reorder page sections. The already
specified training/calendar/contact enhancements remain; they are not a general layout editor (R36).

| Page | How it is managed |
|------|-------------------|
| **Home** | Fixed mock-up sections: hero, audience cards, hours, trial lessons, location. Headings, text, photos and CTA labels/targets are editable in those positions; the audience section has exactly three cards (title, text, image with alt text, link). Hours, "volgende training" and restart date are computed (§4); club location comes from site settings. **No trainers teaser**: it is absent from the approved mock-up (R36). |
| **Training** | Hero title/kicker/intro, trial-lesson section text/CTA and FAQ heading are editable fields in the existing sections. Hours, group notes, breaks and upcoming changes come from the training models; location comes from site settings and FAQ items from their shared list. No arbitrary section blocks (R36). |
| **Kalender** | Hero title/kicker/intro are editable fields. Navigation, month headings and activity lists are rendered from the calendar data, not entered as page content. No arbitrary section blocks (R36). |
| **Over ons** | Fixed order: trainers/bestuur, karate history, the five Dojo Kun rules, club history. Page headings/intros, restricted rich-text history fields, structured Dojo Kun text (Japanese, romanisation, Dutch) and the club-history photo are editable. **Trainers/bestuur** are a separate **variable-length list** (name, role, photo, bio, order): editors can add, remove and reorder trainers without changing the section layout. Never hard-code four cards (R36). |
| **Contact** | Intro text, **editable static privacy notice** and optional link (R8, R37), plus **site settings** (single place, used in the footer on every page too): e-mail, phone numbers with names, address, map link, Facebook URL. The form is a normal Django form with a custom `ContactMessage` model (R14): submissions are stored in the admin and, once SMTP exists, notifications go to the club e-mail address in site settings (R26); honeypot + minimum fill time + rate limit + CSRF; the mock-up's visual validation is kept. |
| **FAQ** | A list (question, answer, order) used on the Training page. |
| **Footer, menu, "Gratis proefles" button** | Footer text, the header button label, the sticky mobile button label and their shared target are site settings, so they are changed once instead of in five files (the mock-up repeats them; §9c.10). The five menu items are fixed in the template (R22). |
| **Japanese accents** (kanji, tooltip texts) | Optional text fields per page (kanji + Dutch explanation), prefilled from the mock-up. |

Roles (R2, R13, R42): **administrators** (any administrator can create other administrators and editors) manage users,
other users' 2FA resets and technical settings; **editors (Redacteurs)** edit content, schedule, calendar, trainers,
FAQ, messages and the club information. Everyone can manage their **own** authenticator. Revisions (and drafts for
pages) allow undoing a mistake (R15).

## 6a. Designed for a non-technical editor

Principles (they also guide the build):

- **Dutch everywhere** in the admin: menus, field labels, buttons, errors. Every field has a short help text
  ("Dit verschijnt bovenaan de pagina"). No technical terms (no "slug", "StreamField", "snippet": we rename them to
  "Webadres", "blok", "lijst").
- **A cut-down admin:** the menu shows only *Pagina's*, *Training*, *Kalender*, *Trainers*, *Veelgestelde vragen*,
  *Berichten*, *Afbeeldingen* and *Instellingen → Contactgegevens*. Developer features are hidden for editors.
- **One place per fact:** hours, address and phone numbers are typed once; the site shows them wherever needed.
- **Safe by design:** no free HTML or page builder, fixed section fields, required fields marked, mistakes caught with clear messages
  (e.g. "Het einduur moet na het beginuur liggen"). **Preview** is available and recommended before publishing a page,
  not a compulsory gate (R47). **Drafts** (pages) and
  **revisions** (the content models in R15) allow undoing ("Terug naar vorige versie"); see R15.
- **Guided common tasks:** a "Snel aan de slag" dashboard panel with big buttons: *Periode zonder training toevoegen*,
  *Activiteit toevoegen*, *Training verplaatsen of vervangen*, *Contactgegevens wijzigen*.
- **Plain-language editor guide** (Dutch, 2–3 printed pages' worth with screenshots, delivered in M6; owner decision
  after M5: inside the admin, not a PDF). It is a read-only admin page `/beheer/handleiding/` ("Handleiding"), visible to
  every signed-in user, reachable from a main-menu item *Handleiding* (replacing Wagtail's Help items) and a link in the
  "Snel aan de slag" panel. Its text is a Django template and its screenshots are static files in the repository, so
  it is versioned with the code and updated in the same change as any behaviour it describes; editors cannot edit it.
  Sections follow the "Snel aan de slag" tasks plus trainers, FAQ, messages, images, preview/undo, own password and
  authenticator, and the privacy text (R37); administrator-only sections (users, 2FA reset, technical settings) are
  shown only to administrators. A print stylesheet (static file, admin CSP unchanged) makes it printable on A4.
  Screenshots use local seed data and fake accounts/devices only. No screencasts (R25).
- **Alerts:** the dashboard warns when the calendar has no upcoming events, or when a break is about to end without a
  restart date being obvious, and (for the administrator) when e-mail notifications are off. After saving, the editor
  sees a link "Bekijk op de website".
- **Sign-in:** a simple login with the person's e-mail address (R13), password reset by e-mail once SMTP exists
  (until then the administrator resets it), optional 2FA that is set up once for the editor. Five incorrect password
  attempts cause a 15-minute block; an administrator can unlock earlier (R39).
  Editors use their account menu's *Tweestapsverificatie* option to set up or remove their own authenticator. If they
  lose access to it, an administrator resets it; editors cannot reset anyone else's device (R42).

## 6b. Editor workflow per page

All workflows start the same way: open `https://…/beheer/`, sign in, use the dashboard. After saving, click
*Bekijk op de website* to check the result.

### Home
1. *Pagina's → Home → Bewerken*.
2. Change the headline, intro text, the three cards (kids / volwassenen / proefles) or the photos. For a photo,
   click *Afbeelding kiezen*, upload, and fill in the "beschrijving" (alt text; the form requires it).
3. Click *Voorbeeld*, then *Publiceren*.
- **Not edited here:** the trainingsuren, "volgende training" and the restart date after a break. They update by
  themselves from the Training section (§4).

### Training: normal hours (rare)
1. *Training → Trainingsuren*. Each group (Senioren, Junioren) lists its weekly slots.
2. For a permanent change, choose **"Wijzig vanaf datum"**, enter the new day/time and "Geldig vanaf". The CMS
   automatically ends the old slot the day before and creates the new slot. Historical hours stay unchanged.
   *Nieuw uur toevoegen* is for an additional weekly slot, not for changing an existing one.
3. *Opslaan*. The Training page and home page use the old hours until the effective date and the new hours from
   that date onward. A date that would change historical or already-started training is rejected with a clear
   Dutch explanation (R30).

### Training: week off, break or one-time change (common)
1. Dashboard → *Periode zonder training toevoegen*: fill in the first and last day, a short reason (e.g. "Zomervakantie") and
   whether it concerns all groups. *Opslaan*. The weeks disappear from the schedule, a banner shows the break and the
   restart date, and the break appears on the calendar.
2. Dashboard → *Training verplaatsen of vervangen*: normally pick the date from a list of
   **real upcoming training dates** (no guessing the date; the groups that train that day are preselected), then choose *Geen training*, *Ander uur* or
   *Vervangen door activiteit* (e.g. gordelexamen, vriendjestraining), add a text, *Opslaan*. Moving a training to
   another date: *Geen training* on the old date plus a new activity on the new date.
3. Past breaks and one-off changes can also be added or edited to correct mistakes. For an override, use the
   past-date picker when correcting an earlier training; the CMS checks the actual historical slots on that date.
   Stored historical weekly hours stay unchanged (R38).
4. To remove a mistaken item, open it in the list and click *Verwijderen* (a confirmation asks first). This is also
   allowed for past breaks and one-off changes. Revision history covers edits; do not promise that deleting a record
   can be undone through its revisions.

### Kalender
1. Dashboard → *Activiteit toevoegen* (or *Kalender → Nieuwe activiteit*).
2. Fill in title, category (dropdown), **one date** (date picker), **start time** and optional end time, location and
   text. *Opslaan* publishes it; untick *Zichtbaar op de website* to hide it without deleting it.
   To cancel a real activity, tick **"Geannuleerd"** and save instead of hiding or deleting it. The activity remains
   visible with that label (R33).
3. Old activities stay in the archive automatically and can still be opened, corrected and saved. Changes have
   revision history, just like future activities (R31). Breaks and replaced or cancelled trainings from the Training
   section appear by themselves, so nothing is entered twice.
4. For a day or period without training, use *Training → Geen training*, or the *Geen training* option
   under *Training verplaatsen of vervangen*. The calendar entry appears automatically; do not create a separate
   activity for this (R41).

### Over ons
1. *Pagina's → Over ons → Bewerken*. Edit the labelled fields for the fixed sections: trainers introduction, karate
   history, the five Dojo Kun rules and club history. History text uses a simple editor (bold, lists, links only);
   there is no *Blok toevoegen* or page-section reorder control.
2. Trainers/bestuur: *Trainers → Nieuwe trainer* (name, role, photo with description, short bio, order). Use
   *Verwijderen* with confirmation to remove a trainer, or change the order field to reorder the list. There is no
   fixed trainer count. *Opslaan* updates the cards on **Over ons** immediately; these cards are not shown on Home.
3. For page-field changes: *Voorbeeld* → *Publiceren*. Trainer-list changes are saved directly (no revision history,
   owner decision after M5) and do not require republishing the page (R15, R36).

### Contact
1. *Instellingen → Contactgegevens*: e-mail, phone numbers (name + number), address, map link, Facebook link. Saved once;
   they update the Contact page **and the footer of every page**. The e-mail address is also the recipient of
   contact-form notifications; changing it does not change the technical SMTP settings (R26).
2. *Pagina's → Contact*: intro text, the static privacy notice and optional link, and the "bedankt" message after
   sending. If the administrator changes the message retention period, update the notice manually; it is not
   synchronised with that setting (R37).
3. Incoming messages: *Berichten*. Once SMTP exists the club gets an e-mail for each one; the list is the record, with
   a *Beantwoord* tick. Every accepted message is saved here even when SMTP is disabled or sending fails. The
   *E-mailmelding* column and filter show *Uitgeschakeld*, *Wacht op verzending*, *Verstuurd* or *Verzenden mislukt*,
   independently of *Nieuw / Beantwoord*. The detail view shows the attempt count, last attempt, next retry (if any)
   and sent timestamp. After a failure, the administrator sees a warning and can use *Probeer opnieuw* after the
   automatic retries are exhausted (R27). Enabling SMTP does not send historical messages (R28).
   Invalid or blocked submissions are rejected with a clear error, not a simulated thank-you response (R48).

### Veelgestelde vragen
*Veelgestelde vragen → Nieuwe vraag*: question and answer; the order number controls placement on the Training page.

### Pages the editor cannot break
Menu items, page structure, layout, colours and security settings are not editable by editors; changes there go through
the developer (a deliberate trade-off for safety).
Editors can publish page changes but cannot unpublish the five core pages, including through scheduled expiry or
bulk/direct actions. Administrators retain the ability to unpublish (R46).

## 7. Responsiveness, accessibility, performance

- Reuse the mock-up CSS, fonts and icons (copied into `cms/static`, R23; mobile first, verified at 390 px and 1440 px);
  add responsive images (`srcset`, `sizes`, explicit width/height, lazy loading below the fold), and keep the
  self-hosted Inter font.
- Targets stay as in phase 1: Lighthouse mobile accessibility, best practices, SEO 100 and performance ≥ 95.
- SEO: absolute `og:`/canonical URLs from `SITE_URL`, `sitemap.xml`, `robots.txt`, `Event` and `SportsActivityLocation`
  JSON-LD (`application/ld+json` needs no nonce, R16; CSP stays strict), `lang="nl-BE"`, dates `dd/MM/yyyy`, 24 h time.
- URLs as in R9; no legacy redirects from the JouwWeb site.

## 8. Milestones

| # | Milestone | Result |
|---|-----------|--------|
| M0 | Decisions | Owner decisions complete through R61; implementation contracts in §9c (incl. §9c.10). Wagtail 7.4 LTS / Django 5.2 LTS confirmed. |
| M1 | Skeleton | Django/Wagtail project in `cms/` (custom e-mail user model, 2FA, axes), MariaDB, Dutch admin, Dockerfile (targets `cms`/`web`), both compose files incl. `jobs`, nginx config with real-IP handling (R19), `/healthz`, base template from the mock-up (header, footer, copied CSS, CSP), `seed_content` skeleton, acceptance tests for the client IP and password lockout (R39). `mockup/` untouched. |
| M2 | Site settings and pages | Fixed-section forms for Home, Over ons, Contact (custom `ContactMessage`, privacy notice, e-mail behind SMTP settings), variable trainer and FAQ lists (R36); content seeded from the mock-up (`seed_content`). |
| M3 | Training engine | Models, `sessions_between`, admin validation (R5, R6), effective-dated hours workflow and historical protection (R30), unit tests (summer break, week off, replacement, audience per group, event precedence R4, restart date per group, current-session start/end boundaries R29, permanent changes preserving past hours R30, past closure/override corrections R38, DST, year boundary). |
| M4 | Training page and home hours | Rendered from the engine; "komende trainingen", break banner, "volgende training" per group (R12), "Nu training" while a session is in progress (R29). |
| M5 | Calendar | Single-day activities (R40), derived entries from closures/overrides, month navigation, "Toon meer" window (R3), multi-month closures (R32), visible cancellation (R33). Website calendar only (R35). |
| M6 | Hardening and quality | Security headers incl. admin path (R16), jobs (R7), message retention purge (already delivered in M2: verify only), sitemap, Lighthouse and screenshots at 390/1440 px, simplified admin (dashboard quick tasks, hidden developer menus), resource measurement (R20), README (backup/restore information, break-glass procedure), Dutch editor guide with screenshots as an admin page `/beheer/handleiding/` (§6a), and a usability test with the actual editor (script, tasks and pass rule in the M6 hand-over). |
| M7 | Security hardening and statistics | Security review and hardening beyond M6 (R60): dependency and image vulnerability checks, `check --deploy`, permission and upload audit, scripted attack probes, headers and cookies re-verified. Self-hosted ALTCHA proof of work on the contact form (R61). Self-hosted, cookieless Matomo (R59): service, database, tracker, CSP origin, privacy sentence, exclusions, tests. Developed and verified locally only. |
| M8 | Efficiency and performance | A measured pass over the finished M1–M7 stack (R62): baseline first, then Dockerfile and image size/build time, gunicorn/Python memory, compose log rotation and re-tuned memory/PID limits (including Matomo), nginx compression and caching, database query counts and indexes, with before/after figures in the README. No new features, no behaviour or look changes, and every hardening and quality gate (R16, R60, Lighthouse, tests) stays green. |
| M9 | Go-live preparation | First production deployment (run by the owner from the agent's English runbook) and cutover from the mock-up (R53), read-only post-deploy checks by the agent (see the M9 placement below), content review by the owner, final approval on dalion.eu, handover. The DNS/hostname migration is out of scope; check the domain registrar and the `info@` mailbox (R10). |

Testing: unit tests for the schedule engine and calendar queries (the logic that matters), Django test-client tests
for pages and the contact form, and Playwright/Lighthouse smoke checks at both widths.

Placement of the later decisions (R50–R60) in the milestones; each milestone follows the R58 workflow:

- **Before M1:** create the `phase-1-mockup` tag (R53).
- **M1:** tooling and README commands (R57), reset-command skeleton with the production lock (R54), the two fixed
  groups in the seed (R50), Dutch Django error templates on the base template (R55), AGENTS.md "Working in this
  repository" commands brought up to date for the new Dockerfile/compose files.
- **M2:** phone-number name field and footer short label, copyright, two button labels, share image, tooltip texts (R56, §9c.10).
- **M3:** group-edit restrictions on slots/validation (R50).
- **M5:** closure entries in continuing months (R51).
- **M6:** static nginx error pages (R55), `robots.txt`/`sitemap.xml` (R52), README with the production cutover and
  rollback steps (R53), seeded SEO title/search description of the five pages (M2 gap, see "What M6 starts from").
- **M7:** security hardening (R60), ALTCHA on the contact form (R61) and self-hosted Matomo (R59).
- **M8:** efficiency and performance pass (R62): measure, tune, re-measure; no features.
- **M9:** first production deployment, staging-indexing note (R52, R53), production creation of the Matomo database,
  host name and first Matomo administrator (R59). **Roles (owner decision after M5):** the agent writes an
  English go-live runbook (built in `docs/go-live-runbook.md`, linked from the README; **deviation from "in the README"**
  to keep the README readable, confirmed by the owner) (preflight, backup, database/user creation, `.env`, compose commands,
  nginx-proxy-manager changes, Matomo set-up, seeding, rollback, post-deploy checks), with exact commands and no
  secrets. The owner runs every production step; the agent never logs in to the server or runs commands there.
  After the owner reports the deploy done, the agent runs **read-only checks from the development machine** against
  the live host and reports the results: status codes of the five pages, `robots.txt`, `sitemap.xml`, the error pages
  and `/beheer/`; response headers and CSP (public and admin), including that `Content-Encoding` appears once and
  `Vary: Accept-Encoding` is present on compressible responses (nginx-proxy-manager sits in front of `web`, R62);
  TLS redirect; Lighthouse (mobile) on the five pages;
  that the real client IP arrives (R19; **changed in M9, confirmed by the owner:** the `web` access log deliberately has no
  address or query string (M7 privacy decision), so a marked request cannot be found there; instead the agent makes one
  failed sign-in as `m9-ipcheck@example.invalid` (`postdeploy_check.py --ip-check`) and the owner reads the address
  Axes stored and compares it with the development machine's public address; messages store no IP); and one
  contact-form test message marked
  "TEST", which the owner deletes afterwards. No load tests, scans or attack probes against production (R60 scope).
  The runbook asks the owner to paste `docker stats --no-stream` and `docker ps` (restart counts) once after the
  first day of real traffic, compared with the R62 table in the README; limits are adjusted only on that evidence.
  Production-only items still outstanding from M1–M8 are closed or reported here.

**Status:** M1 implemented on branch `m1-skeleton` (pushed), approved by the owner. Deviations and deferrals:
`wagtail.documents` is installed because Wagtail 7.4's admin requires it (menu item hidden); startup also creates
the Home page, Redacteur group and the two training groups (idempotent); the jobs service only runs the session and
login-attempt cleanup so far (message purge and notification retries arrive with M2–M6); nginx 429 pages are inline
Dutch HTML until M6; the "Aanmelding deblokkeren" admin view (§9.3) and the contact-form 429 routing are not in M1.
Reusing the temporary password as the new password does not clear the forced-change flag. Verified locally in M1:
healthchecks, headers, forged-header lockout, media/static caching, read-only containers, gunicorn unreachable from the
database network. Implementation pitfalls found in M1 are recorded in `AGENTS.md` ("Lessons learned").

**Status (M2):** M2 implemented on branch `m2-site-settings-pages` (branched from `m1-skeleton`, pushed), **approved by
the owner**. After review the photos were corrected to match the mock-up heights (lesson in `AGENTS.md`). Built: Home,
Training, Kalender, Over ons and Contact pages with fixed sections (Training and Kalender are
hero shells until M3–M5), club information and phone numbers as site settings (R56), trainers and FAQ as ordered
snippets, the contact form (R48) with the "Berichten" admin section, e-mail notifications and retries (R27/R28), image
upload limits (R22), the R46 page guards, seed content with images, and the retention purge. Deviations and deferrals:
- **Contact 429 (R48):** nginx limits `/contact/` in `limit_req_dry_run` mode and passes the verdict as the private
  header `X-Limit-Req-Status` (empty outside this location, so it cannot be forged); Django answers with a 429 form page
  that keeps the input. A plain nginx rejection would lose the visitor's message. Verified against the local stack.
- The message purge (planned for M6) is already in the daily job, and notifications are sent by the `jobs` container
  within about a minute (not inside the request).
- Home hours ("Volgende training") and the Training schedule are left out until M3/M4; start-up also creates the five
  pages, club information, phones and Dojo Kun lines (idempotent, never overwriting editor changes).
- Alt text is required whenever an image is chosen; there is no separate "decorative" flag.
- The restricted group editing (R50) belongs to M3 and is not built yet.
Verified in M2: `ruff` clean, `makemigrations --check` clean, `pytest` 136 passed and 1 skipped, local stack rebuilt and
seeded, contact form to Mailpit, 429 after the burst of 5, forged `X-Limit-Req-Status`/`X-Real-IP` ignored, 413 above
128 KiB, screenshots at 390 and 1440 px without overflow or console errors. Not verified: Lighthouse (M6), real SMTP.
Implementation pitfalls found in M2 (Wagtail page validation and permissions, migrations, ruff, nginx dry-run limiting,
image sizing, shell habits) are recorded in `AGENTS.md` ("Lessons learned", entries marked M2).

**Status (M3):** M3 implemented on branch `m3-training-engine` (branched from `m2-site-settings-pages`), **approved by
the owner** (M4 serves as the visible check of the engine). Built: the models `TrainingSlot`, `ClosurePeriod` and
`SessionOverride` (migration `0003`), the pure engine `training/schedule.py` (`sessions_between`, DST-safe, one function
for every consumer), the selectors `current_session`, `next_session`, `restart_session` and `group_statuses` (R12, R29),
the server-side rules in
`training/rules.py` shared by all admin forms (R5, R6, R30, R38, R44, R45), the admin under *Training* (hours, "Geen
training", "Training verplaatsen of vervangen", groups), the "Wijzig vanaf datum" action (R30), the fixed groups (R50),
a dashboard warning when a group has no known next training (R6), the baseline hours in the seed, and the editor
permissions. Deviations and assumptions (analyst defaults, to confirm):
- **R4 event seam:** `CalendarEvent` is an M5 model. The engine already resolves events (`EventData`; an event only wins
  over a *replaced* session of the same start time and covers only its groups; the lowest id wins), but
  `training/events.py::visible_events_between()` returns nothing until M5 plugs the real source in.
- **R15 gap (resolved after M5):** trainers and FAQ items (M2) are `Orderable` without revisions. The owner chose to
  drop revisions for them; R15 now says so.
- A replacement ("vervangen") requires a category; a title is required for a replacement (model `clean`).
- Slot overlap is rejected per group, weekday and validity range; different groups may overlap. Sunday 02:00–02:59
  hours are rejected (spring DST). Autumn ambiguous times use the first occurrence.
- Writes to the schedule are serialized by locking the default `Site` row (`training/views.py`). Bulk delete is only
  validated, not locked (best effort).
- Seed: the baseline slots start on the day of seeding (nothing is invented about the past).
- The "other date" select on the override form is my reading of R5/§6b: a date picked from the list of upcoming
  training days wins over the typed date.
Verified in M3: `ruff` clean, `makemigrations --check` clean, `pytest` 246 passed and 1 skipped (110 in `training/`,
covering summer break, week off, replacement, per-group audience, event precedence, restart date, current/next
boundaries, effective-dated changes keeping the past, past corrections, DST 29/03/2026 and the year boundary), local
stack rebuilt and reseeded, all training admin pages checked in the browser at 1440 px. Not verified: the pages at
390 px (admin), Lighthouse (M6). Pitfalls are recorded in `AGENTS.md` (entries marked M3).

**Status (M4):** M4 implemented on branch `m4-training-home` (branched from `m3-training-engine`), **approved by the
owner** on 14/12/2026 and pushed. Built: `training/presentation.py` turns the engine's sessions into view data
(`home_hours()`, `training_schedule()`); templates only render it. The home page has a "Trainingsuren" section
(editable kicker and heading, migration `core/0004`) with the weekly table per group from the slots valid today and,
per group, one line:
"Nu training – Tot 21:00" while a session runs (R29), "Geen training – Kerstvakantie. Hervatting op zaterdag 09/01,
10:00 – 11:00." during a break, otherwise "Volgende training Woensdag 16/12, 19:30 – 21:00" (R12), or "Nog geen
volgende training bekend.". The Training
page shows a banner for every break that covers today (period, public message, restart date: one line when all groups
restart together, one per group otherwise), the weekly tables, and "Komende trainingen – Wat is er anders?": only
deviations in the coming 42 days (breaks that start later, cancelled/changed/replaced trainings merged across groups
with a badge naming the groups concerned, new weekly hours from their effective date), or an empty-state line. When
some groups have no training while others still train at that time (a partial cancellation or a break of some
groups), the item is a neutral "Beperkte training" (not red) with the badge of the groups that do train, e.g.
"Training voor de senioren … Geen training voor de junioren." (owner decision during the M4 review, R5). The seed adds the
real club data: the closure "Kerstvakantie" 19/12–02/01 (both inclusive) for both groups, the first one that has not
ended yet, plus a juniors-only "geen training" on the first Wednesday after it (juniors restart on 09/01, seniors on
06/01; the engine derives both restart lines; the Training page shows that Wednesday as "Beperkte training – Senioren").
Design choices and assumptions (to confirm):
- Home dates are short (`woensdag 16/12`); the Training page uses full dates. Groups are never merged on the home page.
- The 42-day window, the labels ("Geen training", "Ander uur", "Nieuwe uren", "Geannuleerd", the category name for a
  replacement) and the seeded public message "Fijne feestdagen en tot in het nieuwe jaar!" are my wording. The
  replacement label uses short category names ("Open training", "Activiteit" for "andere").
- A running break is only in the banner, not repeated in the list. Sessions inside a break are not listed one by one.
- Hour ranges never wrap (no-break spaces and a word joiner).
Changes from the owner's M4 review: the "Volgende training" boxes on the home page align to the bottom; the real
Christmas break and restart dates were seeded; partial cancellations became "Beperkte training" with badges naming
who trains; the first login with a temporary password shows only the password change (security section, R24).
Verified in M4: `ruff` clean, `makemigrations --check` clean, `pytest` 275 passed and 1 skipped (15 pure presentation
tests, 7 page tests, seed break test, first-login tests), local stack rebuilt and reseeded, Home and Training at 390
and 1440 px for the normal state, "Nu training" (16/12 20:00) and the running break (24/12), rendered with a patched
clock: no overflow, no console errors; the first-login flow in the browser at 390 and 1440 px. Not verified:
Lighthouse (M6). Pitfalls are recorded in `AGENTS.md` (entries marked M4).

**Status (M5):** M5 implemented on branch `m5-calendar` (branched from `m4-training-home`, pushed), **approved by the
owner**. Built: `CalendarEvent` (`club_calendar/0002`: title, category, one date, required start, optional later end,
"Voor wie?", stored venue prefilled from the club venue, description, "Zichtbaar op de website", "Geannuleerd",
revisions) with a top-level admin menu "Kalender" (editors: add/change/delete/view; serialized writes like the
schedule). `training/events.py` now feeds visible events to the engine (R4). Validation (`training/rules.py`):
`event_problems` (groups, end after start, DST gap) and `ambiguous_event_problems` (§9c.5: two visible activities may
not take over the same replaced training), checked from the activity form and from the slot, override and "Wijzig
vanaf datum" forms. `CalendarPage` is routable: `/kalender/` (today to the end of next month; `?maanden=1..12`, "Toon
meer" adds a month and jumps to it; other values: Dutch 400 with a link back), `?maand=YYYY-MM` (the no-JS selector)
redirects to `/kalender/YYYY/MM/` (any valid month renders, also past ones = archive; invalid month: 404). Entries
(`club_calendar/presentation.py`): every month is sorted by date (owner decision, M5 review): a closure under its
start day, before that day's other entries, or at the top of a month it continues into (R32, R51), with its full
range and restarts; activities, visible one-off changes and quiet rows for the trainings that go ahead as planned
follow by date, start, title, source (an activity that takes over a replacement is shown once, as the activity).
Activities show "Geannuleerd" (R33) or their category, the
badge of the groups when not for everyone, the venue name, and the full address plus a map link when it is not the
club venue. Event JSON-LD (escaped, Brussels offset). The item markup is the shared partial
`training/_event_item.html`. Seed (real club data, owner-supplied): Gordelexamen vr 18/12/2026 19:30 at Basisschool
Sint-Laurens WOW, Wachtebeke-Dorp 21, 9185 Lochristi (Wachtebeke), for both groups, plus a seniors' replacement of
that Friday's training (19:30–21:30) so the exam takes over the training; Nieuwjaarsreceptie za 09/01/2027 11:00
(after the training, club venue); Vriendjestraining za 20/02/2027 as a replacement of the Saturday training for both
groups; Eetfestijn ("onze jaarlijkse BBQ") za 13/03/2027 18:00 (start time provisional). The club city is now
"Lochristi (Wachtebeke)". No invented activities are seeded (owner decision during the M5 review; `--sample-events` was removed).
Design choices (to confirm): the month heading/selector use full month names; the upcoming view has a "previous
month" link only when older entries exist; selector from the earliest entry to 12 months ahead; activities always
name the venue; the event admin form's "Voor wie?" is required with all groups ticked by default.
Verified in M5: `ruff` clean, `makemigrations --check` clean, `pytest` 325 passed and 1 skipped (50 new calendar tests), local stack rebuilt and
reseeded, `/kalender/`, `?maanden=3`, a month page and the Training page at 390 and 1440 px, 400/404/redirect
statuses, strict CSP unchanged, the admin list/add form and a Dutch validation error. Not verified: Lighthouse (M6).
Changes from the owner's M5 review: no invented activities are seeded (`--sample-events` removed); every date block
shows a two-letter weekday ("za", "vr"), a closure's block shows its first and last day, and the default view shows a
closure once (R32). Second round: entries are sorted by date, so a break that starts after an activity comes after it
(R51); every training that goes ahead as planned gets a quiet dashed row ("wo 16 dec · Training 19:30 – 21:00", the
groups in brackets when not everyone trains; none when a break, a visible or hidden one-off change or a "Beperkte
training" entry already covers it); the label text lines up with the heading below it; the exam's seeded description
no longer mentions the juniors' Wednesday training. The calendar uses the full container width like the other pages
(the mock-up's narrow `.prose` column was dropped; the month selector row is capped at 34rem). Pitfalls are recorded in `AGENTS.md` (entries marked M5).

**Status (M6):** M6 implemented on branch `m6-hardening` (branched from `m5-calendar`, pushed), **approved by the
owner** on 18/12/2026 after a manual review of the local stack. Built:
- **SEO and errors:** `robots.txt` (disallows `/beheer/`, absolute sitemap URL) and `sitemap.xml` (the five live core
  pages with `lastmod`), seeded SEO titles/descriptions from the mock-up with Dutch help texts on the Promote tab;
  static Dutch nginx pages for 413, 429 and 502/503/504 (`docker/errors/`, served from the internal `/_errors/`).
- **Simplified admin (§6a):** menus per role as listed under "Admin menu per role" in the handover (hidden: Workflows, Sites, Collecties, Groepen,
  Rapporten, Documenten, Help, and the sidebar search; owner decision after the M6 review: Wagtail's sidebar search only finds
  page and image titles, never activities or trainers, and would mislead editors. Every list keeps its own search box;
  `WAGTAIL_WORKFLOW_ENABLED = False`); our *Handleiding* item for everyone; dashboard
  panels "Snel aan de slag" (four buttons and a guide link), "Nieuwe berichten (n)", "Er staan geen activiteiten
  gepland", "E-mailmeldingen staan uit" (administrators); "Bekijk op de website" after saving slots, closures,
  one-off changes, groups, FAQ, activities, trainers and club information (`core/admin_links.py`); a visible
  "Volgorde wijzigen" button for trainers and FAQ; messages open on a read-only "Bericht" screen (Brussels time) with
  visible "Beantwoorden per e-mail" and "Status wijzigen" buttons; group pickers are plain selects; the root page is
  called "Alle pagina's"; the five core pages no longer offer Verplaatsen, Kopiëren or Verwijderen to anyone, nor
  Publicatie intrekken to editors (`CorePagePermissionTester`; the R46 hooks still refuse crafted requests).
- **Users:** custom user viewset (`core/users.py`): "Rol" (Beheerder/Redacteur) and "Actief" (Ja/Nee) columns,
  "Aanmelding deblokkeren" for 2FA-verified administrators (§9.3). Fixes an M2 bug: Wagtail 7.4 ignores
  `WAGTAIL_USER_EDIT_FORM`/`WAGTAIL_USER_CREATION_FORM`, so a password set by an administrator did not force a change
  at the next sign-in; the forms now come from `UserViewSet.get_form_class` (tested).
- **Admin language:** project catalog `cms/locale/nl/LC_MESSAGES/django.po` with the compiled `.mo` (stdlib compiler
  `manage.py compile_admin_messages`; a test checks both match) replaces the visible English and Wagtail jargon; the
  admin `<title>` says "Beheer Fuji-Yama"; the account page offers no language or time-zone choice
  (`WAGTAILADMIN_PERMITTED_LANGUAGES`, `WAGTAIL_USER_TIME_ZONES`). A test scans the main screens per role for listed
  English words. Known exception: *Doorverwijzingen* (administrators only) keeps English filter labels ("Type", "All")
  because Wagtail translates them at import time.
- **Editor guide (§6a):** `/beheer/handleiding/`, 12 sections for everyone plus 2 for administrators, six screenshots
  in `cms/static/beheer/handleiding/`, a print stylesheet; wording checked against the real admin screens.
- **Operations:** README sections "Backup and restore" (database `fujiyama` plus volume `fuji-yama_media`, tested
  locally: dump, drop, restore, counts and media ownership unchanged) and "Break-glass" with the new command
  `restore_access <e-mail> [--keep-password]` (temporary password asked twice, reactivates, removes all
  authenticators, lifts the axes block, forces a password change; tested). Usability test script and results form:
  `docs/usability-test.md`.
- **Performance:** the hero image is preloaded (`fetchpriority=high`) and served as WebP (102 kB instead of 181 kB);
  the header logo uses a 132 px PNG (23 kB instead of 92 kB); the menu script `js/nav.js` now loads in `<head>` and
  sets the `.js` class before the first paint (a late collapse caused a layout shift of 0.40), `main.js` keeps only
  the tooltips.

Deviation to confirm: the red hanko on the home page uses `font-size: clamp(1.2rem, 3vw, 1.5rem)` instead of 1.1rem
(the mock-up). Its contrast (4.03:1) only passes WCAG AA as large bold text; at the mock-up size Lighthouse
accessibility was 96.
Verified in M6: Lighthouse 13.8.0 on the local stack, all five pages: mobile 100/100/100/100 (accessibility, best
practices, SEO, performance) except Home mobile performance 97 (three runs); desktop 100 everywhere (the mock-up
scores 85 performance, 96 accessibility, 92 SEO on Home mobile). Screenshots at 390 and 1440 px match the mock-up apart
from the hanko. `docker stats` (R20): idle cms 165 MiB of 512, jobs 76/192, web 3/96, mailpit 22/128; a burst of 560
requests peaks cms at 168 MiB; a 4000×4000 upload adds about 96 MiB per worker, worst case about 410 MiB with two
workers: limits unchanged. nginx error pages 413/429/502 in the stack; editor and administrator screens in the
browser; ruff clean, `makemigrations --check` clean, `pytest` 362 passed and 1 skipped. Not verified: the
editor usability test (run afterwards by the owner and approved; its findings are the M6 review changes below); production-only items as before. Pitfalls are recorded in
`AGENTS.md` (entries marked M6).
Changes from the owner's M6 review: the label pills line up with the heading below by their edge; a grey pill (first in
its row) moves 3px left (owner's own CSS fix). The row of pills moves
as a whole, so a wrapped second pill lines up too.
Further changes from the manual review (final round): the dashboard button reads *Periode zonder training toevoegen*;
the Dutch error pages' button has a little space above it; the message screen keeps the visitor's line breaks; the help
text of a field sits under the control (so "Eindigt om" lines up with its neighbours); every time picker offers half
hours (`core/widgets.py`); *Pagina's* in the menu is a plain link to the Home listing (Wagtail's page tree led to an empty
grid) and the sidebar search is hidden (above). The dashboard search box "Doorzoek alle pagina's…" stays. All guide
screenshots were retaken. `pytest`: 366 passed, 1 skipped. Lessons are in `AGENTS.md` (entries marked M6).
Note: `seed_content` also removes all
authenticators, so after the reseed for the usability test every administrator sets up 2FA again at sign-in.

**Status (M7):** M7 implemented on branch `m7-security-matomo` (branched from `m6-hardening`, pushed), **approved by
the owner** after the manual review. Three parts, one commit each:
- **ALTCHA (R61):** invisible proof of work on the contact form, self-hosted widget, server-side challenge and
  verification bound to the signed form nonce, default `ALTCHA_COST` 10000, Dutch no-JavaScript notice. The form cannot
  be sent without JavaScript (the one documented exception).
- **Matomo (R59):** own `matomo` and `matomo-archiver` services (derived image, pinned), own database and user, local
  profile `stats` on `127.0.0.1:8081`, tracker and CSP origin added only when `MATOMO_URL` is set, no cookies, no
  tracker for signed-in users, privacy sentence on the contact page, Dutch guide paragraphs shown only when enabled.
- **Security hardening (R60):** the checklist with results is in the README ("Security checklist"). Fixed: `/_web_ok`
  was reachable from outside, a damaged image upload gave a 500, deleting an authenticator device without `user_id`
  gave a 500, the CSRF cookie lacked HttpOnly, base images now get OS updates at build time, nginx's error log is
  `crit` only (it carries addresses and request lines). New `cms/core/tests/test_security.py` (authorisation matrix for
  anonymous and editor, uploads, device rules incl. the R42 coverage deferred since M1) and header-injection tests.
  `pytest`: 425 passed, 1 skipped. **Outstanding / accepted:** an editor can open a few report pages by URL (hidden in
  the menu only; page-level data; low); the admin CSP needs `unsafe-inline` (Wagtail; only on `/beheer/`, the public site stays strict);
  Trivy lists upstream-unfixed Debian CVEs (cms 23, Matomo 107); production-only checks wait for the first deploy
  (R53). The owner accepted these findings, including the report URLs (hiding them in the menu is enough). From the
  review: the guide got its own Matomo section (administrators, only while `MATOMO_URL` is set). Pitfalls are in
  `AGENTS.md` (entries marked M7).

**Status (M8):** M8 implemented on branch `m8-efficiency` (branched from `m7-security-matomo`), reviewed and
**approved** by the owner. Contract §9c.11, decision R62. The full before/after table, the adopted and rejected changes with figures,
the method and the final limits are in the README ("Performance and resources"); pitfalls are in `AGENTS.md` (entries
marked M8). Adopted: tests excluded from the image, compiled bytecode (start-up 3.2 to 1.7 s, image +48 MB),
`web` on `nginx:1.31.10-alpine3.24-slim` (129.8 to 53.4 MB), gzip for text (HTML+CSS+JS -61 to -72%, off for `/beheer/`
and the contact page), N+1 fixes on the home page and club information (29 to 19 queries on `/`, HTML byte-identical)
with query-count ceilings as tests, `json-file` log rotation and explicit `tmpfs` sizes on every service, measured
limits (R20: `cms` 480m/64, `web` 64m/64, `jobs` 192m/64, Matomo 512m/64, archiver 256m/64) and a six-worker Apache
cap for Matomo (-56% memory after a tracking burst). Rejected with figures: BuildKit cache mounts, `--preload`,
`--max-requests`, `MALLOC_ARENA_MAX`, `gthread`, a pixel limit, `gzip_static`, PHP tuning in Matomo, an index
migration. `pytest`: 432 passed, 1 skipped; ruff and `makemigrations --check` clean; no migration. Gates: hardening
unchanged (UID 10001, read-only roots, all capabilities dropped, gunicorn unreachable from the database network);
rendered HTML of seven pages byte-identical; Lighthouse mobile home 97 (baseline 96), others 100; from-scratch
`up --build` with a new media volume, seed reset and a backup/restore round trip pass; no OOM kill, restart count 0.
**Deviations (reviewed):** (1) the `cms` idle goal of -15% is **not met** (-12%; only bytecode, -3 MiB, is a
demonstrated cause); (2) nginx's compression makes the ETag of compressed responses weak and drops `Accept-Ranges`, two
header differences beyond the three the gate listed: **accepted by the owner**, the gate wording in §9c.11 now names them
(no browser behaviour is lost; ranges matter only for large downloads and media, which are not compressed; the
alternative `gzip_static` would keep strong ETags but adds a build step for 0.25 ms per request); (3) for `web` (64m
instead of 32m, its tmpfs counts as memory), `mailpit`, Matomo and the archiver the formula of §9c.11 section 5 was not
applied literally, with reasons in the README table; (4) the baseline Lighthouse for the home page was 96, not the 97
recorded at M6. **M8 is approved by the owner.**
**Closed after approval (gaps found when the owner asked what the plan left undone):** Lighthouse desktop (100 on all
five pages, tracker with and without: Matomo costs about 25 KiB per page, no score effect); first view after a reseed
(1.2 s on `/`, 1.0 s on `/over-ons/`, under the 1.5 s threshold, so no prerendering in the seed); admin query counts
analysed on the large dataset, which found and fixed an N+1 on "Voor wie?" in the closure and one-off change lists
(66 to 17 queries; ceilings for all admin lists are now tests, `pytest`: 456 passed, 1 skipped); engine timing over
13 months 9.1 ms median; clean-checkout build of both targets (no dependency changed; an offline build was not
tried); `docker history` layers. Details in the README. Still not verified: the admin at 390 px (open since M3).

**Status (M9):** M9 prepared on branch `m9-go-live-prep` (branched from `m8-efficiency`). **The agent deploys nothing;
the production steps are the owner's** (R53). Delivered: `docs/go-live-runbook.md` (preflight, databases and users,
`.env`, build with a tagged mock-up image, cutover by renaming the old container, nginx-proxy-manager settings including
the statistics host and optional private review window, Matomo set-up, the one-time seed with
`ALLOW_DESTRUCTIVE_RESET=yes`, SMTP switch-on, backups, read-only checks, review checklist, day-1 resources, rollback,
host name move, R52 indexing, R10 domain and mailbox, updates); `.env.production.example` (checked with
`docker compose config`); `scripts/postdeploy_check.py` (read-only, stdlib: five pages, CSP and headers public and admin,
cookies, gzip headers, `robots.txt`, `sitemap.xml`, 404, hidden paths, TLS, Matomo, opt-in `--ip-check` and
`--contact-test`) and `scripts/lighthouse.ps1` (five pages, exit code from the targets). Run against the local stack:
71 checks, only the two expected failures of `DJANGO_DEBUG`; Lighthouse mobile home 97, others 100. No application code
changed (`pytest`: 456 passed, 1 skipped). **Added after the first review:** the owner runs the stack from Portainer, so
`docker-compose.portainer.yml` (images only, variables entered in the stack) and runbook section 3.1 were added, and the two
Matomo config files are now copied into the image instead of bind-mounted (the Matomo image must be rebuilt and
re-imported). The real SMTP path was tested once with the owner's OVH account (mail arrived;
Mailpit restored afterwards). **Confirmed by the owner:** (1) R19 check by Axes instead of the access log (above);
(2) the runbook lives in `docs/`. **Still assumptions:** (3) nginx-proxy-manager may need `client_max_body_size 10m` and
that a private review window (access list) is wanted. **Not verifiable here, done during the deployment:**
the production MariaDB version and collation, real client IP behind the proxy, gzip once through the proxy, TLS and HSTS
once, the day-1 `docker stats`. Still not verified: the admin at 390 px (open since M3) and an offline build.

**Go-live result (18/12/2026):** the owner deployed the stack through Portainer (stack `fuji-yama`) and ran the runbook up
to and including section 8 (backups use the new `scripts/backup-fujiyama.ps1` and `scripts/restore-fujiyama.ps1`, which
prompt for the database password; tested locally on a scratch database and volume). **E-mail (7.4) is deliberately still
off**; the club mailbox gets no notifications until the SMTP variables are set. Read-only checks by the agent against
`https://fuji-yama.dalion.eu` (statistics on): 75 checks, 0 failed, after two corrections. (1) nginx-proxy-manager
compressed `/contact/` and `/beheer/login/` until the owner added `gzip off;` to the proxy host (now in the runbook, 5.1);
(2) the tracker check matched a literal `stats.js` instead of the hashed file name (script fixed). Lighthouse mobile,
3 runs per page: performance, accessibility, best practices and SEO 100 on all five pages (LCP 0.9-1.7 s). Client IP
(R19): the stored address was the owner's public address, so `TRUSTED_PROXY` (`172.18.0.4`, the proxy on
`motorsports_net`) works; Matomo `proxy_ips` is set to the same address. The `TEST` message was deleted. **The owner
approved the content review (section 10), except for the e-mail.** Open: the day-1 resource check (runbook section 11,
owner, 19/12/2026), switching e-mail on (7.4), and the two unverified items above. M9 is therefore **deployed and
content-approved; the final close-out waits for section 11.** **Found while writing the SEO checklist (runbook 13.2):**
the old JouwWeb site is live on `www.fuji-yama-karate.be` with six addresses without trailing slash (`/`, `/karate`,
`/training`, `/kalender`, `/over-ons`, `/contact`), so the move is a replacement on the same host, not a change of address.
nginx answered `/contact` with a 301 to `http://` (no HTTPS, port lost): fixed with `absolute_redirect off;` in
`docker/nginx.conf.template` (the production `web` image must be rebuilt and re-imported), plus a new post-deploy check.
Owner decision (18/12/2026): R9 has no legacy redirects, but `/karate` (history of karate and belt colours, in the old
sitemap) would become a 404, so one permanent redirect from `/karate` to *Over ons* is an exception to R9. The seed
(`ensure_core_pages`, only when the About page is new) creates it; the live database needs it added by hand under
*Doorverwijzingen* (runbook 13.2). The sitemap keeps no `<priority>`/`<changefreq>` (search engines ignore them).

### Handover to the next agent (state after M9)

M9 is the last milestone. The owner has run the runbook through section 8 and approved the content (see the "Go-live
result" paragraph above). What remains: the owner's day-1 `docker stats` (section 11), which the agent compares with the
README limits table before recording the final approval here, and the e-mail switch-on (7.4). Never deploy,
merge or log in to the server. The material below is unchanged from M8 and still describes the code.

Read first: `AGENTS.md` (conventions and "Lessons learned"; read every M1–M8 entry before debugging), this plan
(§8 milestones, R58 workflow, §9b, §9c), `README.md` (commands, backup/restore, break-glass, "Performance and
resources"). Work one milestone at a time and stop for the owner's OK at the end (R58).

**Git state**
- M1 is on `m1-skeleton`, M2 on `m2-site-settings-pages`, M3 on `m3-training-engine`, M4 on `m4-training-home`, M5 on `m5-calendar`,
  M6 on `m6-hardening`, M7 on `m7-security-matomo`, M8 on `m8-efficiency`, M9 on `m9-go-live-prep` (each branched from the
  previous one, commits on top). M1–M8 are pushed and approved. No merge to a main branch has happened: the owner
  chooses the `<release-ref>` to deploy (runbook section 3). Never merge, push to production or deploy; push only when asked.
- The `phase-1-mockup` tag (R53) is pushed.
- `mockup/` is untouched and stays the visual and content reference. `prompt-history.txt` is the owner's: never touch it.

**Local environment (not in git)**
- M4 was built on a second development machine: `.env.local`, the MariaDB databases/user and `cms/.venv` were created
  there from scratch with new random secrets (the owner's other machine has its own). MariaDB container `mariadb` has
  databases `fujiyama` and `fujiyama_test` and user `fujiyama@%`; the password is in `.env.local` (git-ignored; never
  print or commit it). `.env.local.example` lists every variable.
- The local stack runs the M8 build (with `--profile stats` for Matomo) and was reseeded with `seed_content --confirm-reset=fujiyama` (admin =
  `INITIAL_ADMIN_EMAIL`; slots start on the seeding day; Kerstvakantie 19/12/2026–02/01/2027, juniors cancelled 06/01/2027, the real activities of the M5 status). Rebuild after code
  changes with `docker compose --env-file .env.local -f docker-compose.local.yml up -d --build`. Mail goes to Mailpit at
  <http://localhost:8025>.
- Tests: `cd cms; uv run pytest -q -p no:cacheprovider --show-capture=no` (432 pass, 1 skipped, about 3 minutes),
  `uv run ruff check .`, `uv run ruff format --check .`.

**Code map (`cms/`)**
- `core/`: `models.py` (user, `HomePage` incl. the hours kicker/heading, `AboutPage`, `HomeCard`, `Trainer`,
  `ClubPhone`, `DojoKunLine`, the site settings `ClubInformation` and `TechnicalSettings`, abstract `CorePage`),
  `bootstrap.py` (idempotent start-up, editor permissions), `content.py` (Dutch seed texts, baseline `TRAINING_SLOTS`,
  `CHRISTMAS_BREAK`, `ACTIVITIES`, `REPLACEMENTS`), `club.py` (menu and club facts), `phone.py`, `seed.py`, `forms.py` (image limits), `jobs.py`,
  `wagtail_hooks.py` (R46 guards, snippet viewsets, 2FA, menus per role, *Handleiding*, "Volgorde wijzigen"),
  `context_processors.py`, `templatetags/site.py` (`picture`, `club_json_ld`, `events_json_ld`), `admin_links.py`
  ("Bekijk op de website"), `users.py` (user viewset, forms, "Aanmelding deblokkeren"), `dashboard.py` (quick start,
  notices), `views.py` (`robots.txt`, `sitemap.xml`), management commands `compile_admin_messages` (project catalog
  `cms/locale/`) and `restore_access` (break-glass). Admin templates in `templates/core/admin/` and
  `templates/wagtailadmin/`, admin CSS and guide screenshots in `static/beheer/`.
- `contact/`: `models.py`, `forms.py`, `views.py`, `notifications.py`, `wagtail_hooks.py` ("Berichten").
- `training/`: `models.py` (groups, FAQ, `TrainingPage`, slots, closures, overrides), `schedule.py` (the engine: pure
  `resolve_window`, `load_schedule_data`, `sessions_between`), `selectors.py` (current/next/restart per group,
  `weekly_slots`, `restart_after`), `presentation.py` (view data for the home page and the Training page), `rules.py`
  (all validation, returns Dutch `Problem`s), `forms.py`, `views.py` (serialized writes, "Wijzig vanaf datum"),
  `wagtail_hooks.py` (viewsets, delete protection, dashboard warning), `clock.py` (the only place that reads the time;
  tests patch `training.clock.now`), `venue.py` (club default venue), `events.py` (visible activities for the engine, R4), `constants.py` (weekday
  names, categories, `format_date`/`format_short_date`/`format_time`/`format_hours`). `club_calendar/`: `models.py`
  (`CalendarEvent`, routable `CalendarPage`), `presentation.py` (calendar view data, reuses
  `training.presentation.session_items`/`closure_item`), `forms.py`, `wagtail_hooks.py` ("Kalender").
- Templates: `templates/{base,core,training,club_calendar,contact,errors}`; the hours partials are
  `training/_weekly_hours.html`, `_break_banner.html`, `_upcoming.html` and the shared item `_event_item.html`. `docker/nginx.conf.template` and
  `docker/proxy-cms.conf` hold the contact limiting.

**What M9 starts from**
- M9 (§8): go-live preparation. M8 is done: leaner images, gzip, measured limits (R20, README table), log rotation,
  Matomo worker cap. Nothing was tuned on the server (R53).
- **Compare in production (first real run):** `docker stats` and `cat /sys/fs/cgroup/memory.peak` of `cms`, `web`,
  `jobs`, Matomo and its archiver against the README "Limits" table (local peaks: `cms` 368.5 MiB under the worst-case
  upload, `jobs` 134 MiB, `web` 18 MiB, Matomo 183 MiB after a 600-hit burst, archiver 87 MiB; idle `cms` about 134
  MiB, `jobs` 69 MiB, `web` 3 MiB). Matomo (512m) and the archiver (256m) are the limits the formula would lower
  (256m, 128m): only do so after real data has been through them. Check `docker logs` rotation (10 MB x 3) and that
  the compressed responses pass nginx-proxy-manager unchanged (`Content-Encoding: gzip` once, never twice).
- Production prerequisites unchanged: `TRUSTED_PROXY`, the `proxy` and database networks, `MATOMO_URL`, DNS, the
  nginx-proxy-manager proxy host and access list for the Matomo installation wizard (owner steps).
- The editor usability test was run and approved (M6). The README "Backup and restore" names Matomo's database and
  volume and was tested again in M8 (database, media, ownership 10001).
- The M8 scope below is done and kept for reference.

**What M8 started from**
- M8 (§8, R62): the measured efficiency pass over the finished stack; read R62 and the M8 row first. Matomo, ALTCHA and
  the R60 checklist are in place: every gate must stay green (`pytest`, ruff, Lighthouse, the README security checklist).
- The editor usability test was run and approved (M6). The README "Backup and restore" already names Matomo's
  database and volume.
- The M7 scope below is done and kept for reference.

**What M7 started from**
- M7 (§8, R59, R60, R61): security hardening, self-hosted cookieless Matomo and ALTCHA on the contact form.
- The M6 scope below is done and kept for reference.

**What M6 started from**
- M6 (§8): hardening and quality (headers incl. the admin path, jobs, sitemap, Lighthouse and screenshots at 390/1440 px,
  simplified admin, resource measurement, README, Dutch editor guide, usability test). `/kalender/YYYY/MM/` month
  pages are indexable but not listed in `sitemap.xml` (§9c.10); the sitemap lists the five core pages.
- **Usability test (owner decision after M5):** the agent writes a Dutch test script and results form
  (`docs/usability-test.md`, no personal data). Preparation in the script: fresh seed, the owner creates an editor
  account for the editor (2FA optional, R13) and sends one test message through the public contact form. The owner
  sits with the editor at the local stack and observes without helping while the editor does six tasks: (1) add a
  period without training, (2) add an activity, (3) move one training to another time, (4) change a trainer's photo,
  (5) mark the contact message as answered, (6) change a phone number in the club information. A task passes when the
  result is correct (on the public site; for task 5 in the message list), reached without help, within 5 minutes. The
  owner records pass/fail and remarks per task in the form; the agent fixes the problems found (and updates the
  guide), the owner checks the fixes, and only then is M6 accepted. The test runs at the end of M6, after the guide
  exists; no retest with the editor is required unless the owner asks for one.
- Editor features promised in §6a/§9 and not built yet (analyst review after M5; defaults the owner may veto):
  - **"Snel aan de slag"** dashboard panel for everyone, four large buttons: *Periode zonder training toevoegen* (new
    closure), *Activiteit toevoegen* (new calendar activity), *Training verplaatsen of vervangen* (new one-off
    change), *Contactgegevens wijzigen* (club information).
  - **Dashboard alerts:** (a) for everyone, "Er staan geen activiteiten gepland" when no visible, non-cancelled
    activity falls between today and the end of next month (the default calendar window); (b) the existing M3
    warning that a group has no known next training covers "a break ends without a clear restart" (§9c.4), no
    second rule; (c) for administrators only, "E-mailmeldingen staan uit" while `SMTP_HOST` is empty (§9.4).
  - **"Bekijk op de website":** pages keep Wagtail's own live link; after saving any other item the success message
    links to the public page that shows it: slots, closures, one-off changes, groups and FAQ → Training; an
    activity → its month page `/kalender/YYYY/MM/`; trainers → Over ons; club information → Contact.
  - **"Aanmelding deblokkeren"** (§9.3, deferred since M1): a button on a user's edit screen, administrators only.
  - **Admin menu per role (owner decision after M5):** editors see exactly the §6a list (*Pagina's*, *Training*,
    *Kalender*, *Trainers*, *Veelgestelde vragen*, *Berichten*, *Afbeeldingen*, *Instellingen → Contactgegevens*)
    plus their account menu; administrators additionally *Gebruikers*, *Instellingen → Technische instellingen* and
    *Doorverwijzingen* (kept for administrators by R9), from M7 *Statistieken*. Hidden for everyone: *Workflows*,
    *Sites*, *Collecties*, *Groepen* (the two roles are fixed by start-up), *Rapporten*, *Documenten* (already hidden)
    and Wagtail's Help items ("What's new", "Editor Guide"), replaced by our own *Handleiding* item for everyone
    (§6a). Hiding is not the protection: server permissions stay as they are.
- Admin language (owner remark during the M5 review, deferred to M6's simplified admin): Wagtail's Dutch catalogs
  are complete, yet the admin looks mixed. Wagtail's Dutch keeps English jargon ("Workflows", "Sites", "Root", "LIVE",
  "Editor Guide", "Dashboard", "Error 404", "Ga naar de Wagtail admin") and mixes "u"/"je"; some values are not
  translated ("True" in the users list, "None" in page search results, the Sites list column headers); developer menus
  are visible (Workflows, Sites, Collecties, Doorverwijzingen, Rapporten, Help "What's new"/"Editor Guide", the
  documents count on the dashboard). Plan: hide menus as listed under "Admin menu per role" above (administrators keep
  *Doorverwijzingen*) and override the remaining strings with our own Dutch wording in a project `LOCALE_PATHS`
  catalog (it takes precedence over app catalogs). **Scope (owner decision after M5):** only English words and
  untranslated values the editor or administrator can see on the screens of the menu above (e.g. "Workflows",
  "Root", "LIVE", "Dashboard", "Error 404", "Ga naar de Wagtail admin"). Rendered values such as "True"/"None" are
  not catalog strings: show them as "Ja"/"Nee" or an empty cell through a custom listing column or template override.
  Wagtail's own "u" texts stay as they are, our own texts keep "je". Keep the list in the catalog small and re-check
  it at every Wagtail upgrade (a test renders the main admin screens per role and fails on the listed English words
  as whole words in the visible text).
- SEO fields (owner remark during the M5 review, an M2 gap moved to M6): the Promote tab of the five pages is empty.
  §9c ("Social/SEO metadata") says the search description is prefilled from the mock-up, but `seed_content` leaves
  `seo_title`/`search_description` blank, so every page falls back to the generic description in `base.html`. Seed
  them from the mock-up's `<title>`/`<meta name="description">` (Home's longer title "Shotokan karate voor jong en
  oud"; descriptions of all five pages), give the fields Dutch help texts, and test the rendered `<title>`,
  `description` and `og:` tags per page.
- Do not recompute hours or calendar entries anywhere else: home, Training and Kalender all follow the engine.
- Club facts stay in `ClubInformation`/`ClubPhone`; never hard-code them in templates.

**Open items carried over**
- Not verified: real client IP behind nginx-proxy-manager, production MariaDB capabilities, Lighthouse on the
  production host, real SMTP delivery, the editor usability test (M6).
- Done in M6: static nginx error pages and the "Aanmelding deblokkeren" view (§9.3). Deferred: full R42 device-guard
  coverage goes into the M7 authorisation audit (R60). Trainers and FAQ items stay without revisions (R15, owner
  decision after M5).
- Ask the owner one question at a time for any product, content or data-model decision not settled in the plan.
- The plan has M7 (security hardening, R60, and self-hosted cookieless Matomo, R59), M8 (efficiency and performance,
  R62) and go-live is M9. M7 and M8 are built; do not add a third-party origin beyond the approved Matomo (R59).

## 9. Original owner questions (answered)

1. **CMS:** ~~Wagtail or Umbraco?~~ **Answered: Wagtail**, provided it deploys with Docker on an Ubuntu host. It does:
   Linux container (Python slim image, gunicorn, non-root), no Windows dependency.
2. **Database:** ~~shared MariaDB or dedicated?~~ **Answered: shared MariaDB**, new database `fujiyama` with its own
   dedicated user limited to that database (same pattern as the `moviedb` and motorsports databases). The password
   comes from the environment only (`FUJIYAMA_DB_PASSWORD`), never from the repo.
3. **Editors:** ~~who edits?~~ **Answered: option B.** One administrator plus editor accounts (about 4–5 people in
   total). Editors can change content, schedule, calendar and club information and publish, but cannot manage users, other users' 2FA
   or technical settings (R2). Accounts are created by administrators (any administrator can create other
   administrators, R13); no public registration. The revision history shows who changed what.
   - **Password login protection (R39):** five failed password authentications block the **IP/e-mail combination**
     for 15 minutes. A successful sign-in resets its counter; 15 minutes without failures also expires an incomplete
     counter. Attempts made while blocked **do not extend** the block. Other accounts on the same IP and the same
     account on another IP are separate combinations. Verification codes retain the OTP package's own throttling.
   - Use `AXES_FAILURE_LIMIT=5`, `AXES_COOLOFF_TIME=timedelta(minutes=15)`,
     `AXES_LOCKOUT_PARAMETERS=[["ip_address", "username"]]`, `AXES_RESET_ON_SUCCESS=True`,
     `AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT=False` and `AXES_USE_ATTEMPT_EXPIRATION=False`.
     Keep `AXES_ONLY_ADMIN_SITE=False`: that option targets Django's admin, not Wagtail. Use the database handler;
     no rolling-window or progressive-tier policy.
   - **One combination, one expiry:** share the login's canonical account e-mail with Axes, not raw submitted casing.
     Use a small `AxesDatabaseHandler` subclass that normalises its failure-record `request.axes_user_agent` to a
     constant before delegating to the base handler. The stock handler creates separate failure rows per user agent,
     whose different expiry times can otherwise shorten a combined lockout. Do not modify the actual request header
     or add a separate lockout model/service. Mask usernames/e-mail, IPs, passwords and OTP values in Axes logging.
   - Show HTTP 429 with a Dutch message such as "Te veel mislukte aanmeldingen. Probeer later opnieuw of vraag een
     administrator om hulp." Add **"Aanmelding deblokkeren"** to the administrator's user-management view: a
     CSRF-protected POST calls `axes.utils.reset(username=<canonical account e-mail>)` for the selected existing
     account, clearing its blocks across IPs but not other accounts. Require an authenticated, 2FA-verified
     administrator on the server; never call the reset API with an empty username (that could reset everyone).
     No separate Django admin interface.
   - Test the fifth failure, a correct password while blocked, expiry after 15 minutes, no extension from blocked
     attempts, success reset, casing/user-agent variations, independent combinations and administrator-only reset.
     Verified against Axes 9.0's [database handler](https://raw.githubusercontent.com/jazzband/django-axes/9.0.0/axes/handlers/database.py)
     and [reset API](https://raw.githubusercontent.com/jazzband/django-axes/9.0.0/axes/utils.py).
4. **Contact form e-mail:** ~~how?~~ **Answered: option C** (e-mail and storage in the admin). Recipient: the club
   e-mail address in site settings, initially `info@fuji-yama-karate.be` (R26). Editors can change this address in one
   place; notifications follow that configured address, not a separate hard-coded or environment-based recipient.
   **No SMTP account yet**, so for now:
   - Every accepted message is **saved before any SMTP attempt**, under *Berichten* (name, e-mail, text, date, status
     *Nieuw / Beantwoord*). Disabled or failing SMTP never loses or deletes the message.
   - The same list provides the notification overview: an *E-mailmelding* column/filter and delivery details
     (status, attempt count, last attempt, next retry, sent timestamp). Message content is stored once; notification
     metadata is kept with the message, not in a second inbox (R27).
   - The dashboard shows a prominent panel "Nieuwe berichten (n)" and the menu item carries a new-message badge, so
     the editor sees new requests at once after logging in.
   - Visible to administrators and editors (they are the club's contact people); a "Beantwoorden" button opens the
     visitor's address in the mail client.
   - Messages are deleted automatically after 12 months (privacy), configurable. Message text is never logged.
   - E-mail sending is built behind a setting; when SMTP details exist (host, port, user, password as environment
     variables) it is switched on without code changes. Until then the site works and mail is skipped with a warning
     on the dashboard ("E-mailmeldingen staan uit").
   - Enabling SMTP starts notifications for **new submissions only**. Historical messages received while SMTP was
     disabled stay in *Berichten* with their notification status unchanged; they are not queued or sent automatically
     (R28).
   - If sending fails **after the message is saved**, the visitor still sees the normal thank-you message (which
     confirms receipt, not e-mail delivery). The administrator sees a warning. There are three automatic retries,
     scheduled five minutes apart through `jobs`; after those fail, an administrator can retry manually. Saving the
     message itself failing is an error, never a thank-you response (R27).
   - Development uses a local mail catcher, so the flow is testable without a real account.
   - Later option: SMTP can be your mail host, or a free-tier transactional service; we decide when you are ready.
5. **Location:** ~~school or sports hall?~~ **Answered: option B.** The default location for all trainings and events is
   "Sporthal Sint-Laurens, Vrije Basisschool Sint-Laurens, Dr. Jules Persynplein 5, 9185 Lochristi (Wachtebeke)" (stored
   once in the site settings, prefilled in every form; Wachtebeke merged into Lochristi but kept postcode 9185, owner
   decision during M5). In rare cases a slot, override or event can enter another location,
   which is then shown instead (with a map link). The mock-up's school-only wording on the Training page is adjusted
   to mention the sporthal. A default-location change does not rewrite saved activities/one-offs (R45).
6. **Closures per group:** ~~needed?~~ **Answered: A.** A closure applies to all groups by default; the editor can
   untick a group (e.g. only Junioren off). The public text then names the affected group.
7. **Calendar:** ~~list or grid?~~ **Answered: A (list per month).**
   - The default view "Komende activiteiten" is a **rolling window**: from today to the **end of the next calendar
     month** (on 29/11 it shows everything up to 31/12; on 01/12 up to 31/01), so a month ahead is always visible. It is
     **not paged** (R3): "Toon meer" adds one more month per click, up to 12 months ahead. Empty month: a friendly
     message.
   - The month selector (previous/next, month/year dropdown) and the archive of past months work as described in §5.2.
   - Calendar exports, downloads and subscriptions are **removed entirely** (R35). The website calendar remains.
8. **Past events:** ~~keep or hide?~~ **Answered: A.** Kept forever and browsable through the month selector (archive).
   Past calendar activities remain editable for deliberate corrections, with revision history (R31); archive
   retention does not make their content read-only.
9. **Content:** ~~who writes it?~~ **Answered: A.** The owner supplies the real content before go-live. The CMS is
   seeded with the mockup content by the `seed_content` command. **Superseded by R11:** no sample flag, badge, filter
   or bulk action; seeded content is ordinary content that editors or the administrator edit or delete. Invented events
   are never seeded (owner decision during the M5 review: no invented activities, `--sample-events` was removed). Go-live checklist (M9): the owner reviews all content.
10. **Hosting URL and old links:** ~~which?~~ **Answered: A.** Until final approval everything runs on
    `fuji-yama.dalion.eu`. At go-live the site moves to `www.fuji-yama-karate.be`, with the dalion.eu name redirecting
    to it. **Superseded by R9:** no redirects of old JouwWeb paths (the legacy site is not hosted). The owner controls
    the host names. **The DNS/hosting migration itself is out of scope for this plan**; the plan only
    delivers what it needs: `SITE_URL`-driven absolute URLs and `ALLOWED_HOSTS`/CSRF trusted origins
    configurable per environment (so the switch is a configuration change, not a code change).
11. **Admin hardening:** ~~2FA?~~ **Answered: A.** Authenticator-app two-factor login is **required for the
    administrator** and **optional for editors** (who sign in with e-mail and password; a friendly "Beveilig je account"
    prompt explains how to enable it). Login throttling and strong-password rules apply to everyone. Password reset by
    e-mail needs SMTP (question 4); until then the administrator resets passwords manually from the user screen.
    **Implementation (checked):** Wagtail itself (current 8.1, LTS 7.4) has no built-in MFA in its release notes or
    settings docs. Use the maintained `wagtail-2fa` package (django-otp TOTP; declares support for Wagtail 7 and 8,
    Django 5.2/6.0; the baseline is Wagtail 7.4 LTS / Django 5.2 LTS, R1). Set `WAGTAIL_2FA_REQUIRED=True` with
    `VerifyUserPermissionsMiddleware` to require 2FA for administrators while editors remain optional (R13).
    The package supplies enrolment and own-device management. Add explicit server-side guards for other-user device
    access/reset (R42), Dutch labels and the separate password-login throttling (R39); do not assume hidden controls
    or the package defaults enforce the complete site policy.
    Recovery: a 2FA-verified administrator can reset another user's device; keep a documented break-glass procedure (`manage.py` in the
    container) for the administrator account.
    **Admin address:** the admin lives on a path of the same host name (`https://<site>/beheer/`), not a separate DNS
    name; see §3.

## 9a. Status

All 11 original questions and the final seven owner decisions are answered. Accepted refinements through R61 are
recorded in §9b and merged above; §9c closes the technical specification gaps. **Ready for implementation; no product
decisions remain.** Deployment preflight (M1), editor usability acceptance (M6), the security review and the Matomo
set-up (M7), the efficiency pass (M8) and content/go-live approval (M9) must still be performed during implementation; do not report them as
already passed.

## 9b. Analyst review: decisions

| # | Topic | Decision |
|---|-------|----------|
| R1 | Version baseline | **Wagtail 7.4 LTS** (security support until 02/11/2027), **Django 5.2 LTS**, **Python 3.13** (slim image, pinned), `wagtail-2fa` 2.x, MariaDB 10.5+ (local is 12.3.3; verify the production version in M1). Pin exact versions in a lock file. A planned upgrade to Wagtail 8.3 LTS (due 04/05/2027, supported until 11/2028) is a separate task after go-live, one feature release at a time. Django 6.1 is excluded from this baseline: `wagtail-2fa` advertises Django 5.2/6.0 compatibility, not verified 6.1 support. |
| R2 | Editor permissions | **Editors** can change content, schedule, calendar, trainers, FAQ, messages **and the club information** (contact details, address, default location, Facebook link, "Gratis proefles" button, footer text). They can manage their **own** authenticator (R42). **Only administrators** manage users, other users' 2FA resets and technical settings (SMTP, message retention period). This replaces "cannot manage users or settings" in §9.3 and §6. |
| R3 | Calendar window | The default view "Komende activiteiten" runs from today (including closures already running) to the end of the next calendar month. Activities have one date (R40). **No paging and no page-size selector.** A plain link "Toon meer" (`?maanden=N`, works without JavaScript) adds **one more month per click**, up to a maximum of 12 months ahead (end of the 12th month after the current one; the link then disappears). Calendar entries stay grouped under month headings; a month without entries shows "Geen activiteiten gepland". The month selector, shareable `/kalender/YYYY/MM/` URLs and the archive of past months stay. This replaces the paging and "10/25" text in §5.2 and §9.7. |
| R4 | Replacement vs event | A `SessionOverride` is self-contained (kind, title, category from the same dropdown as events, optional time pair, location and text); the optional link to `CalendarEvent` (§4.1) is **removed**. A replaced slot is never shown as a regular training. A replacement appears on the Training page and, automatically, in the calendar. **Group-aware precedence rule:** if a visible `CalendarEvent` exists on the **same date with the same start time**, the event wins **only for the groups it covers** (its title, time, location and text are shown, also in "Komende trainingen" and the home page). The replacement retains its own details for the other groups, and its calendar entry is limited to those remaining groups; it is hidden completely only when none remain. Disjoint audiences do not supersede each other. Different start times: both are shown. All activities now require a start (R43). The rule only dedupes the replacement's entry; it never hides a regular, unreplaced training. This is a very rare edge case, handled using the existing group selection. Implemented once, in the shared schedule/calendar function, with unit tests for identical, partially overlapping and disjoint audiences. |
| R5 | Audience (groups) | `CalendarEvent`, `ClosurePeriod` and `SessionOverride` all get the same "Voor wie?" field: a selection of training groups (`TrainingGroup`, at least one), **all groups ticked by default** (about 99% of cases). Unticking a group limits the item to the others; the public pages then show a badge or text naming the groups the item applies to (e.g. "Senioren"), never the groups it leaves out; a training that some groups miss while others still train is shown as a neutral "Beperkte training" for the groups that train, not as red "Geen training" (owner decision, M4 review). A `SessionOverride` is **one record per date**, not per slot: it applies to every slot of the selected groups on that date (all slots of a group on that day are affected). Validation: at least one selected group must have a slot on that date (otherwise "Op deze dag is er geen training voor de gekozen groep"). Because the slot is no longer chosen, the editor normally picks the date from a list of real upcoming training dates (§6b), and the groups default to everyone who trains that day. Historical corrections also offer a past-date picker (R38). The precedence rule (R4) resolves matching events per group: groups outside the event's audience retain their replacement; only a replacement with no remaining groups is hidden completely. |
| R6 | Closures vs overrides and events | Order in the engine: slots → closures remove sessions → overrides apply to what remains. An override cannot sit on a date inside a closure for the same groups; the form says "Deze datum valt in een periode zonder training (<titel>). Voeg een activiteit toe in de kalender." **Calendar events are independent of closures** and may fall inside a break (yearly barbecue, a refresher training outside the season); no validation blocks them. The **restart date** is computed per group: the first slot occurrence after the closure's last day that is not cancelled by an override; one-off events never count. The banner names a group only when restart dates differ between groups. |
| R7 | Scheduled jobs and backups | A small **`jobs` service** in both compose files, built from the same image as `cms` (same hardening: non-root, read-only, limits). Use the supervised Python `run_jobs` loop specified in §9c.3, not an additional scheduler dependency/service (Matomo's own archiving sidecar from M7, R59, is separate). Run message purge and `clearsessions` daily, due contact-notification retries every minute (R27), and expired-login-attempt cleanup daily. No `publish_scheduled`: scheduled publication and expiry are switched off on the pages (R46, `settings_panels = []`) and snippets have no drafts (R15), so there is nothing to publish on a schedule (analyst review after M5). Results are counts/error codes only, never message content. **Backups are out of scope**: the owner runs a PowerShell Core script on the Ubuntu host from host cron. Document database `fujiyama` (`--single-transaction` dump), fixed media volume `fuji-yama_media`, from M7 also the `matomo` database and its volume (R59), and restore steps. R49's destructive reset requires a backup warning; it is not a backup/restore feature. |
| R8 | Privacy notice | A short **editable, static** Dutch notice under the contact form, prefilled with: "We gebruiken je gegevens enkel om je vraag te beantwoorden en bewaren ze maximaal 12 maanden." The complete text is a field on the Contact page, with an optional link. **No automatic generation or synchronisation with the retention setting** (R37); update the wording manually if that setting changes. No sixth page and no consent checkbox. The site sets no tracking or analytics cookies, so no cookie banner; only functional cookies (CSRF; admin session) exist. Visit statistics (R59) are cookieless and anonymised, so this stays true; the notice gets one sentence about them. |
| R9 | Public URLs and redirects | `/`, `/training/`, `/kalender/`, `/kalender/YYYY/MM/`, `/over-ons/`, `/contact/`, `/sitemap.xml`, `/robots.txt` (admin `/beheer/`). Paths without a trailing slash redirect automatically. **No legacy redirects** from the JouwWeb site (the old site is not kept, and the mock-up `.html` names were never public), **except `/karate` → `/over-ons/`** (owner decision 18/12/2026, to avoid a 404 for an address in the old sitemap; created by the seed, see the M9 status). `/karate` is otherwise dropped. The redirects module of Wagtail stays available to the administrator for future needs. This replaces the old-link sentences in §7 and §9.10. |
| R10 | Hosting on JouwWeb | **Not feasible** (checked): JouwWeb/Webador is a closed drag-and-drop builder without server code, database, templates or API connections; custom HTML/embed (Pro plan) only allows third-party widgets, and there is no recurring-schedule logic, editor roles or 2FA. Hosting stays on the Docker/Ubuntu server. Go-live checklist item (M9, outside this plan's scope): check where the domain `fuji-yama-karate.be` is registered and where the `info@` mailbox lives (the JouwWeb Pro plan includes one mailbox; `www` currently CNAMEs to `website-rendering.jouwweb.nl`), so cancelling JouwWeb does not remove them. |
| R11 | Sample content | **No sample-flag machinery**: no "voorbeeld" checkbox or badge, no "Toon voorbeelden" filter, no bulk "Verwijder alle voorbeelden", no dashboard warning, no "Dit is echte inhoud" tick. This replaces §9.9's flagging mechanics and the §8 M9 "no sample items left" check. Seeding is an explicit **full-reset** management command (`seed_content --confirm-reset=fujiyama`, R49), not a preserving/idempotent merge. It recreates club facts and mock-up texts (groups, slots, site settings, page content, trainers, FAQ); no invented calendar events are seeded (owner decision during the M5 review: no invented activities, `--sample-events` was removed). Seeded content is ordinary content that editors or administrators edit or delete. M9 remains a manual owner content review. The mock-up keeps its sample badge. |
| R12 | "Volgende training" (home) | One line **per group**, e.g. "Senioren: woensdag 16/12, 19:30 – 21:00". A session already in progress stays highlighted as **"Nu training — tot 21:00"** until it ends, then the next session is shown (R29). Cancelled and closed dates are skipped; a changed time shows the new time with a note; a replacement shows its title (e.g. "Gordelexamen, zaterdag 23/01, 10:00", the winning event per R4), including while it is in progress. During a break the line reads "Hervatting op woensdag 6 januari" (restart date per R6). Groups with the same current or next training may be shown as one line. Computed by the shared schedule function. |
| R13 | Accounts | Custom user model with the **e-mail address as login name**, created in M1 (cannot be changed later); Dutch labels. Roles: **Administrator** (Wagtail superuser) and **Redacteur** (group, no user or technical-settings permissions). **Any administrator can create other administrators and editors**; there is no public registration. 2FA is required for every administrator (via `wagtail-2fa`) and optional for editors. Everyone manages their own authenticator; only 2FA-verified administrators can reset other users' devices (R42). Enforce the required/optional policy with `WAGTAIL_2FA_REQUIRED=True` and `wagtail_2fa.middleware.VerifyUserPermissionsMiddleware`; editors do not receive the permission that makes 2FA mandatory. The package's default `False` does not enforce the required-administrator policy. Recommend at least two administrators so nobody is locked out; the documented break-glass `manage.py` procedure remains. |
| R14 | Contact form | Custom `ContactMessage` model (name, e-mail, message, received at, status *Nieuw / Beantwoord*, notification metadata from R27) and a normal Django form on the Contact page; **not** Wagtail's form builder. Protection/limits are fixed in R48. Retention (default 12 months) is administrator-only; the daily job purges message and notification metadata together. Never log message content. *Berichten* has a badge counting **Nieuw**, dashboard panel, "Beantwoorden" mailto button, manual *Beantwoord* tick and notification overview. Opening a message does not mark it answered; no additional read-tracking state. E-mail uses SMTP environment variables, with the club contact address as recipient (R26). |
| R15 | Drafts and revisions | **Pages** (Home, Training, Kalender, Over ons, Contact) have drafts, optional preview and revisions (R47). **Events, slots, closures and overrides** have revisions but no drafts or preview; events have a visibility checkbox. **Trainers and FAQ items** have no revisions, drafts or preview (owner decision after M5): changes are saved directly and deletion asks for confirmation. Use `RevisionMixin` and Dutch snippet admin. Models with group selections use `ClusterableModel` and `ParentalManyToManyField`, preserving groups in revisions. Restores must obey current validation, including R30 historical protection and valid related-object references; revisions never bypass those rules. Past events, closures and overrides remain editable (R31, R38). Deletion has normal confirmation, not deleted-record recovery; the explicit full reset erases revisions too (R49). |
| R16 | CSP and headers | Public pages keep the strict CSP of `docker/security-headers.conf` (set by nginx). **No nonce**: JSON-LD (`application/ld+json`) is not executed, so it needs none (this replaces "nonce-based" in §7). The Wagtail userbar is **not** rendered on public pages. `/beheer/` gets its own nginx header block: a relaxed CSP as Wagtail's admin needs (tested, no third-party origins), `frame-ancestors 'self'` and `X-Frame-Options: SAMEORIGIN` so the admin preview frame works. Django does not set the headers nginx sets; Django keeps secure-cookie settings. |
| R17 | Throttling | `django-axes` 9.x for password logins: **five failures → 15-minute block per IP/canonical e-mail combination**, successful sign-in resets the counter, blocked attempts do not extend the block, and an administrator can unlock earlier (R39, implementation details in §9.3). Dutch lockout response, persisted database counters and server-side administrator-only reset. OTP keeps its own throttling. The nginx rate limit on the login URL remains a separate transport safeguard, not a replacement for the combination-based counter. Client IP handling: see R19. |
| R18 | Caching | **No nginx micro-cache** at first (CSRF tokens and the time-relative "Volgende training" conflict with it). Static files are hashed (`ManifestStaticFilesStorage`) with long cache lifetimes. Add caching only if measurements (Lighthouse, load) require it, and then never for `/beheer/`, the contact page or logged-in users. |
| R19 | Real client IP | Chain: visitor → nginx-proxy-manager (appends `X-Forwarded-For`) → `web` → gunicorn. Trust **only the actual nginx-proxy-manager alias/IP** through `set_real_ip_from`, never all private ranges. Use `real_ip_header X-Forwarded-For` and `real_ip_recursive on`; overwrite `X-Real-IP` and `X-Forwarded-For` with `$remote_addr`. Trust forwarded HTTPS only from that same proxy peer; otherwise use the actual HTTP scheme. Django/Axes reads only `X-Real-IP` (`AXES_IPWARE_META_PRECEDENCE_ORDER=("HTTP_X_REAL_IP",)`, install the pinned Axes `ipware` extra) and `SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https")`. `cms` joins `db` for SQL but binds HTTP only to its `internal` address and loopback (§9c.1), never its DB-network address or a published port. Test real visitor IP, forged headers, private-address visitors and blocked direct DB-network HTTP. Axes records the visitor IP; contact limiting uses nginx's per-IP state, without adding visitor IP to `ContactMessage`. |
| R20 | Resources | Limits from the M8 measurement (R62; peaks read from the cgroup counters, formula in §9c.11 section 5): `cms` 480 MB, gunicorn 2 workers, pids 64; `web` 64 MB, pids 64; `jobs` 192 MB, pids 64; `mailpit` (local only) 128 MB; Matomo 512 MB and its archiver 256 MB, both pids 64 (R59). The starting values were `cms` 512 MB / 256, `web` 96 MB / 64, `jobs` 192 MB / 128, Matomo 512 MB / 256. Explicit `tmpfs` sizes (`cms` 64m, `jobs` 16m, `web` 32m) and `json-file` log rotation (10 MB x 3) on every service. Deviations from the formula (web, mailpit, Matomo, archiver) are explained in the README table. HTTP healthcheck (`/healthz` view, no `manage.py` spawn). |
| R21 | Images | JPEG, PNG or WebP, max **5 MiB**, width and height each at most 4000 px; per-use alt required or an explicit decorative choice. WebP renditions with JPEG fallback for JPEG originals and **PNG fallback for PNG/WebP originals**, preserving transparency. Use native responsive picture/rendition tags, explicit dimensions and lazy loading below the fold. Upload validation, reference safety and paired-photo fidelity: §9c.6. |
| R22 | Pages and menu | Five singleton types: **Home is `Site.root_page`; Training, Kalender, Over ons and Contact are its four fixed children**, with no children beneath them. No extra pages or reorderable sections. Editors cannot create/move/delete/re-slug or unpublish them (R46); enforce direct/bulk and scheduled-expiry restrictions on the server, not only hidden controls. Standard Wagtail Edit/Publish permissions do not supply this protection. Keep fixed Dutch menu labels and public slugs; use page URLs for links. Calendar month URLs use `RoutablePageMixin`. |
| R23 | Separate new site | `mockup/` is **never modified**. The new site lives in `cms/` (plus new `Dockerfile`, compose files and `docker/`); CSS, fonts, icons and seed photos are copied once into `cms/` (`cms/static/`, `cms/seed/`), so nothing reads `mockup/` at build or seed time. The old mock-up `Dockerfile`, `docker-compose.yml` and `docker/` are replaced in M1 (git history keeps them). The mock-up stays previewable with `python -m http.server`. |
| R24 | Startup and misc | Migrations run in the `cms` entrypoint under a MariaDB `GET_LOCK`; `web` and `jobs` wait for `cms` to be healthy. The first administrator comes from environment variables and must change the password at first login. `TIME_ZONE = Europe/Brussels`, `USE_TZ = True`, `LANGUAGE_CODE = nl-be` with the Dutch Wagtail admin. |
| R25 | Scope cuts | Not in phase 2: category filter and "show regular trainings" toggle on the calendar (regular trainings are always shown as quiet rows, owner decision M5 review), screencasts per task (§6a: the Dutch editor guide with screenshots stays), a 7-column month grid, calendar exports/downloads/subscriptions (R35), multi-day activities (R40). |
| R26 | Contact notification recipient | Contact-form notifications use the **club contact e-mail in site settings** as their recipient. Editors maintain that address once for the public contact details and notification delivery. There is no separate notification-recipient setting or hard-coded recipient. SMTP credentials and sender configuration remain administrator-controlled environment settings; changing the contact address does not change them. |
| R27 | Notification failure and overview | **Commit the contact message before attempting SMTP.** Persist notification state on `ContactMessage`: `notification_status` (`disabled`, `pending`, `sent`, `failed`), attempt count, last-attempt time, next-attempt time, sent time and a sanitized last-error code. *Berichten* is the single overview for administrators and editors: show *E-mailmelding* as a column/filter, with these details on the message. *Nieuw / Beantwoord* is independent of delivery. SMTP disabled means *Uitgeschakeld*, no attempt and no automatic retry; the message is still saved. If SMTP fails, keep the saved message and visitor thank-you response, warn the administrator immediately, and schedule **three automatic retries, five minutes apart** (one initial attempt plus three retries). `jobs` processes due retries; persisted state survives restarts and prevents already-successful messages being resent. Exhaustion means *Verzenden mislukt*; an administrator can use *Probeer opnieuw* to start another bounded attempt cycle when SMTP is enabled. Use Django mail with `fail_silently=False`; handle expected SMTP/connection failures explicitly and treat a zero send count as failure. Never log content, addresses, credentials or raw SMTP error text. *Verstuurd* means accepted by the SMTP server, not guaranteed inbox delivery or reading. A database-save failure must show an error, not success. No extra service or separate notification inbox. |
| R28 | Enabling SMTP | **Notify new submissions only; do not send historical messages when SMTP is enabled.** Messages received while SMTP was disabled remain in *Berichten* with `notification_status=disabled`; activation never converts them to pending notifications. No automatic backlog mailing or bulk historical-send feature. Notification state is assigned when a submission is accepted, based on whether SMTP is enabled then. Test that activation leaves historical messages untouched while new submissions trigger notifications. |
| R29 | Training in progress | The home-page highlight prefers a **current session** over a future one, independently per group. With known effective start/end times, a session is current when `start <= now < end`, using `Europe/Brussels`; show **"Nu training — tot HH:MM"** (and retain the activity title for a replacement). At its exact end time it is no longer current, and the highlight selects the next non-cancelled session. Use effective times after overrides and R4 precedence, never the original times of a changed session. Closed and cancelled sessions cannot be current. Resolve this on each server-rendered request; no JavaScript or automatic browser refresh is required. Test before start, exact start, during, exact end, changed times and cancellation. |
| R30 | Permanent hours changes and history | **Do not change historical weekly schedule data.** Provide one **"Wijzig vanaf datum"** action: the editor enters the new weekday/hours and effective date; the CMS sets the old slot's `active_until` to the previous day and creates a replacement with `active_from` equal to that date. Keep the old weekday/hours unchanged; inherit the group, unchanged fields and any existing end-of-validity date. The effective date must be today or later and cannot alter an already-started session on that date, using `Europe/Brussels`. Validate both resulting intervals, same-group overlaps and dependent future schedule constraints before committing; save both records in one transaction with revisions attributed to the editor. The old schedule remains in force until the chosen date. No manual two-record bookkeeping. All admin create/edit/delete/restore paths must preserve past weekly schedule occurrences; deleting an old slot or restoring old hours is not a bypass. Reject unsafe changes with a Dutch explanation, never silently modify historical data or dependent records. Test unchanged past occurrences, the effective-date boundary, future change, rejected backdating and rejected historical deletion/restoration. |
| R31 | Past calendar corrections | **Past `CalendarEvent` records remain editable with revision history**, using the same form and fields as future events. Editors can deliberately correct mistakes; do not add a read-only rule just because the date has passed. Archive retention means no automatic expiry, not immutable event content. These edits do not modify stored historical recurring training hours, which remain protected by R30. Test saving a past event, creating a revision and leaving recurring slot data unchanged. |
| R32 | Multi-month closures and summer break | A closure appears **once per overlapping visible month**, displaying the full, unclipped date range. Apply the normal visibility/window rules first; do not add headings outside the requested window. The club's summer break is usually **around 20 June to 10 September**, spanning four calendar months; these are approximate examples, not fixed annual dates. Editors enter one closure with the actual dates for each year, never one item per month. Test a June–September closure, a window starting during that closure and month/archive views. The former multi-day activity requirement is removed by R40. **Owner decision (M5 review):** the default view "Komende activiteiten" (several months) shows a closure only **once**, under the first visible month it overlaps; a single month view still shows it in that month. Its date block shows the first and the last day ("za 19 dec t/m za 2 jan"). |
| R33 | Cancelled calendar activities | Add a **"Geannuleerd" checkbox** to `CalendarEvent` (default off), separate from visibility. A cancelled real activity remains visible with an explicit **"Geannuleerd"** label in upcoming, month and archive views; use the existing description to explain the cancellation if needed. Unchecking the box restores its planned status with another revision. Under R4, a visible cancelled event still wins over a matching replacement for its covered groups: that replacement becomes cancelled, is skipped by the home-page current/next highlight and never revives the original training. Unreplaced regular trainings are unaffected. Test public cancellation labels, restoration, group-aware precedence and skipping cancelled replacements on the home page. |
| R34 | Withdrawn decision | Superseded by R35; no implementation work. |
| R35 | Calendar export feature removed | **The owner withdrew the entire calendar-feed feature**, not merely its advanced edge cases. No `.ics` endpoint, `icalendar` dependency, export/download/subscription UI, feed-identity or removal-tracking model, associated fields/migrations, scheduled work, tests or editor documentation. Earlier approval of internal tracking is also withdrawn. The calendar is available on the website only; month navigation, multi-month entries, revisions and public "Geannuleerd" labels remain. This supersedes the former export requirements throughout the plan, including R24 and R34. Do not implement or automatically defer this feature to a later milestone. |
| R36 | Fixed sections, variable trainers | Preserve the mock-up's **fixed page sections and order**; expose text, photos and structured list items as labelled fields, not an unrestricted page builder. Already agreed dynamic schedule/calendar/contact components remain. Remove the unplanned Home trainers teaser. **The trainer count is variable**: editors can add, remove and reorder cards in the Over ons trainers section; do not require or cap it at the four seeded trainers. Reuse the mock-up's responsive `.team` grid for any list length. FAQ items also remain a managed list; this does not make page sections reorderable. Keep the three Home audience cards and five Dojo Kun rules as in the mock-up. Test adding/removing trainers without changing section order and verify the grid at 390/1440 px. |
| R37 | Static privacy text | **Keep it simple: the privacy notice is fully editable static text on the Contact page.** Do not generate a core paragraph, insert retention placeholders or automatically rewrite it when settings change. The administrator-only retention setting still controls actual message deletion, independently of this text. Keeping the notice accurate is a manual content task; explain this in the Dutch editor guide. The existing default notice and optional link remain (R8). |
| R38 | Past break and override corrections | **Editors may add, edit or remove past `ClosurePeriod` and `SessionOverride` records to correct mistakes**, just as they can correct past calendar activities. Do not reject a correction solely because its date has passed. The override date control must support historical dates and still validate actual stored training slots, group selection and closure conflicts (R5, R6); the upcoming-date list remains the default for normal changes. Edits and revision restores follow R15 and the same validation; deletion uses the normal confirmation, without an additional deleted-record recovery feature. Calendar entries are recomputed from the corrected records, never copied into events. **Historical recurring weekly hours remain protected** (R30). Test creating, editing and deleting past breaks/overrides, revision restoration including groups, and unchanged historical slot data. |
| R39 | Password lockout policy | **Five incorrect password attempts trigger a 15-minute block for that IP/e-mail combination.** Successful sign-ins reset the counter; administrators can unlock an account earlier. Do not extend a block when someone retries during it. Use canonical account identity and one failure-record expiry per combination, irrespective of submitted e-mail casing or browser/user agent (§9.3). Persist counters in MariaDB; no new service. Return a clear Dutch lockout response and expose reset only to 2FA-verified administrators. OTP verification retains its separate native protection. |
| R40 | Single-day activities | **The club has no multi-day activities.** `CalendarEvent` has one `date`, required start and optional same-date end (R43); no event end date, multi-day activity UI or recurrence machinery. This removes the former multi-day event requirements from R3/R32 and the milestones. **Training breaks are different:** `ClosurePeriod` retains start/end dates and multi-month presentation, including June–September summer breaks. Seed ordinary activities with one date; breaks are closures, not multi-day events. Verify an activity appears only in its date's month while a June–September closure appears in all four overlapping visible months. |
| R41 | No-training entries have one source | **Remove "vakantie/geen training" from manual activity categories**, including the shared category dropdown for replacement activities. The remaining choices are *gordelexamen*, *open training*, *clubfeest* and *andere*. Periods without training are entered under **Training**, as `ClosurePeriod` or a cancelled `SessionOverride`, and appear automatically in the calendar. Preserve their derived public "geen training" labels; do not remove breaks from the calendar. Validate the four allowed manual categories on the server; do not silently convert an activity into a closure. Cancelling a real calendar activity still uses its "Geannuleerd" checkbox (R33). Test rejected no-training categories for events/replacements and preserved derived break/cancellation entries. |
| R42 | Own authenticator management | **Editors may set up, rename or remove their own authenticator. Only 2FA-verified administrators may list/reset/remove other users' devices.** Use the account menu with Dutch labels and the package's owner-scoped enrolment/management views, adding server-side role/ownership guards where needed. Do not rely only on hidden buttons or a generic user-change permission. Initial own-device enrolment is allowed before verification; managing an already-configured authenticator requires the existing OTP verification. An editor who loses access asks an administrator for a reset. Removing an editor's last device makes their 2FA optional again; removing an administrator's last device must still force re-enrolment before admin content is accessible (R13). Test own management, denied cross-user URLs/actions, verified-administrator reset and mandatory administrator re-enrolment. |
| R43 | Activity times | **Every calendar activity requires a start time; date-only activities are not allowed. End time is optional.** An entered end must be strictly later than the start on the same date; no overnight handling. Use date/time fields and Dutch errors, never strings. A missing end remains unknown, including when the event wins over a replacement; do not invent an end or display an in-progress/until claim. Test missing start, start-only acceptance, valid end and equal/earlier end rejection. |
| R44 | Replacement hours | **A replacement keeps the normal hours on its date unless explicitly changed.** Both new start and end are required when changing hours; end must follow start on that date. Kind *changed time* always requires the pair. Kind *cancelled* needs neither. Default replacement hours are per affected slot, not guessed from another group/slot. Validate hidden/inapplicable fields rather than silently accepting stale values. |
| R45 | Default venue propagation | **No silent updating of saved activities or one-off changes when the club default changes.** Save the announced/default location snapshot with those records; deliberate edits may change it. New records use the new default. Recurring slots using the default follow the current value; explicit slot locations remain unchanged. Preserve per-slot explicit locations when resolving an override that does not change venue (§9c.5). No historical site-settings versioning system. |
| R46 | Core-page visibility | **Editors can publish changes but cannot unpublish any of the five core pages. Administrators can unpublish.** Protect direct and bulk actions, revision publication and scheduled expiry on the server. Do not remove editors' ordinary publish permission or add a custom approval workflow. |
| R47 | Optional preview | **Preview is available and recommended, not mandatory before publication.** The guide can recommend *Voorbeeld → Publiceren*, but publishing without preview remains valid. No preview receipt, approval gate or additional publication state. Content snippets retain their existing no-preview workflow (R15). |
| R48 | Contact guardrails | **Name maximum 120 characters; message maximum 5,000; required valid e-mail (maximum 254).** Strip surrounding whitespace and reject blank required fields. Require a signed server-issued form age of at least **2 seconds**, CSRF and an empty honeypot. Nginx contact POST rate **5r/m per IP**, `burst=5 nodelay`, HTTP 429; this is a leaky bucket with burst allowance, not a strict rolling five-request quota. GET remains available. Preserve input with explicit errors and prevent accidental duplicate submissions (§9c.7). Never turn anti-spam rejection into a thank-you response. |
| R49 | Full reset when seeding | **Every explicit `seed_content` run clears all existing site data and recreates the initial content.** This replaces R11's idempotent/preserving semantics. Reset the dedicated site's application data, including pages/archive/schedule, settings, revisions, accounts/2FA/sessions/login attempts, contact messages/notification metadata and uploaded media/renditions; then recreate the initial administrator, roles and mock-up content. Keep schema/migration history, environment/configuration, source assets, backups and other shared-MariaDB databases (including the `matomo` database and volume from M7) untouched. Require `--confirm-reset=fujiyama`, a backup warning and stopped site services (§9c.8). Never seed/reset automatically at startup, migration, build or deploy. |
| R51 | Closure entries in continuing months | A closure's calendar entry always shows its **real start date** in the date block (e.g. "20 jun"), also in later months it overlaps (R32). In each visible month it overlaps, the entry sorts **first** (before dated entries of that month, closures ordered by start date, then title/ID) and its text line shows the full unclipped range ("20/06 – 10/09") and the restart date when known (R6). A closure that started before the first visible month appears under that month's heading in the same way. Test a June–September closure in each of the four months and a window starting mid-closure. **Owner decision (M5 review), replaces "sorts first":** entries are sorted by date. A closure sorts under its own start day (before that day's other entries), so a break starting on 19/12 comes after an exam on 18/12; in a month it continues into, its start date is earlier than the month, so it is still at the top. |
| R50 | Fixed training groups | **The club has exactly two training groups, Senioren (12+) and Junioren (6+), created by `seed_content`.** Editors can change only a group's age label, note and order; the group **name is read-only** in the admin, and there is no add or delete action (enforce on the server, including crafted POSTs and revision restores, not only hidden buttons). A third group or a renamed group is a developer change. "Voor wie?" controls, badges ("Senioren", "Junioren"), weekly tables and "volgende training" lines iterate the existing groups and must not hard-code the two names, but templates need no UI for adding groups. The Home audience cards stay three fixed cards whose group tags reference these groups. Test that group add, delete and rename are rejected and that label/note/order edits still work. |
| R52 | Search indexing | **The site is always indexable, also on the `fuji-yama.dalion.eu` pre-go-live host.** No `noindex` header or meta tag on normal pages (R55's error pages are the only exception), no indexing switch and no host-dependent behaviour. `robots.txt` allows everything except `/beheer/` and points to `sitemap.xml` (absolute URLs from `SITE_URL`). Accepted trade-off: the staging host may be indexed before go-live; the owner handles that outside the code (e.g. Search Console removal). Add to the M9 go-live checklist: expect the staging host to have been indexed. Lighthouse SEO 100 is measured on the normal configuration. |
| R54 | Production reset lock | `seed_content` additionally **refuses to run when `DJANGO_DEBUG=false`** (production) unless the operator sets `ALLOW_DESTRUCTIVE_RESET=yes` in the environment of that single temporary container (`docker compose run -e ...`). The variable is never defined in compose files, `.env`, `.env.local.example` or the image; the README says to set it only for a deliberate reset. It is an extra guard on top of R49's `--confirm-reset=fujiyama`, the backup warning and stopped services; local (`DJANGO_DEBUG=true`) runs need only the confirmation. The refusal message is plain English operator text without secrets, and the check runs before any output that could suggest deletion started. Test: production mode without the variable refuses and changes nothing; with both guards it proceeds. |
| R55 | Error pages | **Dutch, in the site's look, for public pages:** 400, 403, 404, 429 and 500. Django-rendered errors (400, 403 incl. CSRF failure per §9c.7, 404, 500) extend the base template with the normal header, footer and menu, a short friendly Dutch text and a "Terug naar Home" link; the 429 pages (login lockout in §9.3, contact rate limit in §9c.7) keep their specified behaviour and use the same look. The 500 template must not depend on the database, site settings or context processors (static-safe markup with fixed Dutch club name and menu links). **nginx-level errors** (502/503/504 when `cms` is down or restarting, nginx-generated 429/413) serve **static self-contained HTML files** from the `web` image with the same look: they link the stylesheet and font through stable (unhashed) paths copied into the `web` image for this purpose, and use no inline styles or scripts (strict CSP). `/beheer/` keeps Wagtail's own error pages. Error responses carry no stack traces, settings or personal data, are not indexed (`noindex` on 4xx/5xx pages only; this does not conflict with R52), and never reuse the thank-you page for failures. Test: unknown URL → styled 404 with menu; forced 500 in a test; `cms` stopped → static 502/503 page; each page is accessible (skip link, `lang`, contrast). |
| R56 | Phone labels | Each phone number in the club information has **one `name` field** (the full name or role, e.g. "Bart Van Kerkhove"), a number and an order. The Contact page shows the full name; the **footer derives its short label automatically as the first whitespace-separated word of that name** ("Bart: 0478 58 28 98"). No second "short name" field. `tel:` links are generated from the entered number (normalised to `+32…` form without changing the displayed text); validate the number as a Belgian or international phone number with a Dutch error message. Help text tells the editor that the footer shows only the first word of the name. Test the footer label for a two-word name, a one-word name and a hyphenated first name. |
| R57a | Development tooling (CI added after M9: owner decision) | **Update after M9:** a GitHub Actions workflow runs on a version tag `x.y.z` (`.github/workflows/release.yml`): the checks below, then the `cms`, `web` and `matomo` images are built fresh and pushed to `ghcr.io/davidlievrouw/`. It never deploys: Portainer is not publicly reachable, so the owner sets `VERSION` and `IMAGE_PREFIX` in the stack by hand (runbook 3.2). Browser checks and Lighthouse stay local. The original decision follows. |
| R57 | Development tooling, no CI | **Dependencies:** `uv` with `pyproject.toml` and a committed, hashed `uv.lock` in `cms/`; the Dockerfile installs with `uv sync --frozen` (pinned `uv` version, no network lookups of unpinned versions at runtime). **Lint/format:** `ruff` (lint and format), configured in `pyproject.toml` to match `.editorconfig` (4 spaces, LF, UTF-8). **Tests:** `pytest` with `pytest-django` against MariaDB database `fujiyama_test` (§9c.1; no SQLite substitute); browser checks with Playwright for Python at 390 px and 1440 px; Lighthouse CLI run manually (no new Node dependency in the image). **No CI** (no GitHub Actions) in phase 2: all checks run locally, and the README lists the exact commands (install, lint, format check, tests, browser checks, image builds). The commands must exit non-zero on failure so a CI job can be added later without changes. |
| R53 | Cutover from the mock-up | **The approved mock-up stays live on `fuji-yama.dalion.eu` until the CMS is accepted.** M1–M8 are developed and verified **locally only** (Rancher Desktop, `http://localhost:8080`, `docker-compose.local.yml`); the implementation agent never deploys to production and never replaces the live mock-up container. The first production deployment is a deliberate owner-run step after M8: create database/user `fujiyama` in the shared MariaDB, create `.env` on the server, replace the `fuji-yama-web` container with the CMS stack (same name and nginx-proxy-manager proxy host, now forwarding to `fuji-yama-web:80`), then M9 review and go-live follow. The README documents this cutover (including rollback: rebuild the mock-up image from the tag/commit of phase 1, so tag that commit, e.g. `phase-1-mockup`, before M1 replaces the files) and the production preflight (R1, §9c.1). Production-only checks (real client IP behind nginx-proxy-manager, production MariaDB capabilities, `TRUSTED_PROXY`) are therefore completed at that first deploy and reported as outstanding until then. |
| R58 | Implementation workflow | **One milestone at a time, each on its own branch** (`m1-skeleton`, `m2-site-settings-pages`, `m3-training-engine`, `m4-training-home`, `m5-calendar`, `m6-hardening`, `m7-security-matomo`, `m8-efficiency`, `m9-go-live-prep`), branched from the previous accepted state. Every milestone ends with a **stop**: the agent reports what was built, the checks that were run with their actual results, deviations from the plan and any outstanding manual items (e.g. production preflight, Lighthouse, editor usability), then **waits for the owner's explicit OK** before starting the next milestone. Commits are English, imperative and short (AGENTS.md). Nothing is merged into `main`, pushed to production or tagged without the owner's approval, except the `phase-1-mockup` tag required by R53, which is created before M1 changes any mock-up file. If the plan and the code or AGENTS.md disagree, or a gap appears, the agent stops and asks one question at a time, then records the answer in this plan. |
| R59 | Matomo statistics (M7) | **Self-hosted Matomo, cookieless.** Owner decisions: self-hosted (no Matomo Cloud, no third party), cookieless with anonymised IPs and Do Not Track honoured, no consent banner (R8 stays true: no tracking cookies). **Service:** a pinned official Matomo image as its own compose service (production and local) with its own database and dedicated user (`matomo`) on the shared MariaDB, a named volume for its configuration, and the same hardening as the other services where Matomo allows it (exceptions, such as a writable config/tmp path, are documented). It is reachable only on its own host name through nginx-proxy-manager, default `stats.` plus the site host name (e.g. `stats.fuji-yama.dalion.eu`); DNS and the proxy host are owner steps (M9) and the host name is the default, not a requirement. Archiving runs from a scheduled command (`core:archive`), not from visitor requests; browser-triggered archiving is switched off. **Tracker:** `MATOMO_URL` and `MATOMO_SITE_ID` environment variables; unset = no tracker markup at all (tests, local default). The page loads one external script from the site's own static files that reads these values from `data-` attributes on its `<script>` tag (no inline script, strict CSP kept), sets `disableCookies`, honours Do Not Track, sends page views only, and never sends form content, custom events or user ids. **CSP:** public pages gain exactly the Matomo origin in `script-src`, `connect-src` and `img-src` (owner-approved exception to "no third-party origins"), generated from `MATOMO_URL` and absent when it is unset; the admin CSP is unchanged. **Matomo settings:** anonymise IPs (2 bytes), do not store visitor IDs or fingerprints, exclude the query parameters `verzonden`, `maanden` and any token-like values from tracked URLs, delete raw logs after 6 months (default, owner may change) and keep aggregated reports. **Exclusions:** no tracker in `/beheer/`, on error pages, or for signed-in editors and administrators; Matomo's own login is separate from Wagtail. **Access:** administrators only get a Matomo account (Matomo's own 2FA enabled); Wagtail administrators see a plain "Statistieken" link in the admin menu. **Privacy:** the editable notice under the contact form (R8) gets one default Dutch sentence that the site measures anonymous visit statistics without cookies; the editor can reword it. **Verification:** tests for no markup when unset, markup and CSP origin when set, no inline script, no tracker for signed-in users, in `/beheer/` or on error pages, and the exclusions; local check that a page view reaches a local Matomo and that no cookie is set; Lighthouse stays 100/100/100 with performance ≥ 95; the R20 resource measurement includes Matomo. Out of scope: Matomo plugins, tag manager, heatmaps, session recording, e-commerce, and the owner's host backup of the Matomo database and volume (documented in the README like R7). **Interactions with earlier decisions:** (a) the R49/§9c.8 full reset never touches the `matomo` database or volume, and the reset instructions say so; (b) R7's "no additional scheduler service" is about the site's own jobs: Matomo's archiving is a sidecar of the Matomo image running `core:archive` in an hourly loop, so `jobs` stays Python-only; (c) R19: Matomo sits behind nginx-proxy-manager too, so it is configured to trust only that proxy peer (`proxy_client_headers` = `X-Forwarded-For`, `proxy_ips` = `TRUSTED_PROXY`), otherwise every visit would carry the proxy's address; (d) R20: Matomo gets starting limits (about 512 MB for the web container, 256 MB for the archiver, pids 256/64) to be measured like the others; (e) R16: its own header block on the stats host, with Matomo's CSP needs tested; it is not served under the site's public CSP. **Feasibility checked (analyst review after M5, official image `matomo` and its entrypoint):** use the Apache variant (one container that nginx-proxy-manager can proxy directly). The entrypoint copies the Matomo code from `/usr/src/matomo` into `/var/www/html` when `matomo.php` is missing and the first visit opens Matomo's web installation wizard (database settings can be prefilled with `MATOMO_DATABASE_HOST/USERNAME/PASSWORD/DBNAME`, the password from a `_FILE` secret or `.env`). Therefore: (1) do **not** mount all of `/var/www/html` as a volume (an image bump would then keep the old code); mount only `/var/www/html/config` (named volume `fuji-yama_matomo_config`) so a new container gets the new code and keeps its configuration, and after an image bump run `console core:update` deliberately (README). (2) Matomo cannot run with a read-only root filesystem or without the capabilities Apache and the entrypoint need to start as root and drop to `www-data` (chown, setuid/setgid, binding port 80); this is the documented exception, with `no-new-privileges`, memory/PID limits, no host port in production and only the `proxy` and database networks. (3) The installation wizard is public until it is finished: the operator completes it right after the first start, and in production the proxy host stays limited by an nginx-proxy-manager access list (owner's IP) until the super user exists (owner step, M9). (4) The headers of the stats host come from a version-controlled Apache configuration file in `docker/` mounted read-only into the Matomo container (nginx-proxy-manager adds TLS/HSTS only); its CSP is what Matomo's own interface needs (tested), the tracker files `matomo.js`/`matomo.php` stay loadable from the site origin. (5) The site's public CSP is a static include today: `web` gets `MATOMO_URL` and its entrypoint generates the CSP include under `/tmp` with the Matomo origin added to `script-src`, `connect-src` and `img-src`, or unchanged when the variable is empty (never an empty or malformed token). (6) Locally (compose profile `stats`) Matomo publishes `127.0.0.1:8081:80` only, so `MATOMO_URL=http://localhost:8081`; production publishes no port. (7) The archiver sidecar uses the same image and config volume with the command `php /var/www/html/console core:archive --url=<MATOMO_URL>` in an hourly shell loop; browser-triggered archiving is switched off in Matomo's settings. **Defaults chosen by the analyst, not decided by the owner (the owner may override any of them):** own host name `stats.<site host>` rather than a path (Matomo does not work well under a sub-path); database and user both named `matomo` on the shared MariaDB; local Matomo behind a compose profile `stats` so the normal local stack stays light; one Matomo site that lists both the pre-go-live and the final host name; two-byte IP anonymisation, no GeoIP, no visitor IDs; raw logs deleted after 6 months and aggregated reports kept; page views only (no outlink, download, search or event tracking, so the map and Facebook links are not measured); the tracker is a script file in `cms/static` with `data-` attributes; archiving every hour; Matomo's self-update and plugin marketplace disabled (updates are deliberate image bumps); Matomo accounts for administrators only, with its 2FA required; a "Statistieken" link in the Wagtail admin menu for administrators; the default Dutch sentence for the privacy notice is "We meten anoniem hoeveel mensen onze website bezoeken, zonder cookies en zonder je te volgen." |
| R60 | Security hardening (M7) | A dedicated pass after M6, going beyond the headers, rate limits and tests already delivered, with a written checklist in the README. Scope: (1) **dependencies and images:** a dependency audit of `uv.lock` and a vulnerability scan of every image (`cms`, `web`, Matomo) (run locally through tools' own containers or `uv`, adding nothing to the product images); fixes or documented, dated exceptions; pinned versions bumped deliberately. (2) **Django production settings:** `manage.py check --deploy` clean under production settings; secure, HttpOnly, SameSite cookies; session lifetime; `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `TRUSTED_PROXY` reviewed. (3) **Authorisation audit:** a test matrix of every admin URL and viewset for anonymous, editor and administrator (including forged POSTs), uploads (type, size, pixel limits, filename handling, media served read-only without script execution), and the 2FA, lockout and password-reset flows, including the full R42 device-guard coverage deferred since M1 (own enrolment, rename and removal; denied cross-user list/remove URLs; verified-administrator reset; forced administrator re-enrolment after the last device is removed). (4) **Attack probes:** scripted checks against the local stack (forged `X-Forwarded-For`/`X-Real-IP`/`X-Limit-Req-Status`, oversized and malformed bodies, path traversal, host-header and open-redirect attempts, header-injection in form fields, clickjacking, CSRF) and an automated baseline web scan run from its own container; results recorded, not hidden. (5) **Headers and cookies re-verified** against R16 and §9c.7, including `Cross-Origin-*`, `Permissions-Policy`, HSTS and caching of personalised responses. (6) **Secrets and logging:** repository and image history scan for secrets, log review against the §9c.7 logging rule. (7) **Containers:** non-root, read-only roots, dropped capabilities, resource limits and network reachability re-checked (gunicorn must stay unreachable from the database network; Matomo joins `proxy` and the database network, publishes no host port in production and is reachable only through nginx-proxy-manager; its documented hardening exceptions are in R59). Findings are fixed in M7 or reported as outstanding with severity; production-only checks stay outstanding until the first deploy (R53). **Defaults chosen by the analyst, not decided by the owner (the owner may override any of them):** scope is the local stack and the repository only: no scanning of production, of nginx-proxy-manager, of the shared MariaDB or of the host (SSH, firewall, `fail2ban`, DNS/CAA are the owner's), and no external penetration test; suggested tools are `pip-audit` (or `uv`'s own audit) for dependencies, Trivy for images and the OWASP ZAP baseline scan, each run from its own container or `uvx` so nothing enters the product images, and the plan does not require these exact tools; critical and high findings must be fixed in M7, medium and low are fixed or recorded with a date and need the owner's OK to defer; a `security.txt`, WAF or intrusion-prevention tooling are not in scope; results go into a README security checklist and the milestone report, with no secrets or visitor data in them; backups remain out of scope (R7). |
| R61 | Contact form proof of work (M7) | **ALTCHA** (open source, MIT) is added to the contact form in M7 as an extra spam barrier on top of R48 (owner decision during the M5 review). **Feasibility checked** (analyst review after M5, against the widget 3.9.0 and the Python library `altcha` with PoW v2); pin the then-current versions in M7. **Client, self-hosted only:** vendor the widget's strict-CSP build `dist/external/altcha.min.js` with `dist/external/altcha.css`, the worker `dist/workers/pbkdf2.js` into `cms/static/` at a pinned version, with the MIT licence file next to them (no npm/Node in the image, no CDN, no ALTCHA Sentinel or other hosted service, no third-party origin, no cookies: never set its `setCookie` option). The external build creates no blob workers and no `<style>` elements (it only changes styles through the CSSOM, which CSP allows). Our own small module script registers the algorithm (`$altcha.algorithms.set("PBKDF2/SHA-256", () => new Worker(url))`), taking the worker URL from a `data-` attribute rendered with `{% static %}` so hashed file names work. **The public CSP stays unchanged:** it has no `worker-src`, so workers fall back to `script-src 'self'`, and `connect-src 'self'` covers the challenge request; verify in the browser. **Visitor experience (owner decision after M5: invisible, if good practice and supported; verified against the 3.9.0 source):** no checkbox, no puzzle. Widget options: `display="invisible"` (renders nothing), `auto="onfocus"` (the check starts in the background when the visitor first focuses a form field), `hideFooter` and `hideLogo` (the footer links to altcha.org, an outgoing link that is not approved), `humanInteractionSignature` off (it collects pointer and keyboard data that only Sentinel uses: data minimisation). This is ALTCHA's own invisible mode and avoids a cognitive test, in line with accessible-authentication practice. Below *Versturen* a short line "Beveiligd tegen spam" (our own text, no logo or link). **Submit while still checking:** in invisible mode the widget makes its hidden checkbox `required` while verifying, which would block the submit silently, and its own wait-and-submit logic only runs for `auto="onsubmit"`. So our own script handles the click on *Versturen* (also fired by Enter in a text field): when the widget state is not `verified`, it prevents the submit, starts `verify()` if the state is `unverified`, `expired` or `error`, shows "Even geduld…" on the button (`aria-busy`, disabled against double clicks), and on the `verified` event calls `form.requestSubmit()`; on `error` it re-enables the button and shows "De spamcontrole is mislukt. Probeer opnieuw te versturen." in an `aria-live` region. On `expired` the widget resets and the next focus or click starts a new check. All visitor texts are ours, in Dutch with "je" (no widget i18n file needed). The widget needs a secure context: HTTPS in production, `http://localhost` locally (so Playwright works against `http://localhost:8080`). **Server:** the library `altcha` (MIT, no dependencies) creates challenges with `create_challenge(algorithm="PBKDF2/SHA-256", cost=<setting>, expires_at=<now + 20 minutes>, data={"nonce": <form nonce>}, hmac_secret=<key>)` (not the deterministic mode) and checks them with `verify_solution`. A GET endpoint under `/contact/` (e.g. `/contact/uitdaging/?nonce=…`: the signed form nonce is validated; JSON; `Cache-Control: no-store`) gives the widget a fresh challenge each time it starts, so a visitor who types for longer than 20 minutes is not blocked by an old challenge (the form nonce itself lives one hour, §9c.7). `ALTCHA_HMAC_KEY` comes from the environment (git-ignored, never logged, listed in `.env.local.example` with a dummy value; the `cms` startup fails clearly when it is missing with `DJANGO_DEBUG=false`). **Single use without a new store:** the challenge is bound to the form nonce through its signed `data`; the server rejects a solution whose nonce differs from the posted nonce, and that nonce is already the unique submission key (§9c.7: a repeat with the same data returns the existing receipt, with other data it is an error). No cache (the default cache is per gunicorn worker) and no extra table. **Difficulty:** `cost` is a setting, tuned in M7 so the check takes about a second on a mid-range phone; record the measured value. Tests use a low cost and solve challenges with the library's `solve_challenge`. A missing, invalid, expired, tampered or reused solution, or one bound to another nonce, is rejected with an actionable Dutch error while the visitor's input is preserved (R48); never a success-shaped response. Tests: valid, missing, tampered, expired, other-nonce and replayed solutions; input preserved; CSP unchanged; the endpoint rejects a bad nonce; in Playwright, a normal send, a click on *Versturen* while the check is still running (sends once, after the check) and keyboard-only sending. **Without JavaScript (owner decision, M5 review):** the form cannot be sent. A `<noscript>` notice in Dutch states explicitly that the form is not available because JavaScript is turned off in the browser, and points to the club e-mail address and phone numbers from the club information (never hard-coded), e.g. "Het contactformulier is niet beschikbaar omdat JavaScript uitgeschakeld is in je browser. Zet JavaScript aan of neem rechtstreeks contact op via [e-mail] of [telefoon]."; the form is rendered with the `hidden` attribute and our external script removes it once the widget has loaded (no inline script or style); the server rejects a post without a solution with the same notice (input preserved). This is the one deliberate exception to "public pages work without JavaScript"; the page itself and the contact details still do. Test the no-JS notice and the rejection of a post without a solution. |
| R62 | Efficiency and performance pass (M8) | **Owner request after the M6 review: a dedicated, measured pass on the finished M1–M7 stack for leaner images, builds, memory and transfers, e.g. the Dockerfile and memory use.** Rule: measure first, change second, measure again; a change stays only if it improves the figure it targets and every gate holds. It adds no features and changes no look, content or behaviour, and it never weakens R16, R19, R60 or the hardening of R20. Local only (R53); nothing is tuned on the server before M9. The full contract (baseline and method, gates, the six work areas, out-of-scope list, deliverables and analyst defaults) is §9c.11; R18 (no page cache without proof of need and the owner's OK) and R21 (image limits) stay in force. **Interactions:** R20's starting limits are replaced by the measured ones, in both compose files and in the §3a draft; R59's Matomo stack is part of every measurement and tuning step (its documented hardening exceptions stay); the M9 runbook compares the first real `docker stats` with the README table. |

R50–R62 are listed in the order they were decided, not numerically.

## 9c. Implementation contracts (no further owner decisions)

### 9c.1 Runtime, database and ingress

- Pin the R1 release lines to exact patch versions and lock transitive dependencies. Use Python 3.13 slim, gunicorn,
  `mysqlclient`, Wagtail 7.4/Django 5.2, `wagtail-2fa` 2.x and `django-axes[ipware]` 9.x; pin nginx and Mailpit images.
  Do not name a top-level app `calendar`: it shadows Python's standard library. Use `club_calendar`.
- Build-time `collectstatic` uses explicit build-only settings with no real database/secrets or bootstrap/reset.
  Exclude environment files, `prompt-history.txt` at every depth, `.git`, local/generated media and `mockup/` from
  Docker build context. Runtime production settings must not inherit dummy credentials or a SQLite fallback.
- M1 preflight must verify production MariaDB is supported (10.5+), not assume the local 12.3.3 version. Require
  InnoDB, database/connection `utf8mb4`, `utf8mb4_unicode_ci` (case/accent insensitive), strict SQL mode including
  `STRICT_TRANS_TABLES` or `STRICT_ALL_TABLES`, and loaded named time-zone tables. Configure the Django MySQL backend
  and read-committed isolation. Fail clearly on incompatible configuration; do not upgrade the shared server here.
- Local tests use **`fujiyama_test`**, never `fujiyama`: set `DATABASES["default"]["TEST"]["NAME"]` explicitly and
  document a local-only grant on `fujiyama_test.*` for the dedicated user (including create/drop of that test database,
  not global privileges). Test MariaDB behaviour, not a silent SQLite substitute. Keep production grants site-only.
- Keep `cms` and `jobs` non-root at a fixed UID/GID (10001). Create `/app/media` with that ownership in the image so
  a new named volume is writable; validate write/read access before starting. Restored volumes must retain/repair
  that ownership. Files/dirs must also be readable by non-root `web`; mount its media read-only.
- `cms`'s internal-network-only alias is **`cms-http`**. Resolve that alias in its startup and bind gunicorn to that
  internal IP and `127.0.0.1:8000`, **not `0.0.0.0`**. `web` uses `cms-http:8000`. The DB-network interface must not
  listen for HTTP; test this from another DB-network container. No host CMS port and no CMS proxy-network membership.
- Generate nginx runtime configuration under `/tmp` with only declared environment substitutions; PID and temp
  paths also live under `/tmp`. Never try writing `/etc` on a read-only root FS. Non-root port 80 uses the declared
  namespaced `ip_unprivileged_port_start=0` sysctl, not added capabilities.
- Production `TRUSTED_PROXY` is the real nginx-proxy-manager Docker alias or exact address; document how to obtain it
  from the `proxy` network. Fail on missing/unresolvable/unsafe values. A changed proxy IP requires nginx reload or
  restart. Never trust whole RFC1918 ranges. Preserve Host; normalise IP and HTTPS headers at this one boundary (R19).
  Local HTTP has no trusted upstream and ignores caller-supplied forwarding headers.
- `/healthz` is an unauthenticated GET/HEAD application view: 200 only when the database is reachable; 503 otherwise,
  with no credentials/configuration details. Its loopback HTTP probe sends the configured `SITE_URL` Host and never
  follows redirects. Exempt **only** `healthz` from production SSL redirect (`SECURE_REDIRECT_EXEMPT`); do not add broad
  host/HTTPS exceptions. `web` proxies this path. Production secure cookies/SSL redirect are disabled only in the
  explicit localhost configuration.
- `cms` runs migrations and non-destructive account bootstrap under `GET_LOCK("fujiyama:startup", 60)` on a dedicated
  SQL connection held throughout. Require success, release in `finally`, and exit non-zero on timeout/error. MariaDB
  DDL is not transactionally reversible: back up before migration; do not claim rollback safety. `web`/`jobs` wait
  for CMS health. Only normal CMS startup performs that bootstrap; jobs/command mode executes its requested command
  without implicit migration/account creation/gunicorn/reset. Bootstrap environment values must actually be passed
  to CMS, not merely present in Compose's interpolation file. Reconcile the existing default Site's hostname/port
  with `SITE_URL` at ordinary startup without changing page content/root; the hostname switch stays configuration-only.

### 9c.2 Accounts and permissions

- Define the custom e-mail user model before the first migration, with unique canonical e-mail and
  `must_change_password`. Existing-account login lookup and Axes use the stored canonical identity; unsuccessful
  unknown-account responses stay generic. Use Django password validators, with a minimum of 12 characters.
  Wagtail's login POST field remains **`username`**, labelled *E-mailadres*: set `AXES_USERNAME_FORM_FIELD="username"`
  and the canonical `AXES_USERNAME_CALLABLE` accordingly. The user model's `USERNAME_FIELD="email"` alone does not
  rename Wagtail's form field. Test the actual login view and failed-authentication signal together.
- Bootstrap requires initial administrator e-mail/password from the environment only when no administrator exists.
  Never overwrite existing accounts at ordinary startup. Administrator-assigned temporary passwords require an own
  password change; own changes/e-mail resets clear that flag. Password change precedes initial OTP enrolment/admin
  content. Add the narrowly scoped forced-password-change exception to the verification middleware, avoiding a
  redirect loop; no other-user action is allowed through this exception. While the temporary password is in use,
  every admin page redirects to the account page, which then shows only the password change: no menu, search or other
  settings, just a Dutch notice that explains the step (and, for administrators, that 2FA enrolment follows), the
  three required password fields with their errors, "Opslaan" and "Afmelden". After a successful change editors go to
  the dashboard and administrators to 2FA enrolment; the normal account page returns (owner request, M4 review).
  Without configured SMTP, password-reset URLs explain administrator-assisted reset and never pretend to send mail
  through a dummy backend. With SMTP, retain generic account-identity responses, report expected delivery failures
  securely and do not claim confirmed sending in the public response. Limit reset-mail POSTs separately at
  5r/m/IP, burst 5, to prevent mailbox flooding; no new reset queue/service.
- Use R13's required flag and permission-aware OTP middleware: superusers are mandatory; editors lack
  `wagtailadmin.enable_2fa`. An optional editor with a confirmed device must still verify it. Preserve native OTP
  throttling. Other-user device list/delete/reset requires a verified superuser even before their own enrolment;
  resolve the actual device owner, do not trust posted `user_id`, and return normal 404/403 for invalid access.
  QR/secret/account pages are `no-store`; QR generation is local. Guide screenshots use fake test devices only.
  Scope forced-password/OTP enforcement to the admin routes: a partially authenticated staff session must not
  block otherwise public pages or contact submission. Keep ownership/verified-administrator checks on every
  sensitive action; the package's global middleware defaults are not the complete site policy.
- Implement the R22 tree with singleton/type/parent restrictions: technical Wagtail root → Home → four leaf pages.
  All public slugs/menu labels remain fixed. Editor Edit/Publish alone is insufficient: protect deletion, movement,
  unpublication and expiry in permissions **and** direct/bulk action handlers. Do not grant page Add permission.
  Publishing without preview is permitted. Test forged POSTs, not only hidden buttons.
- Grant editors CRUD/revision access to schedule and activities, CRUD access to trainers and FAQ (no revisions, R15);
  list/status access to messages;
  image management; and club-information settings. Training groups are the exception: editors may only edit a
  group's age label, note and order, never add, delete or rename one (R50, enforced on crafted POSTs and restores).
  Technical retention settings and users are administrator-only,
  including crafted settings POSTs. Show *Instellingen → Contactgegevens* and own *Tweestapsverificatie* explicitly.
- Keep Axes settings/reset from §9.3. Disable optional success/failure history logs
  (`AXES_DISABLE_ACCESS_LOG=True`, `AXES_ENABLE_ACCESS_FAILURE_LOG=False`); retain necessary failure counters.
  Daily cleanup deletes expired attempts only, never active blocks. No standalone Django admin endpoint.
  Nginx additionally limits password-login POSTs at **30r/m/IP, burst 20 nodelay**, without limiting GET; return Dutch
  429 responses. This transport cap does not replace or change R39's per-IP/e-mail password lockout.

### 9c.3 Jobs and failure visibility

- `run_jobs` is a supervised Python loop with a 60-second poll, not cron inside the web process. Due notifications
  are checked each poll; purge, session cleanup and expired-attempt cleanup
  once per Brussels day at 03:05, or immediately after startup when overdue (no scheduled publication, R7). Use UTC
  instants for interval tracking.
- Persist per-task last run/success and a sanitized failure code, not messages/addresses. Catch up once, not by
  replaying every missed day. Prevent overlapping job instances with a database advisory lock; close stale database
  connections between polls and reacquire after a connection loss. Keep the advisory-lock connection separate;
  closing an ordinary task connection must not release the scheduler lock.
- Bound notification processing per pass (five messages, SMTP timeout 10 seconds) so an outage cannot indefinitely
  block the daily maintenance. R27 retry timestamps are five minutes apart; actual execution is the first available
  poll after due time. Never invent guaranteed delivery timing during outages.
- A `/tmp` loop heartbeat with a sanitized local task-state mirror drives a **stdlib-only** jobs healthcheck; the
  dashboard uses persisted database task state. Do not import Django for each health probe. A heartbeat
  older than three minutes or a failed maintenance task is unhealthy; individual SMTP failures remain visible on
  their messages, rather than pretending they were sent. Unexpected failures exit non-zero for Compose restart;
  expected delivery failures keep the loop running with their recorded retry state.
  Bound maintenance execution and use a watchdog that exits on a stalled loop: Compose marking a container unhealthy
  does **not** itself restart it. Emit only task results/counts, suppressing native command output containing titles.
- Retention is a positive integer number of calendar months (default 12), not 365 days. Compute UTC anniversaries
  from `received_at`, clamping to the target month's last day; delete expired messages and all metadata on the daily
  run. Reject unrepresentable retention values. Purge selects IDs/timestamps, not message bodies, and logs counts only.
  Updating the static privacy notice remains a manual content task (R37).

### 9c.4 Schedule and calendar result contract

- `sessions_between(from_date, to_date)` takes inclusive `date` bounds, rejects inverted bounds, and returns frozen
  dataclasses: `ScheduleWindow(sessions: tuple[ResolvedSession, ...], closures: tuple[ClosureSummary, ...])`.
  No string dates, undocumented ORM-object return shape, or duplicate resolver in templates/views.
- `ResolvedSession` fields: `slot_id`, `group_id`, `date`, `original_start`, `original_end`, effective `start`, nullable
  `end`, `location` (typed venue snapshot), `status` (`normal`, `cancelled`, `changed`, `replaced`), `title`, nullable
  `category`, `note`, nullable `override_id`/`winning_event_id`, `show_on_calendar`, and `calendar_source`
  (`none`, `override`, `event`). Dates/times remain `date`/`time` values. Keep cancelled occurrences for derived
  calendar entries; current/next consumers exclude them. `ClosureSummary` fields: `id`, `start_date`, `end_date`,
  `group_ids` (tuple), `title`, `public_message`, `show_on_calendar`. Include full overlapping ranges even when they
  remove every occurrence. Closed occurrences do not return as normal sessions.
- Resolve visible matching events per group after replacements. Preserve an unknown winning-event end as `None`;
  after its start, it is not considered current or future, and never falls back to the original training. At the
  exact start it may be the next item, without an in-progress/end-time claim. R29 current detection requires known
  effective end, compares UTC instants, and uses one captured request time.
- Shared next/restart selectors call the same resolver. Search candidate dates using stored slot validity and jump
  over blocking closure ranges, rather than scanning forever or imposing an arbitrary six-week cutoff. Restart is
  the first surviving slot after the active closure's end: skip overlapping/later closures and cancellations;
  changed/replaced non-cancelled slots count, independent events do not. With no surviving future slot, show
  **"Nog geen volgende training bekend."** and a dashboard warning, never a guessed restart date.
- Recurring/date-specific times use `ZoneInfo("Europe/Brussels")`. Validate nonexistent DST local times, including
  occurrences within a recurring slot's validity. Ambiguous autumn times use the first occurrence (`fold=0`);
  comparisons are UTC, not naive wall-clock comparisons. Normal evening hours must stay unchanged across DST.
- Build calendar entries from visible events, overlapping visible closures and resolved visible overrides, plus a
  quiet row for every training that goes ahead as planned (owner decision, M5 review, §5.2). Coalesce identical
  override presentations across groups; retain separate differing times/locations. A winning event suppresses only
  its covered replacement groups. Closures appear once per intersecting displayed month with their full range (once
  in the default view, R32), under their start day or at the top of a month they continue into (R51). Stable sort:
  date, closures before other entries of the same day, start, title, source type/ID. Do not deduplicate distinct
  independent activities.
- `?maanden` defaults to 1 (through the end of next month), accepts integers 1–12, and increases by one. Invalid
  supplied values get a Dutch HTTP 400 error/link to the normal calendar, not silent clamping. Month routes validate
  year/month (invalid dates: 404); valid empty months render normally. The selector covers earliest visible item
  month (or current month if none) through current month + 12; include a directly requested valid selected month
  when outside that range. Month arithmetic must handle December/year boundaries without string comparisons.

### 9c.5 Validation, references and saved venues

- Enforce one override **globally per date** with a database uniqueness constraint. Its one kind applies to every
  slot of its selected groups on that date. A second record, even for disjoint groups, must point the editor to the
  existing record; do not silently merge or add per-slot targeting. Default selected groups are those training on
  the selected date. Require at least one eligible selected group.
- New/changed slots require valid weekday, same-date start/end and inclusive validity bounds, defaulting a new
  slot's start of validity to today. Seeded baseline slots also start on the reset date: do not invent historical
  weekly hours. Overlap means intersecting validity ranges with an actual same-weekday occurrence and intersecting
  time intervals for the same group; adjacent times are allowed.
- Validate all schedule/activity mutations and revision restores through shared server-side rules in a transaction,
  serialized by locking the site's existing `Site` row. Reject closure/override group conflicts, changes that remove
  previously affected groups' future override dates, and multiple visible matching events for one replacement/group.
  Independent events may share time/audience when they do not create an ambiguous replacement winner.
  Explain the conflicting date/item in Dutch; never repair it by silently deleting/modifying dependent records.
- Historical recurring group/day/hours/validity/explicit-location data cannot be edited away through CRUD or restore.
  Effective-dated changes preserve prior occurrences and are atomic. Future unneeded slots can be deleted only when
  no history/dependency is lost. Groups cannot be added, renamed or deleted through the admin (R50); their age
  label, note and order are shared content, not a new historical-settings system. Restores with missing references
  fail explicitly.
- `CalendarEvent` stores its announced venue/address/map URL, prefilled from club settings. An override stores its
  explicitly changed venue when supplied and the club-default snapshot taken at creation. With no explicit override
  venue, use the applicable slot's saved explicit location, otherwise that snapshot. Thus different slot locations
  stay different and changing the club default cannot rewrite the one-off. Deliberate venue edits are allowed.
  Ordinary recurring slots with no explicit location use the current club default (R45).

### 9c.6 Complete fixed content and images

| Content | Required structure |
|---------|--------------------|
| Common pages | Wagtail title/SEO fields; hero kicker/title/intro; Japanese accent plus Dutch tooltip. Plain short text uses escaped text fields; body prose uses restricted rich text (bold, lists, internal links), not arbitrary HTML. |
| Home | Hero heading split into plain before/emphasised/after text to preserve the existing `<em>` without HTML input; two CTA labels/internal targets; three hero facts; audience heading/intro and exactly three cards with image, per-use alt, title/body/link. Group/age tags reference training data. Hours heading; trial heading/text/CTA and existing three-lesson presentation; location heading/photo. Address/hours remain shared/computed. Keep both existing Japanese accents. |
| Training | Hero fields; trial kicker/title/text/CTA; FAQ heading. The schedule, group notes, closure banner and deviations are computed; location/FAQ use their shared models. |
| Kalender | Hero fields only; navigation, dates, headings and lists are computed. |
| Over ons | Trainer-section kicker/heading/intro; karate-history kicker/heading/body; Dojo Kun kicker/heading/intro and exactly five Japanese/romanisation/Dutch triples; club-history kicker/heading/body/photo. Trainer records have name, role, bio, order and one photo with per-use alt, matching the actual mock-up cards. A photo containing two people is still one image; do not invent a second-photo widget or fixed trainer count. |
| Contact | Hero fields; form heading, thank-you text, editable privacy text/optional internal link; contact/location headings. Form field labels/errors are Dutch application UI, not a form builder. |
| Club information | Club name, contact e-mail, ordered phone numbers (one name field, number, order; footer shows the name's first word, R56), structured default venue/address/map link, Facebook URL, shared trial-button target with two labels (header button and sticky mobile button), footer text, copyright start year, default share image, and the belt and Osu! tooltip texts (§9c.10). Technical message retention is separately administrator-restricted. |

- Keep current fixed section ordering/IDs/classes and menu labels. CTA/link choosers offer existing pages/known
  anchors; outgoing links remain the approved map/Facebook links and appropriate mailto/tel links, not arbitrary
  embeds or third-party assets. Optional privacy link creates no extra page. Variable trainer/FAQ lists use stable
  order then ID, and an empty list does not leave a broken grid.
- Validate real JPEG/PNG/WebP bytes, size and dimensions before expensive decoding; reject corrupt/decompression-bomb
  uploads. Use alt per displayed use, not image filename/title; informative portraits need descriptions. Decorative
  images get explicit empty alt. Preserve transparency and crop/focal points; never stretch or silently flatten PNGs.
  Use Wagtail's picture/rendition support with actual dimensions, responsive widths/sizes and no below-fold eager load.
- Prevent deleting images referenced by live/draft content through native reference checks and server guards.
  Revision restoration must report missing image/group references rather than silently substitute or erase fields.
  No deleted-media recovery feature. Seed uses a manifest of copied source assets, never runtime reads of `mockup/`.

### 9c.7 Contact submission and browser/security behaviour

- Normal HTML POST works without JS. Issue a signed timestamp/random form nonce with a one-hour lifetime (no personal
  data inside it); use that nonce as a unique submission key on the message. Duplicate POSTs return the existing
  accepted receipt without a second record/notification. A replay with different data is an explicit error.
  Successful HTML POST uses Post/Redirect/Get; refresh must not resubmit. JS may enhance this same server contract,
  never display the mock-up's fake success.
- All validation/honeypot/too-fast/expired-token failures preserve escaped input and show actionable Dutch errors.
  Missing/invalid CSRF is 403, not success. The contact nginx location allows a **128 KiB** request body (including
  worst-case UTF-8 form encoding for 5,000 characters), POST-only `5r/m`/burst 5 limiting and HTTP 429.
  Route rate-limit rejection internally to a **non-saving** Django error-rendering branch so input is preserved;
  overwrite its private rate-limit marker on normal requests, preventing forged caller headers. GET is not limited.
  Limits count server-side Unicode code points; client UTF-16 `maxlength` must not reject valid emoji text sooner.
  Renew invalid/expired nonces while preserving the human fields; keep a still-valid too-fast nonce so waiting fixes
  the error. Do not preserve a filled honeypot. The contact CSRF failure view also retains escaped human input and
  provides a fresh token, without echoing any admin password/OTP fields.
- Commit the message first. Claim each initial/retry attempt transactionally with a short persisted lease, increment
  count before SMTP, then send outside the transaction. CMS and jobs cannot dispatch the same active claim together.
  Expired interrupted claims recover within the bounded retry cycle; already `sent` messages never dispatch again.
  Record expected failures without raw SMTP text. A crash after SMTP acceptance but before committing `sent` can
  produce a duplicate notification: SMTP cannot guarantee exactly-once delivery. Do not invent an extra queue/service.
  Keep a cumulative attempt count and a current-cycle counter; manual retry resets only the latter, with at most four
  dispatches per cycle (one initial plus three retries). Expired-lease recovery also consumes the bounded cycle.
- Absent `SMTP_HOST` means disabled at acceptance; a present host with incomplete/invalid configuration is an error.
  Configure host/port/TLS or SSL/sender/optional credentials and timeout through the environment, with Mailpit locally.
  No separate recipient; R26 applies. Notification acceptance is not proof of delivery. Administrator manual retry
  is a CSRF-protected action on a failed message with SMTP enabled, not bulk historical mailing.
- Default mobile navigation is usable without JS. Hide/collapse it only after menu handlers initialise successfully;
  retain keyboard/focus/ARIA and tooltip behaviour. Form enhancement keeps input on network/server failure.
- Public CSP stays strict. Admin initial policy: `default-src 'self'; script-src 'self' 'unsafe-inline';
  style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self';
  frame-src 'self'; frame-ancestors 'self'; form-action 'self'; base-uri 'self'; object-src 'none'`.
  No third-party origin (the only exception is the self-hosted Matomo origin on public pages, R59) or speculative `unsafe-eval`; test actual Wagtail/OTP/upload/preview behaviour.
  Public framing stays blocked; admin preview responses allow same-origin framing. Apply headers once at nginx.
- JSON-LD is a non-executed `application/ld+json` block, but still serialize safely: escape `<`, `>` and `&` as Unicode
  escapes, including user-entered `</script>`, before inserting JSON. Never mark raw content safe. Omit unknown event
  end dates/times; cancelled events use schema.org cancellation status. Test markup and CSP in a browser.
- Logging excludes bodies, query/reset tokens, OTP secrets, e-mail/IP/usernames and raw SMTP errors across Django,
  Axes, nginx and jobs. Keep error codes/counts and standard user-visible failures; do not hide errors with broad
  catches. Do not include live secrets in screenshots or real visitor data in tests.

### 9c.8 Explicit reset/seed maintenance

- `seed_content --confirm-reset=fujiyama` is a **destructive operator command**, never an editor UI
  action or automatic startup hook. Confirmation must match the actual dedicated database (isolated test name in
  tests); no empty/wildcard target. Warn that all accounts, messages, history and uploaded media will be lost.
  In production mode (`DJANGO_DEBUG=false`) the extra `ALLOW_DESTRUCTIVE_RESET=yes` guard of R54 is also required.
- Document maintenance: back up, stop `web`, `cms` and `jobs`, then run one temporary CMS container with `--no-deps`
  and the normal database/media mounts. Preflight migrations, bootstrap credentials, copied seed assets, dedicated
  schema and writable managed-media mount **before** clearing anything. Acquire the startup advisory lock for the
  reset. Do not stop/delete the shared MariaDB or touch other databases, volumes, environment files or backups.
- Use Django's database-aware `flush` for application data, retaining schema/migration records. **Flush alone is not
  a fresh Wagtail install**: post-migrate recreates permissions but does not replay Wagtail's initial-data migrations.
  Refuse unexpected unmanaged tables in the dedicated schema rather than pretending they were cleared.
  Explicitly recreate the technical Page/Collection roots, roles, administrator, five custom pages, `Site` rooted at
  Home (hostname/port from `SITE_URL`), settings and seed records. Save/publish initial page revisions and rebuild the
  reference index. Create the unpublished tree before filling cross-page links; publish only completed seed content.
  No leftover generic welcome page or duplicate default Site.
- Clear all managed uploaded media/renditions, including orphaned files, by enumerating confined objects beneath the
  verified `fuji-yama_media` mount. Reject symlinks/path escapes/unexpected mounts; delete files and empty child
  directories, never the mount root, repository, parent directories or source/static seed assets.
- Initial administrator is recreated from environment credentials with forced password change and mandatory OTP;
  editors are not magically recovered. Initial recurring slots start today. Only the club's real activities are seeded;
  invented activities are never added (owner decision during the M5 review; `--sample-events` was removed).
- Reset of SQL plus files is **not atomic** on MariaDB. On failure, exit non-zero, report a sanitized stage/error and
  leave services stopped for repair/rerun or the owner's restore. Never claim a failed reset succeeded; backup is
  external. Restart services only after successful seeding and normal health checks.
- Tests on `fujiyama_test` must create edits, deletions, history, messages, another account/device and uploaded/orphan
  media, rerun with confirmation, and assert removal plus exact baseline recreation. Also test absent/wrong confirmation,
  asset/credential preflight before deletion, that no invented activities are seeded, and no reset during ordinary
  startup/deploy.

### 9c.9 Evidence and acceptance

Technical choices are feasible with the selected stack; they require the stated project-specific guards, not an
assumption that Wagtail defaults implement every policy. Verified references:
[Django database support](https://docs.djangoproject.com/en/5.2/ref/databases/),
[flush implementation](https://raw.githubusercontent.com/django/django/stable/5.2.x/django/core/management/commands/flush.py),
[Wagtail initial data](https://raw.githubusercontent.com/wagtail/wagtail/v7.4/wagtail/migrations/0002_initial_data.py),
[Wagtail login form](https://raw.githubusercontent.com/wagtail/wagtail/v7.4/wagtail/admin/forms/auth.py),
[2FA requirements](https://github.com/labd/wagtail-2fa/blob/master/pyproject.toml),
[2FA middleware](https://github.com/labd/wagtail-2fa/blob/master/src/wagtail_2fa/middleware.py),
[2FA device views](https://github.com/labd/wagtail-2fa/blob/master/src/wagtail_2fa/views.py),
[Axes 9 settings](https://github.com/jazzband/django-axes/blob/9.0.0/axes/conf.py),
[nginx trusted IP](https://nginx.org/en/docs/http/ngx_http_realip_module.html) and
[nginx rate limits](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html).
M1 locks exact releases and verifies these contracts against those versions.

Acceptance must cover R43–R58 in addition to the existing milestone cases: R50 fixed groups, R51 closure entries, R54
reset lock, R55 error pages and R56 phone labels, plus event start/end validation, replacement
inheritance, no silent venue rewriting, unpublish/expiry guards, publish without preview, precise form limits/rate
behaviour and a destructive reset only in the isolated test environment. Also cover closed-only result windows,
overlapping closures/restart without future slots, ambiguous replacement conflicts, missing-reference restores,
health/DB-network isolation, jobs failure/restart, no-JS navigation/submission and safely escaped JSON-LD.
Check Unicode form-length boundaries and a partially authenticated staff session visiting public pages.
Build both images, exercise local Compose/Mailpit, and run the scoped Django/MariaDB and browser checks before M6.
Lighthouse scores, production proxy tests, editor usability and owner content approval are measured/manual outcomes;
record actual results or outstanding prerequisites, never claim them from document review alone.

### 9c.10 Analyst clarifications (small defaults, no owner decision needed)

These close small gaps found in the final review. They follow the mock-up and existing decisions; the owner may still
veto them at a milestone review.

- **Local `web` network:** Docker cannot publish a host port from a container attached only to an `internal: true`
  network. In `docker-compose.local.yml`, `web` therefore also joins a normal bridge network (e.g. `edge`) so that
  `127.0.0.1:8080:80` works; `cms` stays on `internal` and the DB network only. Production `web` reaches the internet
  through `proxy`, so its draft is unaffected.
- **Request body limits at nginx:** default `client_max_body_size 1m`; the contact location uses 128 KiB (§9c.7); the
  `/beheer/` location allows **8m** so a 5 MiB image (R21) plus multipart overhead uploads. Gunicorn timeouts allow a
  5 MiB upload plus rendition generation on first view.
- **Root-level files:** nginx serves `/favicon.ico` and `/site.webmanifest` from the collected static files (copied from
  the mock-up into `cms/static`); `<link>` tags use hashed `/static/` paths where possible. `robots.txt` and
  `sitemap.xml` are proxied to Django (R52).
- **Sticky mobile button:** the mock-up has a separate sticky call-to-action ("Gratis proefles aanvragen") next to the
  header button ("Gratis proefles"). Club information therefore holds **two labels** (header button, sticky button)
  and **one shared target** (§9c.6, R22). Both are editor-editable.
- **Copyright line:** `© 2024 – <current year> <club name>`; the start year is a site-settings field (default 2024)
  and the end year is the current year at render time. The Osu! tooltip text and the belt-stripe tooltip text are
  site-settings fields prefilled from the mock-up (§9c.6).
- **Social/SEO metadata:** each page's `og:title`/`og:description`/`<meta name="description">` come from Wagtail's
  title and search-description fields (prefilled from the mock-up); one **default share image** (`og-image.jpg`) is a
  club-information image field used for `og:image` on every page, with alt/size taken from the image.
  Canonical URLs: `/kalender/?maanden=N` canonicalises to `/kalender/`; month pages `/kalender/YYYY/MM/` are indexable
  but not listed in `sitemap.xml`, which lists the five core pages only.
- **Local database bootstrap:** the README contains the SQL to create database/user `fujiyama` and `fujiyama_test`
  with a placeholder instead of a password (§9c.1), and the commands to start Rancher Desktop services in order.

### 9c.11 Efficiency and performance pass (M8, R62): contract

Branch `m8-efficiency`, from the accepted M7 state (R58). The agent works through sections 1–8 in this order, records
every adopted **and** rejected change with its figures, and stops for the owner's OK at the end. Where a section says
"evaluate", the outcome is either a kept change with its before/after figures or a rejection with the reason; both
go into the README table. A change that fails a gate in section 2 is reverted, not "fixed forward" with a weaker gate.

**1. Baseline (before touching anything).** Same machine and Rancher Desktop VM for every measurement, nothing else
heavy running, `seed_content` reset first so the data is identical, three runs per figure, the median is recorded.
The README gets a section "Performance and resources" with the exact commands and a before/after table. Figures:
- *Images and builds:* `docker image ls` sizes of `fuji-yama-cms` and `fuji-yama-web` (and the pinned Matomo and Mailpit
  images, for reference), `docker history` per layer, cold build (`docker build --no-cache`) and warm rebuild after
  editing one template, per target (`cms`, `web`), in seconds.
- *Start-up:* seconds from `docker compose restart cms` until its healthcheck is healthy, and for `web` and `jobs`.
- *Memory and processes* with `docker stats` sampled every second (a small helper in a new top-level `scripts/`
  folder is allowed; it holds no secrets and the `.dockerignore` allow-list keeps it out of every image), for these
  scenarios, recording idle and peak memory, peak PIDs and CPU, `OOMKilled` and restart counts per service:
  **S1** idle, 60 s after healthy; **S2** a burst of 600 GET requests, concurrency 8, spread over the five pages,
  `/kalender/?maanden=12` and one month page; **S3** an administrator and an editor session clicking through the
  dashboard, every list and edit form of the admin menu (§6a; use the local session technique in AGENTS.md "M3 – local
  checks"); **S4** two simultaneous uploads of the largest allowed photo (4000 × 4000 px, 5 MiB JPEG, R21), including
  the first view of the renditions (worst case for the Pillow memory spike); **S5** every `jobs` task run 200 times in a
  row (leak check; RSS growth and open database connections must stay flat); **S6** Matomo web container and archiver
  at idle and during one `core:archive` run, with the `stats` profile up.
- *Transfer* per page (bytes on the wire: HTML, CSS, JS, fonts, images; with and without `Accept-Encoding: gzip`;
  contact page with the ALTCHA files; with and without `MATOMO_URL` set).
- *Database and engine:* SQL query count and total SQL time per request for the five pages, `/kalender/?maanden=12` and
  a month page; for the admin dashboard, the slot, closure, one-off change, activity, trainer, FAQ, message and user
  lists and the Home page editor (administrator and editor); `sessions_between` for the 12-month window
  (median of 20 calls). Each at two data sizes: the **seeded** data, and a **large** dataset built by a test helper
  in the test database only (about 600 activities over five years, 60 closures, 200 one-off changes, 30 FAQ items,
  20 trainers, 5,000 contact messages; never in the development database, never in `seed_content`, R49/R11).
  The number of open `fujiyama` database connections after S2 and S5 (`information_schema.processlist`).
- *Lighthouse* (mobile and desktop, five pages, README method) and the response headers of the five pages, an admin
  page, a static file, a media file and the 404/429 pages (kept verbatim for the header gate).
- *Idle CPU:* `docker stats` CPU % over 5 minutes at idle for each service.

**2. Gates (every one must hold at the end; the report lists each with its actual result).**
1. `uv run pytest` passes (at least the M7 count plus the new tests), `ruff check` and `ruff format --check` are clean,
   `makemigrations --check` is clean. M8 adds **no migration**, except one reversible index migration under section 7.
2. Hardening unchanged (R60 item 7): `cms`/`jobs` run as UID/GID 10001 and `web` as `nginx`, read-only root,
   `cap_drop: ALL`, `no-new-privileges`, memory and PID limits set, gunicorn bound only to the internal alias and
   loopback and unreachable from the database network, the forged-header checks of M1/M7 still pass, Matomo's
   documented exceptions (R59) unchanged and no new exception.
3. Headers unchanged: the captured header sets of section 1 are identical before and after, except `Content-Encoding`,
   `Vary` (gaining `Accept-Encoding`), `Content-Length`/`Transfer-Encoding`, and, on compressed responses only, a weak
   ETag (`W/"..."`) and the missing `Accept-Ranges` (accepted by the owner at M8). The security headers must be present on
   every compressed response and in every nginx `location` (an `add_header` in a location replaces the inherited ones:
   keep the `include` of the security-header files in each location).
4. Lighthouse not lower than the M7 figures: mobile and desktop 100/100/100 and performance ≥ 95 on all five pages
   (Home mobile ≥ 97, as measured in M6).
5. Same output: the rendered HTML of the five pages and three calendar views (default, `?maanden=12`, a month page) is
   byte-identical before and after, with the clock patched (AGENTS.md "M4 – tests"), and the existing schedule/calendar
   tests are untouched. Any refactor of the engine or presentation code keeps those tests as the oracle.
6. Operations intact: a from-scratch `docker compose ... up --build` with a new media volume, `seed_content` reset,
   the README backup/restore round trip, `docker compose config` valid for both compose files, and no `OOMKilled`
   and restart count 0 for every service in S1–S6.
7. Both images still build from a clean checkout with no network access beyond the pinned base images and the locked
   dependencies (R57); no new dependency in `uv.lock` or in any image, no new third-party origin (CSP unchanged).

**3. Dockerfile and images.**
- *Bytecode:* the image has no `.pyc` files (`PYTHONDONTWRITEBYTECODE=1` is needed for the read-only root), so every
  start compiles all modules. Evaluate compiling at build time (`UV_COMPILE_BYTECODE=1` for the dependency install and
  `python -m compileall -q -j 0 /app` for the project, root-owned and world-readable like the rest of `/app`), keeping
  `PYTHONDONTWRITEBYTECODE=1` at runtime. Keep it when start-up and S1/S2 CPU improve; report the size cost.
- *Test and dev files:* the `cms` image copies the whole `cms/` tree, including `**/tests/`, `test_*.py`, `conftest.py`
  and `fujiyama/settings/test.py`. Evaluate excluding them with lines added **after** the `!cms/` entry of
  `.dockerignore` (later rules win). First prove by `grep` and by the gate-6 stack run that no production module,
  management command or template imports them; `seed/`, `locale/` (including the compiled `.mo`), `static/` and the
  content modules stay.
- *Build cache:* the dependency layer must not rebuild on a code-only change (check the "warm rebuild" figure).
  Evaluate BuildKit cache mounts for the `uv` cache and for `apt` in the **builder** stage only (they never end up in a
  layer of the final images) and report the effect on a build after a dependency change. Confirm that a change in
  Python code that leaves the collected static files identical does not rebuild or re-transfer the `web` static layer.
- *`web` base image:* evaluate the `-alpine-slim` variant of the **same pinned nginx and Alpine versions** (the tag
  `nginx:1.31.10-alpine3.24-slim` exists). Accept it only if `nginx -t` passes with the generated configuration and the
  M1/M6 stack checks pass (client IP handling, `limit_req` and 429 pages, `resolver`, security headers, healthcheck,
  gzip and `gzip_static` from section 6); keep the pinning style and bump nothing else.
- Not in scope here: another Python base (no Alpine or distroless: musl wheels for Pillow and `mysqlclient` and the
  Python-based healthchecks), removing or hand-pruning packages in `site-packages` (Pillow and `pillow-heif` with their
  libraries are about 41 MB, but both are Wagtail dependencies), and pinning base images by digest (R60).

**4. Runtime memory and CPU (`cms`, `jobs`).** Evaluate the following against S1, S2 and S4, one change at a time, in
this order, and keep the combination with the lowest peak that passes every gate. The bind addresses and
`--timeout 30` of §9c.1 stay as they are, and `GUNICORN_WORKERS` stays an environment override.
- `gunicorn --preload`: shares the imported Django/Wagtail code between the workers (copy-on-write). It is safe here
  only because migrations and bootstrap run in the separate `startup` subprocess and the master opens no database
  connection; prove it (connection count and a test that each worker has its own connection).
- `--max-requests 1000 --max-requests-jitter 100`: recycles workers to bound slow growth (Pillow, glibc fragmentation);
  check under S2 that recycling gives no 502 and no failed request.
- `MALLOC_ARENA_MAX=2` in the environment of `cms` and `jobs` (glibc keeps per-thread arenas that inflate the resident
  size), set in the compose files, not in code.
- `--worker-class gthread` with `--threads 2` to 4: only if S4 shows a lower peak than separate sync workers and S2
  has no errors. **Never fewer than 2 worker processes** (analyst default: one process busy with an upload or a first
  rendition must not stall the site). The database connections follow workers × threads (`CONN_MAX_AGE=60`): the total
  open `fujiyama` connections including `jobs` stay at 12 or fewer (the shared MariaDB allows 151 in total).
- `jobs`: S5 shows no growth; each task closes stale database connections afterwards (`close_old_connections`). If the
  process can be made smaller by cheap, behaviour-neutral means (for example the same environment settings), do it;
  otherwise only re-tune the limit.
- If the M7 hardening did not already set it, `WAGTAILIMAGES_MAX_IMAGE_PIXELS` is set to 16,000,000 (the R21 maximum of
  4000 × 4000) so that an oversized image is refused before it is decoded; verify that a valid 4000 × 4000 upload is
  still accepted.
- Check that the production settings keep Django's cached template loader (no custom `loaders` override) and the
  hashed static storage; fix if not.

**5. Compose files (production and local, identical in these respects).**
- *Log rotation:* Docker's default `json-file` driver keeps logs forever, which fills the server disk over time. Every
  service, including `jobs`, `mailpit`, Matomo and its archiver, gets `logging: { driver: json-file, options:
  { max-size: "10m", max-file: "3" } }`. Verify with `docker inspect -f '{{.HostConfig.LogConfig}}'`. Applications keep
  logging to stdout/stderr (the root file system stays read-only).
- *tmpfs sizes:* `tmpfs: [/tmp]` has no size limit and counts as memory. Set explicit sizes after measuring (analyst
  starting values: `cms` 64m, `jobs` 16m, `web` 32m: the 8m admin body limit, the 5 MiB upload, gunicorn heartbeat
  files, nginx temp paths and the generated configuration), and prove with S3/S4 (upload, login, a deliberately
  oversized body giving the Dutch 413 page) that no request hits "no space left".
- *Limits from evidence:* new `mem_limit` of each service = 1.3 × the highest peak seen in S1–S6 for it, rounded up to the
  next 32 MiB; `pids_limit` = 2 × the highest PID count seen, at least 64. A limit is never lowered below what S4 needs
  (the Pillow worst case from M6 was about 410 MiB for `cms` with two workers). Matomo and its archiver get their limits
  by the same rule. The README table lists service, old limit, observed peak, new limit and the scenario that
  decided it; R20 and the §3a draft are updated to the final numbers.

**6. nginx (`web`).** Today nothing is compressed by `web` (nginx-proxy-manager may compress, but the plan must not
depend on it; a response already carrying `Content-Encoding` is never compressed twice).
- *Compression:* `gzip on`, `gzip_vary on`, `gzip_proxied any`, `gzip_comp_level 5`, `gzip_min_length 512`,
  `gzip_types` for CSS, JavaScript, JSON, the web manifest, SVG, XML (the sitemap) and plain text (HTML is always
  included; images and woff2 fonts are already compressed and stay out). `gzip off` in `/beheer/` (every `location`
  under it, including the login and reset locations) and in `location = /contact/`: those responses carry per-visitor
  secrets or reflect user input, which compression can leak (BREACH). Before enabling it, check that no other public
  page embeds a per-visitor token; if one does, exclude it too.
- *Pre-compressed static files:* evaluate `gzip_static on` with `.gz` copies of the hashed text files made in the `web`
  build stage (`gzip -9 -k`, text types only), which saves CPU and gives the best ratio; the module is present in the
  official image. The unhashed copies that `collectstatic` keeps next to the hashed ones (used by the error pages) are
  compressed as well or excluded, never half-served.
- *Caching headers:* audit only. Hashed static files are `immutable` for a year, the rest of `/static/`, `/media/`,
  the favicon and the manifest are one hour or one day. Change a value only with proof that it is safe (for example
  that a replaced photo always gets a new file name) and a figure that justifies it; otherwise report "audited, no
  change". HTML stays uncached (R18).
- Keep `worker_processes 1`, `worker_connections 512` and the minimal access log. Brotli is not available in the
  official image and a custom nginx build is out of scope.
- Verify with `curl -H "Accept-Encoding: gzip"`: `Content-Encoding: gzip` and `Vary: Accept-Encoding` on compressible
  public responses, none on `/beheer/` and `/contact/`, identical decoded bodies, the security headers present on every
  one (gate 3), and the byte savings of section 1.

**7. Application and database.**
- *Query counts:* for every page and admin screen of section 1, find N+1 and repeated queries in **our** code (page
  models, `presentation.py`, selectors, dashboard panels, listing columns) at both data sizes and fix them
  (`select_related`/`prefetch_related`, reuse within the request, no work in templates). Wagtail's own admin queries
  are not touched. Lock the result with a test module (for example `core/tests/test_query_counts.py`) that asserts a
  query-count **ceiling** equal to the measured number for the five public pages, `/kalender/?maanden=12` and a month
  page at the large data size. Query counts are deterministic; never assert wall-clock time in a test.
- *Engine:* if the 12-month `sessions_between` call or the calendar view takes more than 50 ms server time at the large
  data size (analyst goal; report the real figure either way), profile it (`cProfile`) and remove the hot spots without
  changing results (gate 5; the M3–M5 tests are the oracle; add tests for any branch they do not cover).
- *Indexes:* run `EXPLAIN` for the queries behind the figures above on the large dataset. Add an index only where a
  query on a table with at least 1,000 rows scans without an index and takes more than 10 ms; ship it as one explicit,
  reversible migration, described in the report (back up first, §9c.1). Otherwise report "no index needed".
- *First view after a reseed:* measure the first request of each public page against the second (renditions are made
  on first use). If the first request is slower than 1.5 s, let `seed_content` create the renditions used by the
  five pages at the end of the reset (it is already a destructive maintenance command); an editor's later photo
  change keeps the first-view cost and is documented, not engineered away.
- *Database connections:* S2 and S5 prove that the number of open `fujiyama` connections stays flat and within the
  bound of section 4.

**8. Matomo (only when the M7 stack exists; skip with the reason if M7 deferred it).** Measure S6 and the Lighthouse
and transfer figures with `MATOMO_URL` unset and set. Evaluate tuning the Apache MPM (prefork: fewer start servers and
spare servers, a lower `MaxRequestWorkers`, a `MaxConnectionsPerChild`) and the PHP `memory_limit`/OPcache sizes through
version-controlled configuration files in `docker/`, mounted read-only like the headers file of R59 (4), never by
editing files in the running container. Matomo must still complete its installation wizard, archive on schedule and
serve `matomo.js`/`matomo.php`; none of R59's settings or hardening exceptions change.

**Out of scope for M8 (each needs the owner's approval and a plan change):** new services or dependencies (Redis,
memcached, Varnish, a CDN, a connection pooler, Node-based build or minify tools), any page, HTML or micro-caching
(R18), a custom nginx build or Brotli, changes to `INSTALLED_APPS` or removal of Wagtail features, changes to the R21
image limits or to the look, texts or behaviour of any page, tuning on the production server (M9), security scanning
(R60) and backups (R7).

**Deliverables.** (1) The README section "Performance and resources": method and commands, scenarios S1–S6, the
before/after table for every figure of section 1, the adopted and rejected changes with their reasons, and the final
limits table. (2) The code and configuration changes (Dockerfile, `.dockerignore`, `entrypoint.py`, both compose files,
nginx files, settings, `scripts/`, tests). (3) `AGENTS.md`: "M8" lessons at the end of "Lessons learned", and its
Docker/deployment lines corrected if any command or rule changed. (4) PLAN-2.md: R20 and the §3a draft updated to the
final limits, an "M8" status paragraph, and the handover rewritten for M9, including the figures M9 must compare
the first production `docker stats` with. (5) The R58 milestone report: gates 1–7 with actual results, adopted and
rejected changes, anything not measurable locally, then wait for the owner's OK. Figures that were not measured are
reported as such, never estimated.

**Analyst defaults (not owner decisions; the owner may override any of them):** at least two gunicorn worker processes;
compression only for the content types and locations of section 6; `json-file` rotation of 10 MB × 3 files per
container; the tmpfs starting sizes and the limit formula of section 5; the large dataset of section 1; the 50 ms
engine goal and the 1.5 s first-view threshold; Python slim and nginx Alpine stay the base image families.
Reduction targets are goals, not gates, and are reported with the real outcome: `cms` idle memory at least 15 % below
the baseline (about 179 MiB at M6), `jobs` not higher, the `web` image well below its 115 MB if the slim variant is
accepted, a faster start of `cms` (7 s at M6) and HTML plus CSS/JS transfer at least 60 % smaller with gzip.

## 10. Notes

- `AGENTS.md` was rewritten for this project (it previously described the unrelated MovieDB project).
- The editor is non-technical (§6a); this is a hard requirement for every admin screen and is also in `AGENTS.md`.
