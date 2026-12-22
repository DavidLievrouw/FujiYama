# Fuji-Yama Karate Wachtebeke – AI Agent Guide

## Project overview

- **Product:** the website of the karate club Fuji-Yama Karate Wachtebeke (Shotokan, Wachtebeke, Belgium). Five pages:
  Home, Training, Kalender, Over ons, Contact. **The UI is Dutch (nl-BE).** Everything else is English: code,
  identifiers, database, docs, logs and commits.
- **Phase 1 (done):** an approved static mock-up in `mockup/` (plain HTML/CSS/JS, nginx container). It is the visual
  and content reference. Do not restyle it without the owner's approval.
- **Phase 2 (decided, see PLAN-2.md):** Wagtail (Python/Django) with the shared MariaDB (database and dedicated user
  `fujiyama`), Docker on Ubuntu behind nginx-proxy-manager. Admin at `/beheer/` (same host), 2FA via `wagtail-2fa`
  (required for administrators, optional for editors). Phase 1 planning and decisions: [`PLAN.md`](PLAN.md).
- **The site editor is a non-technical person.** Every editor-facing feature must be usable without technical
  knowledge: Dutch labels, help texts, safe defaults, validation messages that say what to fix, no jargon, no
  free-form HTML or code. Prefer one obvious place per piece of information (enter once, shown everywhere).
- Page sections and their order follow the fixed mock-up; no page builder. Trainers/bestuur is a variable-length
  list: editors can add, remove and reorder trainers within that section without changing the page layout.
- **Precedence:** AGENTS.md holds the conventions, the PLAN files the product spec. If they, or a document and the code,
  disagree, stop and ask the owner before choosing. Record the answer in the relevant plan.

## Agent behavior

- Ignore `prompt-history.txt` (wherever it is): the owner's private file. Never read, search, quote, edit, delete or
  stage it; exclude it from searches, diffs and commits.
- Examine the existing code and working tree before changing files. Preserve unrelated user changes.
- Follow existing patterns; make complete, focused changes without unrelated cleanup.
- Ask before making product, content or data-model decisions that are not established by code or documentation. Ask
  questions one at a time.
- Keep secrets, credentials, SMTP settings, personal data and visitor messages out of source, logs and test output.
- Validate submitted data on the server. Report failures through the standard error/logging/UI mechanisms; do not hide
  them behind broad catches or success-shaped fallbacks.
- Update directly related documentation (README, PLAN files, the Dutch editor guide) when behavior changes. From M6
  the guide is the admin page `/beheer/handleiding/` (a template plus screenshots in the repo): update it, and its
  screenshots, in the same change as the editor-facing behaviour it describes.
- Commits: English, imperative, short.

## Language and content

- Visible text, page titles, URLs, admin labels and help texts are Dutch. Dates `dd/MM/yyyy`, 24 h time, Monday first.
- Dutch terms: *trainingsuren*, *proefles* (three free trial lessons), *Senioren (12+)* and *Junioren (6+)*,
  *gordelexamen*, *vriendjestraining/open training*, *geen training*.
- Club facts (location Vrije Basisschool Sint-Laurens, Dr. Jules Persynplein 5, 9185 Lochristi (Wachtebeke); trainer names;
  contact details) are content, kept in one place, never hard-coded in several templates.
- In the mock-up, sample data (calendar, FAQ, history text) stays clearly marked as sample. In phase 2 the CMS has no
  sample flag or badge: seeded content is ordinary content that editors or the administrator edit or delete.

## Design, accessibility, performance (carried over from phase 1)

- Dark and bold theme, red accent, Japanese-minimal accents (kanji with Dutch tooltips). Design tokens live in
  `:root` of the stylesheet. Mobile first; verify at 390 px and 1440 px.
- Self-hosted fonts and assets only; no CDNs, third-party analytics or third-party embeds. Only the map and Facebook
  links go out. The one exception is the owner-approved, self-hosted, cookieless Matomo (PLAN-2.md, R59; planned for M7,
  not implemented before it): no cookies, no banner, no tracker in the admin or for signed-in users.
- Strict CSP: no inline scripts or styles (use a per-request nonce if inline is unavoidable). Adding any third-party
  origin needs the owner's approval and a CSP change in `docker/security-headers.conf` (or its successor); the Matomo
  origin (R59) is approved and is added only when `MATOMO_URL` is set.
- Accessibility is a requirement: skip link, focus styles, contrast, alt text for every informative image, labelled form
  fields, keyboard-operable menu and tooltips, `lang` attributes for Japanese text.
- Targets (Lighthouse, mobile): accessibility, best practices and SEO 100, performance ≥ 95. Keep markup semantic.
- Images: responsive (`srcset`, explicit width/height, lazy below the fold), sized to need.

## Phase 2 architecture rules (once implemented)

- The training schedule is data: recurring slots, closure periods, per-date overrides, computed by one function used by
  the Training page, the home page hours and the calendar. Never duplicate hours as text.
- Training schedule rules: closures apply to all groups by default and can be limited to one group. Default location
  is the Sporthal Sint-Laurens at the school address, overridable per slot, override or event.
- Periods without training are entered under Training and shown automatically in the calendar, never as a manual
  activity with a "vakantie/geen training" category (PLAN-2.md, R41).
