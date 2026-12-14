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

    info = ClubInformation.objects.get()
    info.share_image = photo("og-image.jpg", PHOTO_TITLES["og-image.jpg"])
    info.save()
