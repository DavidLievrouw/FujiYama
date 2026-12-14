"""Initial photos, cards, trainers, FAQ, hours and Christmas break. Only `seed_content` (after a reset) calls this."""

from datetime import date, time, timedelta
from pathlib import Path

from django.conf import settings
from django.core.files.images import ImageFile
from wagtail.images.models import Image
from wagtail.models import Collection

from . import content
from .models import AboutPage, ClubInformation, HomeCard, HomePage, Trainer

ASSETS_DIR = Path(settings.BASE_DIR) / "seed" / "assets"
PHOTO_TITLES = {
    "hero.jpg": "De berg Fuji boven de wolken",
    "og-image.jpg": "Afbeelding om de site te delen",
    "zwarte-gordel.jpg": "De trainers van de club",
}


def missing_assets() -> list[str]:
    needed = {card["asset"] for card in content.HOME_CARDS} | {trainer["asset"] for trainer in content.TRAINERS}
    needed |= set(PHOTO_TITLES)
    return sorted(name for name in needed if not (ASSETS_DIR / name).is_file())


def import_image(filename: str, title: str) -> Image:
    with (ASSETS_DIR / filename).open("rb") as handle:
        return Image.objects.create(
            title=title,
            collection=Collection.get_first_root_node(),
            file=ImageFile(handle, name=filename),
        )


def christmas_break_dates(today: date) -> tuple[date, date]:
    """The seeded break 19/12 – 02/01 that has not ended yet on `today`."""
    end = content.CHRISTMAS_BREAK["end"]
    end_year = today.year if (today.month, today.day) <= end else today.year + 1
    return date(end_year - 1, *content.CHRISTMAS_BREAK["start"]), date(end_year, *end)


def seed_sample_content() -> None:
    """Fill the fresh site with the mock-up's photos and variable lists (R49: ordinary content, no sample flag)."""
    from contact.models import ContactPage
    from training import clock
    from training.constants import OverrideKind, format_date
    from training.models import ClosurePeriod, FaqItem, SessionOverride, TrainingGroup, TrainingPage, TrainingSlot

    images: dict[str, Image] = {}

    def photo(filename: str, title: str) -> Image:
        if filename not in images:
            images[filename] = import_image(filename, title)
        return images[filename]

    home = HomePage.objects.get()
    home.location_photo = photo("hero.jpg", PHOTO_TITLES["hero.jpg"])
    home.location_photo_alt = content.HOME["location_photo_alt"]
    pages = {"training": TrainingPage.objects.get(), "contact": ContactPage.objects.get()}
    groups = {group.name: group for group in TrainingGroup.objects.all()}
    home.cards = [
        HomeCard(
            sort_order=order,
            image=photo(card["asset"], card["image_alt"]),
            image_alt=card["image_alt"],
            group=groups.get(card.get("group", "")),
            tag=card.get("tag", ""),
            title=card["title"],
            body=card["body"],
            link_label=card["link_label"],
            link_page=pages[card["link"]],
        )
        for order, card in enumerate(content.HOME_CARDS)
    ]
    home.save_revision().publish()

    about = AboutPage.objects.get()
    about.club_photo = photo("zwarte-gordel.jpg", PHOTO_TITLES["zwarte-gordel.jpg"])
    about.club_photo_alt = "De trainers van de club samen in de sporthal"
    about.save_revision().publish()

    for order, trainer in enumerate(content.TRAINERS):
        Trainer.objects.create(
            sort_order=order,
            name=trainer["name"],
            role=trainer["role"],
            photo=photo(trainer["asset"], trainer["name"]),
            photo_alt=trainer["photo_alt"],
            bio=trainer["bio"],
        )
    for order, (question, answer) in enumerate(content.FAQ):
        FaqItem.objects.create(sort_order=order, question=question, answer=answer)

    # The weekly hours start today: nothing is invented about the past (R30).
    for group_name, weekday, start, end in content.TRAINING_SLOTS:
        slot = TrainingSlot.objects.create(
            group=groups[group_name],
            weekday=weekday,
            start_time=time.fromisoformat(start),
            end_time=time.fromisoformat(end),
            valid_from=clock.today(),
        )
        slot.save_revision()

    closure_start, closure_end = christmas_break_dates(clock.today())
    closure = ClosurePeriod(
        title=content.CHRISTMAS_BREAK["title"],
        start_date=closure_start,
        end_date=closure_end,
        public_message=content.CHRISTMAS_BREAK["public_message"],
    )
    closure.save()
    closure.groups.add(*groups.values())
    closure.save()
    closure.save_revision()

    # A group that starts later after the break: its trainings until then are cancelled for that group only.
    for group_name, (month, day) in content.CHRISTMAS_BREAK["late_restarts"].items():
        group = groups[group_name]
        restart = date(closure_end.year, month, day)
        weekdays = {weekday for name, weekday, _start, _end in content.TRAINING_SLOTS if name == group_name}
        for offset in range(1, (restart - closure_end).days):
            cancelled_day = closure_end + timedelta(days=offset)
            if cancelled_day < clock.today() or cancelled_day.weekday() not in weekdays:
                continue
            override = SessionOverride(
                date=cancelled_day,
                kind=OverrideKind.CANCELLED,
                text=f"De {group.short_name.lower()} starten het nieuwe jaar op {format_date(restart)}.",
            )
            override.save()
            override.groups.add(group)
            override.save()
            override.save_revision()

    seed_activities(groups)

    info = ClubInformation.objects.get()
    info.share_image = photo("og-image.jpg", PHOTO_TITLES["og-image.jpg"])
    info.save()