- Calendar: default view is a rolling window from today to the end of the *next* month, not paged; "Toon meer" adds one
  month per click (max 12 months ahead); month selector and
  archive (past events are kept forever). Activities have one date; only training closures use date ranges.
  Every activity requires a start time; end time is optional and must be later on the same date.
  Website calendar only: no calendar exports, downloads or subscriptions
  (PLAN-2.md, R35).
- Seeding is an explicit **full reset**: `seed_content --confirm-reset=fujiyama` clears all site application data
  (including accounts/2FA, messages/history and uploaded media), then recreates the administrator and initial content.
  Stop site services and back up first; never reset at startup, build, migration or deploy, or touch other shared
  databases/volumes. The seed adds only real club activities, never invented ones (owner decision, M5). In
  production (`DJANGO_DEBUG=false`) it also needs `ALLOW_DESTRUCTIVE_RESET=yes` for that single run (PLAN-2.md, R54).
  No sample flags, badges or bulk-delete machinery; the owner reviews content before go-live (PLAN-2.md, R49).
- The admin is Dutch, with roles: administrator (2FA required; can create other administrators and editors) and editors
  (about 4-5 accounts, 2FA optional; edit content and club info, cannot manage users or technical settings).
  Everyone can manage their own authenticator; only 2FA-verified administrators can reset other users' devices.
  Editors may publish changes but cannot unpublish the five core pages; preview is recommended, not compulsory.
- Training groups are fixed: Senioren (12+) and Junioren (6+). Editors change only age label, note and order
  (PLAN-2.md, R50). Public error pages are Dutch and styled (R55). The site is always indexable (R52).
- Implementation runs one milestone at a time on its own branch; stop for the owner's OK after each milestone, and
  never deploy to production or replace the live mock-up (PLAN-2.md, R53, R58). Tooling: `uv`, `ruff`,
  `pytest-django` on MariaDB `fujiyama_test`, Playwright; CI only for tagged releases: tests, then images to GHCR,
  no automatic deploy (R57, runbook 3.2).
- The time zone is `Europe/Brussels`; store dates as dates and times as times, never as strings. Test summer break, DST
  changes and year boundaries.
- Admin: Dutch UI, separate path (`/beheer/`), HTTPS only, throttled login, roles (administrators manage users, editors
  do not). Editors can never break the layout: structured fields and blocks instead of free HTML.
- Public pages are server-rendered and work without JavaScript; JS only enhances (menu, tooltips, form). The one
  exception, from M7: sending the contact form needs JavaScript for ALTCHA; without it a Dutch notice points to the
  club e-mail and phone numbers (PLAN-2.md, R61).
- **Contact form:** messages are stored in the admin (visible to administrators and editors, deleted after 12 months);
  e-mail notifications go to the club contact address in site settings and are switched on through SMTP environment
  variables once an account exists. CSRF, honeypot, rate limit; from M7 also a self-hosted ALTCHA proof of work
  (PLAN-2.md, R61); never log message content.
  Name maximum 120 characters, message maximum 5,000; minimum signed form age 2 seconds; nginx POST rate 5/min/IP
  with burst 5. Preserve input with explicit errors and prevent accidental duplicate submissions (PLAN-2.md, R48).
- Changing the club default venue never silently rewrites saved activities or one-off changes; new records and
  recurring trainings using the default follow the updated value (PLAN-2.md, R45).
- Use parameterized queries / the ORM only. Database collation case- and accent-insensitive; `utf8mb4` end to end.
- Migrations are explicit, reversible where possible, and preserve existing data.

## Deployment and operations

- **Hosts and networks:** production `https://fuji-yama.dalion.eu` (moves to `www.fuji-yama-karate.be` at go-live;
  hostname/DNS migration is out of scope), Docker networks `proxy` (nginx-proxy-manager) and `motorsports_net` (shared
  MariaDB). Local development: Rancher Desktop (dockerd engine), `docker-compose.local.yml`, `http://localhost:8080`,
  the existing local MariaDB container `mariadb` on the bridge `mariadb_default`, Mailpit for mail. Database and user
  `fujiyama`; the password only in `.env`/`.env.local` (git-ignored), never in files, logs or commits.
- From M7 (PLAN-2.md, R59): a self-hosted Matomo (own host `stats.<site host>`, own database/user `matomo`, pinned
  official image, joins `proxy` and the database network, no host port). The `seed_content` reset never touches it.
- Docker image: base images pinned; production uses `docker-compose.yml`, local uses `docker-compose.local.yml`.
- Docker image behind nginx-proxy-manager (TLS terminated there); the container publishes no host port, joins the
  external proxy network, runs as non-root with a read-only root filesystem, dropped capabilities and memory/PID limits
  (see `Dockerfile`, `docker-compose.yml`, `docker/`).
- `SITE_URL` (default `https://fuji-yama.dalion.eu`) fills `og:image`, `og:url` and canonical URLs; one image works for
  any host name.
- Secrets come from the environment or mounted secret files, never from the repo. Take a database and media backup
  before deploying a version with migrations.
- Pin base image versions; bump deliberately.

## Working in this repository

- Formatting: `.editorconfig` (UTF-8, LF, 4 spaces; HTML/CSS/JS/YAML use 2 spaces as the existing files do) and
  `.csharpierrc.yaml`/`.csharpierignore` only apply if C# is introduced.
