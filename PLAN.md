# Fuji-Yama Karate Wachtebeke – Website Redesign Mock-up Plan

## 1. Goal

Create a modern, mobile-first **mock-up** of https://www.fuji-yama-karate.be (currently a JouwWeb/Webador site).
Mock-up only: no CMS, no live form backend, no deployment. Language of the UI: Dutch (nl-BE).

## 2. Analysis of the current site

| Page | URL | Content |
|------|-----|---------|
| Home | `/` | Full-height slideshow hero ("Schrijf je nu in" → contact), welcome text (Shotokan, discipline, zelfverdediging, uithouding; everyone from 6 years), restart dates after the summer break, 3 round photos, 3 free trial lessons |
| Karate | `/karate` | History text: Okinawa, Funakoshi, worldwide spread |
| Training | `/training` | Schedule seniors (12+) and juniors (6+), "Nieuw lid?" (3 free trial lessons), location |
| Kalender | `/kalender` | Empty |
| Over ons | `/over-ons` | Club history (placeholder text), trainers/board: Bart & Eric Van Kerkhove, Céline de Munck, Lize Van Kerkhove, photos |
| Contact | `/contact` | Form (name, e-mail, message), info@fuji-yama-karate.be, phones, location, Facebook |

Problems to solve: dated template, text-heavy, no clear call-to-action, schedule buried, empty calendar page,
placeholder text, round photos without alt text, external fonts/analytics from the site builder.

Fixed facts to reuse:
- Location: Vrije Basisschool Sint-Laurens, Dr. Jules Persynplein 5, 9185 Wachtebeke
- Seniors (12+): wo 19:30–21:00, vr 20:00–21:30, za 10:00–11:00
- Juniors (6+): wo 19:30–21:00 (from 5th grade), za 10:00–11:00
- Contacts: info@fuji-yama-karate.be, Bart Van Kerkhove 0478 58 28 98, Céline De Munck 0477 73 35 10

## 3. Proposed approach (to be confirmed by answers below)

- Static HTML + CSS (+ minimal vanilla JS for the mobile menu), no build step, in `mockup/`.
- Mobile-first, responsive (verify at 390 px and 1440 px), accessible (contrast, focus, skip link, alt text).
- Self-hosted fonts, no external CDNs.
- Pages: Home, Karate, Training, Kalender, Over ons, Contact (same structure as today unless changed).
- Home: hero with CTA, "next training" highlight, three audience cards (kids / adults / try-out), schedule summary,
  trainers teaser, location, final CTA.
- Sticky header with burger menu on mobile; sticky "Gratis proefles" button on mobile.
- Design direction: to be decided (see questions).

## 4. Milestones

1. Confirm scope and design direction (questions below).
2. Design tokens (colors, type, spacing) and shared layout (header, footer, nav).
3. Home page mock-up.
4. Training, Contact, Over ons, Karate, Kalender pages.
5. Responsive/accessibility check at 390 px and 1440 px; screenshots.
6. Review with owner, iterate.

## 5. Questions and decisions

| # | Question | Answer |
|---|----------|--------|
| 1 | Technology for the mock-up: plain static HTML/CSS/JS (easiest to preview and hand over) or a framework (e.g. Astro, Blazor, React)? | **A: plain static HTML/CSS/JS**, no build step (it is a mock-up) |
| 2 | Design direction and colors: keep the current red/black karate feel, or something new? | **A: dark and bold**: charcoal/black with a red accent, Japanese-minimal |
| 3 | Logo and photos: reuse the existing club logo and photos from the current site (trainers, kids, adults), or use placeholders? | **B: download** the existing logo and photos into `mockup/assets/` (works offline) |
| 4 | Pages: keep the same 6 (Home, Karate, Training, Kalender, Over ons, Contact), or merge/change? E.g. merge Karate into Over ons, and drop the empty Kalender or fill it with sample events. | **B: 5 pages**: Home, Training, Kalender (sample events), Over ons (incl. karate history), Contact |
| 5 | Contact form: only a non-functional mock (visible fields, no sending), or also a simple `mailto:` fallback? | **A: visual mock only**: styled fields, client-side validation, "thanks" message, nothing sent |
| 6 | Kalender sample events: OK to invent plausible placeholders (e.g. restart after summer break, gradings, club party), clearly marked as sample data? | **A: yes**, invented sample events, marked as sample data |
| 7 | Language: the whole site is Dutch (Flemish, nl-BE); no other languages. | **Confirmed**: fully Dutch (nl-BE), dates `dd/MM/yyyy`, 24h time |
| 8 | Extras: do you want any of: FAQ ("Wat moet ik meenemen?"), photo gallery, news block, Facebook link/feed, Google Maps embed or link? | **FAQ**, **Facebook link** (https://www.facebook.com/p/Fuji-Yama-Karate-Wachtebeke-100050519636327/), **map link** (no embed). No gallery, no news. |
| 9 | Do you want a light/dark theme toggle, or dark only? | **A: dark only** |
| 10 | The plan is complete. Shall I start building the mock-up now (in `mockup/`)? | **B: Home page first**, review, then the other pages |

## 6. Status

- [x] Home page (`mockup/index.html`, `css/style.css`, `js/main.js`, `assets/`) checked at 390 px and 1440 px.
- [x] Training (incl. FAQ with sample answers), Kalender (sample events), Over ons (trainers, karate history), Contact
  (mock form): built and checked at 1440 px; Training also at 390 px.
- [x] Self-hosted font (Inter variable, latin + latin-ext, OFL licence in `assets/fonts/`), favicon set
  (`favicon.ico`, 32 px, apple-touch 180 px, 192/512 px + `site.webmanifest`) and social image
  (`assets/og-image.jpg`, 1200×630) added to all pages. The logo sits on a white disc because its text is black.
- Deployment note: `og:image` is a relative path in the mock-up; make it an absolute URL when the site goes live.
- [x] Accessibility/performance check (Lighthouse, mobile): accessibility 100 on all pages, best practices 100, SEO 100,
  performance 99–100 (index 89 in one noisy run, caused by cold start).
- [x] `mockup/README.md` (preview, structure, limitations, publishing notes).
- [x] Docker: `Dockerfile` (nginx, port 80), `docker-compose.yml`, `SITE_URL` env var (default `https://fuji-yama.dalion.eu`);
  see `mockup/README.md`.
- [x] Trainer names confirmed by the owner.
- [x] Japanese accents: hero kanji 空手道 and a 富士 hanko seal, a large kanji per inner page (稽古, 暦, 道場, 連絡),
  the five Dojo Kun (Over ons), 押忍 Osu! in the footer, kyu-belt colour stripe above the footer. System fonts only.
- [x] Dutch tooltips on all Japanese accents (hover, keyboard focus and tap; Escape closes). Markup: `.tip` + `.tip-text`.
- [ ] Owner review of all pages; then optional further polish.
- Notes: system font stack for now (self-hosted web fonts can be added); the restart dates (12/16 September) from the
  live site are outdated and left out.