def _location(name: str, address: str, map_url: str) -> dict:
    return {"location_name": name, "location_address": address, "location_map_url": map_url}


def seed_activities(groups: dict) -> None:
    """The club's real activities and the trainings they replace. Activities are kept even when past (archive, R31);
    a replacement in the past is skipped, as history is never invented (R30)."""
    from club_calendar.models import CalendarEvent
    from training import clock
    from training.constants import OverrideKind
    from training.models import SessionOverride
    from training.venue import club_venue

    club = club_venue()
    for activity in content.ACTIVITIES:
        event = CalendarEvent(
            title=activity["title"],
            category=activity["category"],
            date=date.fromisoformat(activity["date"]),
            start_time=time.fromisoformat(activity["start"]),
            description=activity["description"],
            **_location(**(activity["venue"] or {"name": club.name, "address": club.address, "map_url": club.map_url})),
        )
        event.save()
        event.groups.add(*groups.values())
        event.save()
        event.save_revision()

    for replacement in content.REPLACEMENTS:
        day = date.fromisoformat(replacement["date"])
        if day < clock.today():
            continue
        override = SessionOverride(
            date=day,
            kind=OverrideKind.REPLACED,
            category=replacement["category"],
            title=replacement["title"],
            start_time=time.fromisoformat(replacement["start"]) if replacement["start"] else None,
            end_time=time.fromisoformat(replacement["end"]) if replacement["end"] else None,
            text=replacement["text"],
            **(_location(**replacement["venue"]) if replacement["venue"] else {}),
        )
        override.save()
        override.groups.add(*(groups[name] for name in replacement["groups"]))
        override.save()
        override.save_revision()


def seed_sample_events() -> int:
    """Invented activities for trying out the calendar (`--sample-events`), on Sundays around the reset day."""
    from club_calendar.models import CalendarEvent
    from training import clock
    from training.models import TrainingGroup
    from training.venue import club_venue

    venue = club_venue()
    today = clock.today()
    sunday = today + timedelta(days=6 - today.weekday())
    for weeks, title, category, cancelled, description in content.SAMPLE_EVENTS:
        event = CalendarEvent(
            title=title,
            category=category,
            date=sunday + timedelta(weeks=weeks),
            start_time=time(14, 0),
            end_time=time(17, 0),
            description=description,
            cancelled=cancelled,
            **_location(venue.name, venue.address, venue.map_url),
        )
        event.save()
        event.groups.add(*TrainingGroup.objects.all())
        event.save()
        event.save_revision()
    return len(content.SAMPLE_EVENTS)