- Mock-up preview: `cd mockup; python -m http.server 8099`.
- Phase 2 lives in `cms/` (uv; run everything with `uv run` inside `cms/`): `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run pytest` (needs the local MariaDB and `fujiyama_test`). Images:
  `docker build --target cms -t fuji-yama-cms:latest .` and `--target web -t fuji-yama-web:latest .`. Local stack:
  `docker compose --env-file .env.local -f docker-compose.local.yml up --build`. Details: `README.md`.
- Header, footer and menu are repeated in each mock-up page: change all five files together (a CMS removes this).
- Before finishing a task: run the relevant checks (build/tests/Lighthouse if applicable), inspect the final diff, and
  ensure no secrets, generated artifacts or unrelated changes are included.

## Lessons learned (phase 2)

Verified pitfalls; check them before debugging from scratch. Add new ones at the end of each milestone.

- **Environment:** `python` is not on PATH on the dev machine; use `uv run` in `cms/`. Tests run on the host against
  MariaDB `127.0.0.1:3306` with `fujiyama.settings.test`, which loads the repo-root `.env.local` via `setdefault`: do not
  export conflicting `DB_*`, `DJANGO_SETTINGS_MODULE` or `SITE_URL` variables in the shell. Management commands that
  need no database env (e.g. `makemigrations --check`) take `--settings=fujiyama.settings.test`.
- **Wagtail 7.4:** `wagtail.documents` must be installed or the admin templates fail (the menu item is hidden instead).
  `django_otp.middleware.OTPMiddleware` must follow `AuthenticationMiddleware`, otherwise `request.user.is_verified` is
  missing and the 2FA menu hook crashes. `PermissionDenied` inside admin views becomes a 302 to `/beheer/` with a
  message, not a 403: assert that in tests. Account-form fields are prefixed (`password-old_password`) and all panels are
  bound (first/last name required): build test posts by scraping the form (`account_form_data` in `conftest.py`).
- **Migrations:** `HomePage` must not share `0001` with the custom `User` (circular dependency with `wagtailcore`).
- **Axes:** use a constant user agent and the canonical e-mail as identity; trust only `X-Real-IP` set by our own nginx.
- **Docker:** a new named volume copies the ownership of whichever image mounts it first, so every image mounting
  `/media` must have it owned by UID 10001. Shell scripts may be checked out with CRLF: the Dockerfile strips `\r`.
  A regex with `{n}` inside an nginx `map` must be quoted. `mysqlclient` needs `libmariadb-dev` + `pkg-config` to build
  and `libmariadb3` at runtime. The `web` healthcheck uses the loopback-only `/_web_ok`; the application check is the
  proxied `/healthz`.
- **Verification habit:** after any nginx or compose change, rebuild and run the stack, then check status codes, headers
  (public vs admin), forged `X-Forwarded-For`/`X-Real-IP`, and that gunicorn is unreachable from the database network.
- **M2 – Wagtail:** `Page.save` runs `full_clean`, so a `null=True` foreign key without `blank=True` makes page creation
  fail. `GroupPagePermission` takes a `permission` (the `change_page`/`publish_page` Permission objects), not a
  `permission_type`. Set `settings_panels = []` on page models to remove scheduled publishing and expiry (R46). Hook
  signatures: `before_unpublish_page(request, page)`, `before_delete_page(request, page)`,
  `before_move_page(request, page_to_move, destination)`, `before_copy_page(request, page)`,
  `before_bulk_action(request, action_type, objects, action_class_instance)`. A `BaseSiteSetting` row exists only after
  the first save: tests that change it use `update_or_create(site=...)`. `MenuItem` has no badge; put the count in the label.
- **M2 – Django/ruff:** constants such as `MAX_*_LENGTH` defined at module level in `models.py` are not attributes of the
  model class. Ruff S105 flags names containing "token" (`FORM_EXPIRED`, a `noqa` on the signing salt). A signed token's
  inner timestamp is not its signature age: expire-tests must patch `time.time`. `makemigrations` asks for defaults on
  non-null additions even non-interactively: patch `NonInteractiveMigrationQuestioner.ask_not_null_addition` for one run.
- **M2 – nginx:** `limit_req_dry_run on` plus `proxy_set_header X-Limit-Req-Status $limit_req_status` lets Django answer
  429 with the visitor's input kept; an empty header value is dropped by nginx, so clients cannot forge it. Add
  `client_max_body_size` explicitly where a plan states a body cap (413 verified).
- **M2 – shell habits:** do not leave `out.txt`/`err.txt` or `*.tmp` files in the repo; curl cannot take a 140 kB argument,
  use `--data-binary @file`. After an IDE or agent crash, check for orphaned background `python` processes and stray
  large files (a runaway helper script once wrote a 7 GB `out.txt`); stop them by PID and delete the files.
- **M2 – images:** an `<img>` with `width`/`height` attributes keeps that fixed pixel height when CSS only sets `width: 100%`
  and `aspect-ratio`, so photos became taller than in the mock-up. The base stylesheet therefore sets `img { height: auto }`.
  Do not crop on the server (`ratio=`) where the mock-up crops in CSS with `object-fit`/`object-position`: the
  server crop is centred and ignores `object-position`. Compare element sizes and screenshots against `mockup/`
  (served with `python -m http.server`) for every visual change.
- **M2 – plan documents:** PLAN-2.md holds the decisions and the milestone status/handover; AGENTS.md holds the
  pitfalls. Record each milestone's lessons here at its end and add a pointer in the plan's status paragraph.
- **M3 – Wagtail snippets:** the URL namespaces are `wagtailsnippets_<app>_<model>` (e.g.
  `wagtailsnippets_training_trainingslot:add|edit|delete|list`); the viewset `name` does not change them. Put the
  panels in the viewset (`edit_handler = ObjectList([...], base_form_class=...)`) when the form has form-only fields.
  The first `list_display` entry must be a model attribute such as `"__str__"`: it becomes the title column with the
  edit link and row buttons, while a custom `Column` first leaves rows without any link (posting straight to the URLs in
  tests will not notice, so assert the listing HTML). `before_bulk_action` bypasses a viewset's permission policy, so
  guard bulk delete in that hook as well (R50, R30). `before_delete_snippet(request, instances)` and
  `before_bulk_action` also fire for snippets, so page-only hooks must ignore non-page objects. Wrapping
  `edit_view_class` also covers restoring a revision. `ParentalManyToManyField` values need `.add()` then `.save()`.
- **M3 – training engine:** the clock lives in `training/clock.py`; tests patch `training.clock.now` (frozen at
  Wednesday 16/12/2026 13:00 Brussels in the training tests). Validation lives in `training/rules.py` and is called by
  the forms with the DB original loaded by pk, so crafted posts and revision restores are held to the same rules.
  Schedule writes take a row lock on the default `Site` (`serialized_changes`). History (R30) means occurrences whose
  start instant is not after now: a slot keeps its history signature, cannot be backdated or deleted, only stopped for
  the future. `CalendarEvent` is M5; the engine already takes `EventData` and `events.visible_events_between()` is the
  seam. The dashboard warning only names a break while a closure covers today.
- **M3 – tooling:** run `pytest` with `--show-capture=no`: Wagtail's INFO logs flood the output otherwise (and `-s`
  prints them anyway). Ruff DJ012 flags model members in the wrong order (fields, `Meta`, `__str__`, then methods).
  Working-copy files use CRLF: multi-line PowerShell string replaces do not match, use the edit tool.
- **M3 – local checks:** to look at admin pages without the 2FA/password-change flow, create a session with
  `Client().force_login(user)` plus a throwaway confirmed `TOTPDevice` in `manage.py shell` inside the `cms` container,
  clear `must_change_password`, and pass the session cookie to Playwright. Local data only; reseed resets it.
- **M4 – presentation layer:** templates never compute hours. `training/presentation.py` turns the engine's sessions
  into small frozen dataclasses (`home_hours()`, `training_schedule()`) and is tested without a database; the page
  models only put them in the context. Keep new texts (labels, restart lines) there, not in templates.
- **M4 – tests:** on a `ParentalManyToManyField` (`ClosurePeriod.groups`) an `.add()` is lost unless `.save()` follows.
  To see time-dependent states (Nu training, a running break) in the browser, render the page with `training.clock.now`
  patched in `manage.py shell` inside the container and serve that HTML to Playwright with `page.route` (the handler
  receives `(route, request)`: do not use a default argument as the second parameter).
- **M4 – text wrapping:** `format_hours` joins a range with no-break spaces *and* a word joiner (U+2060) after the
  dash: browsers may break after a dash even before a no-break space. Tests that collapse whitespace (`text()` in
  `test_pages.py`) strip the word joiner.
- **M4 – fresh machine:** git-ignored files (`.env.local`, `cms/.venv`) do not travel. Recreate `.env.local` from
  `.env.local.example` with new random secrets (never print them), create the databases and user as in `README.md`,
  `uv sync`, then `uv run playwright install chromium`. PowerShell's `[IO.File]` resolves relative paths against the
  process directory, not the `cd` location: pass absolute paths.
- **M4 – account page:** the built-in `account/` URL can only be overridden in the project `urls.py` before the Wagtail
  include (`GuidedAccountView`). Wagtail's `PasswordChangeForm` makes all three fields optional and its panel binds
  only when a new password is filled in: an empty save then says "saved". `.login .login-form .w-field__errors` is
  `display: none`, so a form on a `login`-styled page must not carry the `login-form` class.
- **M4 – review feedback:** name who an item applies to, not who it leaves out ("Beperkte training – Senioren", not
  "Geen training – Alleen junioren"); red means "no training at all" only. Admin screens a non-technical editor meets
  first should offer one action at a time. Before reporting a form done, submit it empty in the browser: test-client
  checks do not see CSS that hides errors.
- **M4 – tooling:** if pytest fails at setup with `PermissionError` on `%TEMP%\pytest-of-<user>`, the folder lost its
  permissions (seen after stopping a running suite): run with `--basetemp=<other folder>` and tell the owner instead of
  changing ACLs. Do not rebuild the stack or stop a suite mid-run when you need its result; rerun after code changes.
- **M4 – Wagtail account internals:** `AccountView.post` renders `self.template_name` directly (make it a property to
  switch templates); the admin sidebar always includes search, so a menu-less page extends `wagtailadmin/admin_base.html`.
  A test `Client` in `manage.py shell` has no `response.context` unless `setup_test_environment()` runs first.
- **M5 – calendar engine:** an activity takes over only a REPLACED session with the same group *and* the same start.
  An activity that starts earlier than the training it replaces (exam 19:30, training 20:00) needs a replacement override
  with explicit times equal to the activity's start, otherwise both show. The calendar shows an override only when its
  `calendar_source` is "override"; one taken over by an activity appears once, as the activity.
- **M5 – Wagtail/Django:** `@path`/`@re_path` routes need `wagtail.contrib.routable_page` in `INSTALLED_APPS`.
  Django's Dutch required message is "Dit is een verplicht veld.": a required M2M field never reaches our own
  "Kies minstens één groep." (only crafted posts or restored revisions do). Keep keyword names of test helpers distinct
  from model fields (`groups=` clashed).
- **M5 – CSS/browser checks:** the global `section { padding: 4.5rem 0 }` also hits nested sections (each calendar month
  got huge gaps): reset it on nested sections. The strict CSP blocks Playwright's `add_style_tag`; hide the sticky CTA
  with `page.evaluate(...)` instead. `canonical_url` drops the query string, so `?maanden=` views canonicalise to
  `/kalender/`.
- **M5 – content:** Wachtebeke merged into Lochristi but kept postcode 9185: addresses read "9185 Lochristi
  (Wachtebeke)". Real club events and replacements live in `core/content.py` (`ACTIVITIES`, `REPLACEMENTS`); seeding
  skips replacements already in the past.
- **M5 – PowerShell scripting:** `@(@('a','b'))` flattens to `@('a','b')`, so a replace table with a single pair loops
  over the two strings and replaces single characters. Use the edit tool for one-off doc edits, or `,@('a','b')`.
  Admin language checks: Wagtail's Dutch catalogs are complete; English seen in the admin is Wagtail jargon or
  untranslated values (see the M6 notes in PLAN-2.md), not a missing locale.
- **M6 – Wagtail users:** Wagtail 7.4 ignores `WAGTAIL_USER_EDIT_FORM`/`WAGTAIL_USER_CREATION_FORM`; the forms come
  from a custom `UserViewSet.get_form_class`, registered through `WagtailUsersAppConfig.user_viewset` (our
  `core.apps.UsersConfig` replaces `wagtail.users` in `INSTALLED_APPS`, label unchanged). `BooleanColumn` renders
  "True"/"False": use a column with our own Ja/Nee cell template.
- **M6 – admin language:** override Wagtail/Django wording in the project catalog `cms/locale/nl/LC_MESSAGES/django.po`
  (`LOCALE_PATHS` wins over app catalogs) and run `compile_admin_messages` (stdlib, no gettext tools on the machine);
  find msgids by searching `.venv\Lib\site-packages` with PowerShell, since ripgrep skips the git-ignored `.venv`.
  Strings translated at import time (`gettext`, not `gettext_lazy`, e.g. the redirect filters) stay English. A snippet
  chooser widget on a FK renders English ("Choose another …"): use `forms.Select`. The root page title is data, not a
  catalog string. Wagtail's inspect view formats datetimes with `|localize` in UTC: convert with `timezone.localtime`.
- **M6 – admin menus and buttons:** menu items are not sorted by our expectations (set `order`); *Gebruikers* lives in
  the settings submenu (`construct_settings_menu`). Listing title columns link to the edit view, not inspect; reorder
  ("Pas item volgorde aan") and similar actions hide in the "⋯" menu: promote them to `HeaderButton`s. Dropdown items
  are not in the DOM until the dropdown opens: open it in Playwright before asserting. To hide page actions (move,
  copy, delete, unpublish), return a custom `PagePermissionTester` from `permissions_for_user`; the hooks stay the
  protection. `WAGTAILADMIN_PERMITTED_LANGUAGES` with one entry plus one `WAGTAIL_USER_TIME_ZONES` hides the account's
  locale panel.
- **M6 – tests:** `verified_admin_client` returns the same `client` fixture: log a second user in with a separate
  `Client()`, or the second login replaces the first. Wagtail's xdsoft date pickers stay open over the form in
  Playwright screenshots: hide `.xdsoft_datetimepicker` with `page.evaluate` before the shot. `Select-String -NotMatch`
  is case-insensitive ("INFO" also drops "clubinformation").
- **M6 – Lighthouse:** run 13.x through `npx --yes lighthouse` with `CHROME_PATH` set to Playwright's Chromium and
  `--chrome-flags="--headless --no-sandbox"` (`--headless=new` fails with NO_NAVSTART; the old mode does too now and
  then: retry). A menu collapsed by a deferred script causes a large CLS: set the `.js` class from a small script in
  `<head>` (`js/nav.js`, event delegation). The red hanko (`#0e0f11` on `#e0212b`, 4.03:1) passes only as large bold
  text (≥ 18.66 px). Preload the LCP hero (`fetchpriority=high`) and serve it as WebP.
- **M6 – operations:** dump with `mariadb-dump --result-file` inside the container and `docker cp` it out (PowerShell
  redirection re-encodes); restore the media tar as root so files keep UID 10001. A freshly added management command
  is "Unknown" in the running container until the stack is rebuilt.
- **M6 – Wagtail menus and search:** the "Pagina's" sidebar flyout (`ExplorerMenuItem`, a React page tree) links page
  names to the explore view, an empty grid for leaf pages; replace it in `construct_main_menu` with a plain `MenuItem`
  to the Home listing (administrators would otherwise land on the root level that says "configure a site"). The sidebar
  search covers only the Pages, Images and Documents search areas, i.e. titles; snippets (activities, trainers, FAQ)
  are never searched and no hook removes the built-in areas. The sidebar shows the box only while
  `admin_search_areas.search_items_for_request` returns something, so `CoreConfig.ready()` makes it return nothing
  (owner decision: a search that does not search everything misleads editors). Lists keep their own search box.
- **M6 – Wagtail forms:** the time picker is xdsoft: `AdminTimeInput.get_config()` feeds both the inline script and
  the telepath adapter, so a subclass adding `"step": 30` (`core/widgets.py`) is registered for every `TimeField`
  with `register_form_field_override` in `AppConfig.ready()`. Help text sits under the control through CSS on
  `.w-field-row` (the `.w-field` is a flex column, help `order: 1`); no template override. The inspect view prints
  `field.value|localize`, so `get_field_display_value` may return a SafeString (`linebreaksbr`) for line breaks.
- **M6 – guide screenshots:** any change to the sidebar or a screen shown in `cms/static/beheer/handleiding/`
  means retaking **all** six, not just the one you were thinking of (the sidebar is in every shot). No script is kept:
  in one call create a temporary editor ("Sam Redacteur", group Redacteur) and a message ("Jan Voorbeeld", received
  15/12/2026 16:16, status new, notification sent, 1 attempt, notified 16:17) by piping a script over stdin to
  `docker exec -i fuji-yama-local-cms python manage.py shell` (the container is read-only: `docker cp` into it fails),
  force-login with `Client().force_login` and pass the session id to Playwright (1200×750); fill the forms through
  `get_by_role` (a label such as "Titel" also matches panel anchors); hide `.xdsoft_datetimepicker`, blur the focus;
  afterwards delete the user and message. Environment variables do not survive between PowerShell calls.
- **M6 – review habits:** the owner reviews one item at a time on the local stack: after each fix run the full suite,
  rebuild (`docker compose ... up --build -d`), verify as editor and as administrator in Playwright, commit and push.
  Check a claim before answering "why does X not work": the sidebar search was first described as covering snippets,
  and it does not. Local mail goes to Mailpit, so "Verstuurd" on a message means delivered to Mailpit.
- **M7 – Matomo image:** the official image declares `VOLUME /var/www/html`, so its code lives in an anonymous volume
  that survives recreate: after an image bump run `docker compose rm -sfv matomo matomo-archiver`, then
  `up -d --build`, then `php console core:update --yes`. `cap_drop ALL` needs CHOWN, DAC_OVERRIDE, FOWNER, SETUID,
  SETGID, NET_BIND_SERVICE and KILL (archiver: CHOWN, DAC_OVERRIDE, FOWNER). Starting both containers at once on a
  fresh config volume makes the unpack (tar) fail: start one, let it finish. After the install wizard run
  `core:update --yes` (tracking returns 400 until the columns exist) and
  `config:delete General.installation_in_progress`.
- **M7 – Matomo in tests and browsers:** HeadlessChrome is treated as a bot (400 from `matomo.php`) because of the
  `userAgentData` client hints: use a normal user agent plus an init script setting `navigator.userAgentData` to
  undefined; `Tracker.debug=1` shows the reason. The strict CSP blocks Playwright's `wait_for_function`: poll with
  `evaluate`. Test settings must pop `MATOMO_URL`, or the tracker and CSP origin leak into every test. `MATOMO_URL`
  is validated with a strict regex because it is injected into the CSP. A form hidden until JavaScript loads (ALTCHA)
  caused layout shift: reserve its space in CSS.
- **M7 – ALTCHA:** `ALTCHA_COST` default 10000; measured on the local stack, see the README. Tests use a low cost and
  the library's `solve_challenge`. Never enable the widget's `setCookie` option.
- **M7 – images and scans:** the pinned base images carry unfixed OS CVEs; the Dockerfile runs `apt-get upgrade` /
  `apk upgrade` (cached layer: `--pull --no-cache` for fresh fixes). Trivy: run `aquasec/trivy` with the docker socket
  and a `trivy-cache` volume, `--scanners vuln` and `--scanners secret`; the remaining findings have no upstream fix.
  ZAP: `docker run --network container:fuji-yama-local-web ... zap-baseline.py -t http://localhost/` (the local
  `ALLOWED_HOSTS` only accepts `localhost`). gitleaks: use the `git` subcommand (history). `--no-git` would read the
  working tree including `prompt-history.txt`, which must never be read.
- **M7 – nginx:** `return` runs in the rewrite phase, before the access phase: `allow`/`deny` next to a `return`
  does nothing (`/_web_ok` was open to everyone). Use `if ($realip_remote_addr != 127.0.0.1) { return 404; }`. The
  error log carries the visitor address and the request line: it is set to `crit` (privacy rule).
- **M7 – Wagtail/Django findings:** a truncated or damaged image gave a 500 because Wagtail's
  `check_image_pixel_size` lets the Pillow `OSError` escape: `DamageSafeImageField` (`core/forms.py`) is swapped in
  `ClubImageForm.__init__` (the form field class is fixed by `formfield_callback`). The 2FA device delete view crashed
  when `user_id` was not posted: success URLs use the owner read from the database. `CSRF_COOKIE_HTTPONLY = True` is
  safe because no script reads the cookie (forms post the token as a hidden field). Editors can open some report
  pages by URL (they are only hidden from the menu): accepted as low.
- **M7 – security tests:** a sweep over `admin_paths()` must skip `/beheer/logout/` (a GET logs the client out and
  every later request looks anonymous) and `failwhale`. A test `Client(raise_request_exception=False)` returns the 500
  instead of raising. Prove a regression test by `git stash push <file>`, run, `git stash pop`.
- **M7 – review habits:** do not delete temp files the owner still needs (the local Matomo password file was removed in
  the cleanup): keep credentials for the review in the reply or a named file and delete them only after approval.
  Matomo 5 has no console command to reset a password: run a small PHP script in the container (bootstrap
  `core/bootstrap.php`, `Environment::init()`, `UsersManager::getPasswordHash()` then `password_hash(..., BCRYPT)`
  through `UsersManager\Model::updateUserFields`), then delete the script. Name a feature in the guide with the word the
  owner will search for ("Matomo", not only "Statistieken"), and give each optional feature its own section and
  table-of-contents entry. `curl -I` output wraps long header values (the CSP): filter with `Select-String Strict`
  before reporting a header as missing, and remember browsers ignore HSTS over plain `http://`.
- **M8 – measuring:** `docker stats` samples about once a second and misses short peaks (an upload showed 230 MiB,
  the cgroup said 368 MiB): read `/sys/fs/cgroup/memory.peak` and `pids.peak` inside the container (a restart resets
  them). Compare like with like: the same container restarted per run, the same data. A baseline taken on a used stack
  and a final run on a fresh one differ by more than most tuning changes (Matomo 98 vs 22 MiB idle), so do not credit
  a change for that. Health-state timing is quantised by the Docker healthcheck interval (5.4 s for `web`/`jobs`):
  poll `cms` over HTTP instead. Python resolves `localhost` to `::1` first and waits 2 s per connection: connect to
  `127.0.0.1` with a Host header. Do not run tests or builds during a measurement.
- **M8 – Rancher port stall:** the host port forward of 8080 sometimes resets connections while the container is fine
  (`ConnectionResetError` on the host, `wget` inside the container works). `docker restart` of `web` is not always
  enough: `docker compose ... up -d --no-build --force-recreate web` restores it. Repeat the affected run.
- **M8 – gunicorn and Python memory:** `--preload` lowers cold idle (-13%) but copy-on-write erases it after a few
  bursts (176 vs 161 MiB): always measure warm. `--max-requests`, `MALLOC_ARENA_MAX=2` and `gthread` gave nothing or
  cost more. Try variants without editing the image: a compose override file plus the `GUNICORN_CMD_ARGS` variable.
  Local `DJANGO_DEBUG=true` makes no measurable difference, and the template loader is cached even then. Willow reports
  one frame for animated WebP, so `WAGTAILIMAGES_MAX_IMAGE_PIXELS` cannot limit them; the 4000 px side check in
  `ClubImageForm` already caps single frames at 16 MP.
- **M8 – Docker:** `UV_COMPILE_BYTECODE` plus `compileall` halves start-up (3.2 to 1.7 s) for +48 MB; BuildKit cache
  mounts for uv saved only 4% on a rebuild. `nginx:...-alpine-slim` of the same pinned version works unchanged
  (`realip` and `gzip_static` modules included). Test files are excluded in `.dockerignore`, so production code must
  never import a test helper. A `tmpfs` counts as container memory: a 32m tmpfs needs a `mem_limit` above 32m.
- **M8 – nginx gzip:** compression makes the ETag weak (`W/"..."`) and drops `Accept-Ranges`; the header-diff gate
  must list both (the owner accepted them at M8; the plan's gate now names them). Keep `gzip off` on `/beheer/` and
  the contact page (BREACH). `gzip_static` saved 0.25 ms per request
  and was not worth a build step. An interactive `python -` started by a typo (a here-string piped into `cd`) flooded
  the output with 111 MB: pipe scripts to `uv run python -` only on their own line, or write them to a file.
- **M8 – Wagtail queries:** `select_related` on a `BaseSiteSetting` is the class attribute `select_related = [...]`,
  not a queryset call. Related objects of an inline child (`self.cards`) need `.select_related(...)` in
  `get_context` and the template must use that context variable. Prove an N+1 fix by comparing rendered HTML before and
  after (the oracle in `scripts/measure.py`) and keep the counts as test ceilings (`test_query_counts.py`).
- **M8 – snippet lists and renditions:** a snippet viewset column over a many-to-many field ("Voor wie?") costs one
  query per row: give the viewset `get_queryset` with `prefetch_related(...)` and keep a query-count ceiling per admin
  list (`ADMIN_CEILINGS` in `test_query_counts.py`, large dataset, administrator and editor). Wagtail keeps renditions
  in a per-process cache: to measure a first view, delete the renditions and run the requests in a fresh
  `manage.py shell` process (script through stdin: the container root is read-only, `docker cp` fails), not against
  the running gunicorn. Check a milestone's contract line by line at its end; a Lighthouse preset, a state or a
  measurement that is named in the contract but skipped is a gap, not a detail.
- **M8 – Matomo:** Apache prefork defaults let a burst of tracking hits grow the container to ten workers (218 MiB);
  a version-controlled `docker/matomo-mpm.conf` (6 workers) cut that by 56% with the same latency. The benchmark adds
  visits to the local Matomo database; the `seed_content` reset does not remove them.
- **M9 – roles:** the agent never deploys or logs in to the server. Its deliverables are `docs/go-live-runbook.md`,
  `.env.production.example`, `scripts/postdeploy_check.py` (read-only GETs, stdlib) and `scripts/lighthouse.ps1`; run the
  checks against the local stack first (expected: 2 failures while `DJANGO_DEBUG` is on, https-only checks skipped).
  Anything that writes (`--ip-check`, `--contact-test`) is opt-in, announced to the owner, and cleaned up afterwards
  (`axes_reset_username m9-ipcheck@example.invalid`; delete the TEST message).
- **M9 – client IP:** the nginx access log has no address or query string (M7), so "compare with the access log" cannot
  work. The one stored address is the Axes `AccessAttempt.ip_address`: one failed sign-in, read it, compare with the
  machine's public address. A private address means `TRUSTED_PROXY` is wrong.
- **M9 – cutover traps:** the new `web` image is also `fuji-yama-web:latest`, the mock-up's name: tag the old image
  first. Rename the old container instead of removing it, never use `--remove-orphans`, and run `docker compose down`
  before renaming the mock-up back (name clash). nginx-proxy-manager's own HSTS must stay off (the site sends it; the
  check reports a duplicate), and it must not compress or cache.
- **M9 – seed in production:** the reset also needs `ALLOW_DESTRUCTIVE_RESET=yes` for that one command and the
  `INITIAL_ADMIN_PASSWORD` still in `.env`; remove that line after the first sign-in and recreate the stack.
- **M9 – process:** I once wrote a file with PowerShell `WriteAllText` instead of the edit tool. The repository
  normalises to LF (`.gitattributes`), so it is harmless here, but use the edit/create tools anyway and check
  `git diff --stat` for whole-file rewrites after any script-driven edit.
- **M9 – Portainer:** a web-editor stack has no build context and no repository files, so bind mounts of repo files do
  not work (bake config into the image) and `docker-compose.portainer.yml` carries no `build:`. Keep it identical to
  `docker-compose.yml` otherwise (compare `docker compose ... config` of both). Stack variables behave like `.env`: no
  quotes, no `$` in values. `container_name`, fixed volume and network names make the stack name irrelevant, but keep it
  `fuji-yama`. Every `docker exec` of the runbook becomes a Portainer container console.
- **M9 – Matomo `config:set`:** the value is parsed as JSON, so `General.proxy_ips[]=1.2.3.4` fails ("could not parse
  value as JSON"). Arrays are set whole: `config:set 'General.proxy_ips=["1.2.3.4"]'`; removing one entry is
  `config:delete --section=General --key=proxy_ips --value=1.2.3.4`. The README had the wrong form until the owner hit it
  in production: run every command of a runbook once locally before handing it over. `<placeholders>` in a command are
  not shell text (bash reads `<name>` as a redirect).
- **M9 – production findings:** nginx-proxy-manager gzips responses that arrive uncompressed, which defeated the
  no-compression rule for `/contact/` and `/beheer/login/` (BREACH) until `gzip off;` was added under *Advanced* of the
  proxy host (the section 9 check caught it; the proxy default was not on the runbook). Production serves hashed static
  names (`stats.<hash>.js`): match them with a pattern, never a literal file name. `getent ahostsv4 <ip>` just echoes
  the IP, so it proves nothing about `TRUSTED_PROXY`; `/tmp/nginx/real-ip.conf` in the `web` container shows the address
  that is trusted. On the owner's host the `proxy` and database networks are one network (`motorsports_net`), and the
  NPM address on it is the `TRUSTED_PROXY` and Matomo `proxy_ips` value. After a stack update the proxy may keep the old
  container address until it reloads (suspected once, not confirmed). Passwords typed into a chat or a script line leak
  (a MariaDB root password and the Portainer admin password were pasted): scripts prompt for them (`backup-fujiyama.ps1`,
  `restore-fujiyama.ps1`) and the owner rotates what was exposed.
- **M9 – still unverified:** the 390 px admin check (open since M3) and an offline build were never done;
  list them as unverified instead of implying coverage.
- **M9 – nginx redirects:** `location = /contact/` makes nginx itself answer `/contact` with a 301, built from its own
  plain-HTTP listener: `http://<host>/contact/` in production (and no port locally). Django's slash redirects are
  relative, nginx's are not, so `absolute_redirect off;` in the server block. A test client cannot see this (nginx is not
  in it): `postdeploy_check.py` asks the five no-slash paths. The old JouwWeb URLs had no trailing slash, which is why
  it mattered for SEO (runbook 13.2).
