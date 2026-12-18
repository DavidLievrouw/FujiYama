from django import forms
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, URLValidator
from django.db import models
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, FieldRowPanel, InlinePanel, MultiFieldPanel, PageChooserPanel
from wagtail.contrib.settings.models import BaseSiteSetting, register_setting
from wagtail.fields import RichTextField
from wagtail.models import Orderable, Page, PagePermissionTester

from .phone import normalise_phone, short_label


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("An e-mail address is required.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self._create_user(email, password, **extra_fields)

    def get_by_natural_key(self, email):
        return self.get(email__iexact=(email or "").strip())


class User(AbstractUser):
    """Account with the e-mail address as login name. Administrators are superusers; editors belong to a group."""

    username = None
    email = models.EmailField(_("e-mailadres"), unique=True, max_length=254)
    must_change_password = models.BooleanField(
        _("moet wachtwoord wijzigen"),
        default=False,
        help_text=_(
            "Aangevinkt na een tijdelijk wachtwoord: de gebruiker kiest bij de eerste aanmelding een eigen wachtwoord."
        ),
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = UserManager()

    class Meta:
        verbose_name = _("gebruiker")
        verbose_name_plural = _("gebruikers")

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)


CORE_PAGE_MODELS = [
    "core.HomePage",
    "training.TrainingPage",
    "club_calendar.CalendarPage",
    "core.AboutPage",
    "contact.ContactPage",
]
PROSE_FEATURES = ["bold", "italic", "ol", "ul", "link"]
ALT_HELP = "Beschrijf in één zin wat op de foto te zien is, voor wie de foto niet kan zien. Dit is geen bestandsnaam."
PHOTO_ALT_MESSAGE = "Beschrijf wat op de foto te zien is, zodat de foto ook voor slechtzienden bruikbaar is."


def require_alt(errors: dict, instance, image_field: str, alt_field: str) -> None:
    """A chosen photo needs its own description for this place on the site (accessibility)."""
    if getattr(instance, f"{image_field}_id") and not (getattr(instance, alt_field) or "").strip():
        errors[alt_field] = PHOTO_ALT_MESSAGE


def forbid_expiry(errors: dict, page) -> None:
    """A page that expires would unpublish a core page behind the editors' back (R46)."""
    if page.expire_at:
        errors["expire_at"] = "Deze pagina kan niet automatisch offline gaan."


class HeroFields(models.Model):
    """The banner at the top of the four inner pages: kicker, heading, intro and the Japanese accent."""

    hero_kanji = models.CharField(
        "Japans teken", max_length=12, help_text="De Japanse tekens in de hoek van de banner, bijvoorbeeld 稽古."
    )
    hero_kanji_tooltip = models.CharField(
        "Uitleg bij het Japanse teken",
        max_length=400,
        help_text="Verschijnt als iemand het teken aanwijst of selecteert. Leg de betekenis uit in het Nederlands.",
    )
    hero_kicker = models.CharField("Kleine titel boven de kop", max_length=80)
    hero_title = models.CharField("Titel van de pagina", max_length=120)
    hero_intro = models.CharField("Inleiding onder de titel", max_length=300, blank=True)

    hero_panels = [
        MultiFieldPanel(
            [
                FieldPanel("hero_kicker"),
                FieldPanel("hero_title"),
                FieldPanel("hero_intro"),
                FieldPanel("hero_kanji"),
                FieldPanel("hero_kanji_tooltip"),
            ],
            heading="Bovenaan de pagina",
        )
    ]

    class Meta:
        abstract = True


class CorePagePermissionTester(PagePermissionTester):
    """The fixed pages (R22, R46): nobody deletes, moves or copies them, only administrators take them offline.

    Wagtail asks this tester before it shows a button, so editors never see an action that would be refused; the
    `before_*` hooks in `wagtail_hooks.py` still refuse crafted requests."""

    def can_delete(self, ignore_bulk=False):
        return False

    def can_move(self):
        return False

    def can_copy(self, recursive=False):
        return False

    def can_unpublish(self):
        return self.user.is_superuser and super().can_unpublish()


class CorePage(Page):
    """Shared rules of the five fixed pages (R22): one of each, directly below Home, no free layout.

    Slug and menu visibility are not offered to editors; the menu and the URLs are fixed."""

    max_count = 1
    subpage_types: list[str] = []
    parent_page_types = ["core.HomePage"]
    promote_panels = [
        MultiFieldPanel(
            [
                FieldPanel(
                    "seo_title",
                    heading="Titel voor zoekmachines",
                    help_text=(
                        "Korte titel in Google en in het tabblad van de browser. De clubnaam komt er automatisch "
                        "achter. Laat leeg om de paginatitel te gebruiken."
                    ),
                ),
                FieldPanel(
                    "search_description",
                    heading="Beschrijving voor zoekmachines",
                    help_text=(
                        "Eén of twee zinnen (liefst minder dan 160 tekens) die Google en Facebook onder de titel "
                        "tonen. Laat leeg om een algemene beschrijving van de club te tonen."
                    ),
                ),
            ],
            heading="Zoekmachines en delen",
        )
    ]
    # No scheduled publishing or expiry: a page that expires would unpublish a core page (R46).
    settings_panels: list = []

    def clean(self):
        super().clean()
        errors: dict = {}
        forbid_expiry(errors, self)
        if errors:
            raise ValidationError(errors)

    def permissions_for_user(self, user):
        return CorePagePermissionTester(user, self)

    class Meta:
        abstract = True


class HomePage(Page):
    """The one and only home page; it is the root of the site (R22)."""

    parent_page_types = ["wagtailcore.Page"]
    subpage_types = ["core.AboutPage", "training.TrainingPage", "club_calendar.CalendarPage", "contact.ContactPage"]
    max_count = 1

    template = "core/home_page.html"

    hero_kanji = models.CharField("Groot Japans teken", max_length=12)
    hero_kanji_tooltip = models.CharField("Uitleg bij het grote teken", max_length=400)
    hero_hanko = models.CharField(
        "Rood naamzegel", max_length=12, help_text="Het kleine rode vierkant, bijvoorbeeld 富士."
    )
    hero_hanko_tooltip = models.CharField("Uitleg bij het naamzegel", max_length=400)
    hero_kicker = models.CharField("Kleine titel boven de kop", max_length=80)
    hero_title_before = models.CharField("Titel: begin", max_length=80, blank=True)
    hero_title_emphasis = models.CharField(
        "Titel: benadrukt woord", max_length=60, blank=True, help_text="Dit woord wordt in het rood benadrukt."
    )
    hero_title_after = models.CharField("Titel: einde", max_length=80, blank=True)
    hero_intro = models.CharField("Inleiding onder de titel", max_length=300, blank=True)
    primary_button_label = models.CharField("Eerste knop: tekst", max_length=60)
    primary_button_page = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Eerste knop: pagina",
    )
    secondary_button_label = models.CharField("Tweede knop: tekst", max_length=60)
    secondary_button_page = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Tweede knop: pagina",
    )
    fact_1 = models.CharField("Kenmerk 1", max_length=40)
    fact_2 = models.CharField("Kenmerk 2", max_length=40)
    fact_3 = models.CharField("Kenmerk 3", max_length=40)

    audience_kicker = models.CharField("Voor wie: kleine titel", max_length=80)
    audience_heading = models.CharField("Voor wie: kop", max_length=120)
    audience_intro = models.TextField("Voor wie: tekst", max_length=600, blank=True)

    hours_kicker = models.CharField("Trainingsuren: kleine titel", max_length=80)
    hours_heading = models.CharField("Trainingsuren: kop", max_length=120)

    trial_number = models.CharField("Proefles: groot cijfer", max_length=4)
    trial_heading = models.CharField("Proefles: kop", max_length=80)
    trial_text = models.TextField("Proefles: tekst", max_length=400, blank=True)
    trial_button_label = models.CharField("Proefles: tekst op de knop", max_length=60)

    location_kicker = models.CharField("Locatie: kleine titel", max_length=80)
    location_heading = models.CharField("Locatie: kop", max_length=120)
    location_photo = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.PROTECT, related_name="+", verbose_name="Foto"
    )
    location_photo_alt = models.CharField("Beschrijving van de foto", max_length=200, blank=True, help_text=ALT_HELP)

    content_panels = [
        FieldPanel("title", heading="Naam van de pagina in het beheer"),
        MultiFieldPanel(
            [
                FieldPanel("hero_kicker"),
                FieldRowPanel(
                    [
                        FieldPanel("hero_title_before"),
                        FieldPanel("hero_title_emphasis"),
                        FieldPanel("hero_title_after"),
                    ]
                ),
                FieldPanel("hero_intro"),
                FieldPanel("primary_button_label"),
                PageChooserPanel("primary_button_page", CORE_PAGE_MODELS),
                FieldPanel("secondary_button_label"),
                PageChooserPanel("secondary_button_page", CORE_PAGE_MODELS),
                FieldRowPanel([FieldPanel("fact_1"), FieldPanel("fact_2"), FieldPanel("fact_3")]),
                FieldPanel("hero_kanji"),
                FieldPanel("hero_kanji_tooltip"),
                FieldPanel("hero_hanko"),
                FieldPanel("hero_hanko_tooltip"),
            ],
            heading="Bovenaan de pagina",
        ),
        MultiFieldPanel(
            [
                FieldPanel("audience_kicker"),
                FieldPanel("audience_heading"),
                FieldPanel("audience_intro"),
                InlinePanel(
                    "cards",
                    label="Kaart",
                    min_num=3,
                    max_num=3,
                    help_text="Altijd drie kaarten. Sleep om de volgorde te wijzigen.",
                ),
            ],
            heading="Voor wie?",
        ),
        MultiFieldPanel(
            [FieldPanel("hours_kicker"), FieldPanel("hours_heading")],
            heading="Trainingsuren (de uren zelf staan in het menu Training → Trainingsuren)",
        ),
        MultiFieldPanel(
            [
                FieldPanel("trial_number"),
                FieldPanel("trial_heading"),
                FieldPanel("trial_text"),
                FieldPanel("trial_button_label"),
            ],
            heading="Gratis proeflessen",
        ),
        MultiFieldPanel(
            [
                FieldPanel("location_kicker"),
                FieldPanel("location_heading"),
                FieldPanel("location_photo"),
                FieldPanel("location_photo_alt"),
            ],
            heading="Locatie (het adres staat bij Instellingen → Contactgegevens)",
        ),
    ]
    promote_panels = CorePage.promote_panels
    settings_panels = CorePage.settings_panels

    class Meta:
        verbose_name = "Home"
        verbose_name_plural = "Home"

    def clean(self):
        super().clean()
        errors: dict = {}
        forbid_expiry(errors, self)
        require_alt(errors, self, "location_photo", "location_photo_alt")
        if errors:
            raise ValidationError(errors)

    def permissions_for_user(self, user):
        return CorePagePermissionTester(user, self)

    def get_context(self, request, *args, **kwargs):
        from training.presentation import home_hours

        context = super().get_context(request, *args, **kwargs)
        context["training_hours"] = home_hours()
        context["home_cards"] = self.cards.select_related("image", "group", "link_page")
        return context

    @property
    def hero_title(self) -> str:
        return " ".join(
            part for part in (self.hero_title_before, self.hero_title_emphasis, self.hero_title_after) if part
        )


class HomeCard(Orderable):
    page = ParentalKey("core.HomePage", on_delete=models.CASCADE, related_name="cards")
    image = models.ForeignKey(
        "wagtailimages.Image", null=True, on_delete=models.PROTECT, related_name="+", verbose_name="Foto"
    )
    image_alt = models.CharField("Beschrijving van de foto", max_length=200, help_text=ALT_HELP)
    group = models.ForeignKey(
        "training.TrainingGroup",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Trainingsgroep",
        help_text="Kies een groep om de leeftijd automatisch te tonen. Laat leeg om zelf een label in te vullen.",
    )
    tag = models.CharField(
        "Label", max_length=40, blank=True, help_text="Alleen gebruikt als er geen groep is gekozen."
    )
    title = models.CharField("Kop", max_length=80)
    body = models.TextField("Tekst", max_length=300)
    link_label = models.CharField("Tekst van de link", max_length=60)
    link_page = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Link naar pagina",
    )

    panels = [
        FieldPanel("image"),
        FieldPanel("image_alt"),
        FieldPanel("group", widget=forms.Select),  # two fixed groups: a dropdown, not a chooser dialog
        FieldPanel("tag"),
        FieldPanel("title"),
        FieldPanel("body"),
        FieldPanel("link_label"),
        PageChooserPanel("link_page", CORE_PAGE_MODELS),
    ]

    class Meta(Orderable.Meta):
        verbose_name = "kaart"
        verbose_name_plural = "kaarten"

    def clean(self):
        super().clean()
        errors: dict = {}
        require_alt(errors, self, "image", "image_alt")
        if errors:
            raise ValidationError(errors)

    @property
    def tag_text(self) -> str:
        if self.group_id:
            label = self.group.name.split(" (")[0]
            return f"{label} · {self.group.age_label}" if self.group.age_label else label
        return self.tag


class AboutPage(CorePage, HeroFields):  # noqa: DJ008 - Page provides __str__
    template = "core/about_page.html"

    trainers_kicker = models.CharField("Trainers: kleine titel", max_length=80)
    trainers_heading = models.CharField("Trainers: kop", max_length=120)
    trainers_intro = models.TextField("Trainers: inleiding", max_length=400, blank=True)

    history_kicker = models.CharField("Geschiedenis van karate: kleine titel", max_length=80)
    history_heading = models.CharField("Geschiedenis van karate: kop", max_length=120)
    history_body = RichTextField("Geschiedenis van karate: tekst", features=PROSE_FEATURES)

    kun_kicker = models.CharField("Dojo kun: kleine titel", max_length=80)
    kun_heading = models.CharField("Dojo kun: kop", max_length=120)
    kun_intro = models.TextField("Dojo kun: inleiding", max_length=400, blank=True)

    club_kicker = models.CharField("Onze geschiedenis: kleine titel", max_length=80)
    club_heading = models.CharField("Onze geschiedenis: kop", max_length=120)
    club_body = RichTextField("Onze geschiedenis: tekst", features=PROSE_FEATURES, blank=True)
    club_photo = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.PROTECT, related_name="+", verbose_name="Foto"
    )
    club_photo_alt = models.CharField("Beschrijving van de foto", max_length=200, blank=True, help_text=ALT_HELP)

    content_panels = [
        FieldPanel("title", heading="Naam van de pagina in het beheer"),
        *HeroFields.hero_panels,
        MultiFieldPanel(
            [
                FieldPanel("trainers_kicker"),
                FieldPanel("trainers_heading"),
                FieldPanel("trainers_intro"),
            ],
            heading="Trainers en bestuur (de personen zelf beheer je onder Trainers)",
        ),
        MultiFieldPanel(
            [FieldPanel("history_kicker"), FieldPanel("history_heading"), FieldPanel("history_body")],
            heading="Geschiedenis van karate",
        ),
        MultiFieldPanel(
            [
                FieldPanel("kun_kicker"),
                FieldPanel("kun_heading"),
                FieldPanel("kun_intro"),
                InlinePanel("kun_lines", label="Regel", min_num=5, max_num=5),
            ],
            heading="Dojo kun: de vijf regels",
        ),
        MultiFieldPanel(
            [
                FieldPanel("club_kicker"),
                FieldPanel("club_heading"),
                FieldPanel("club_body"),
                FieldPanel("club_photo"),
                FieldPanel("club_photo_alt"),
            ],
            heading="Onze geschiedenis",
        ),
    ]

    class Meta:
        verbose_name = "Over ons"
        verbose_name_plural = "Over ons"

    def clean(self):
        super().clean()
        errors: dict = {}
        require_alt(errors, self, "club_photo", "club_photo_alt")
        if errors:
            raise ValidationError(errors)

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        context["trainers"] = Trainer.objects.select_related("photo")
        return context


class DojoKunLine(Orderable):
    page = ParentalKey("core.AboutPage", on_delete=models.CASCADE, related_name="kun_lines")
    japanese = models.CharField("Japans", max_length=60)
    romaji = models.CharField("Uitspraak in letters", max_length=80)
    dutch = models.CharField("Nederlands", max_length=160)

    panels = [FieldPanel("japanese"), FieldPanel("romaji"), FieldPanel("dutch")]

    class Meta(Orderable.Meta):
        verbose_name = "regel"
        verbose_name_plural = "regels"


class Trainer(Orderable):
    """A trainer or board member on the Over ons page. The list can grow or shrink; the order is set by dragging."""

    name = models.CharField("Naam", max_length=100)
    role = models.CharField("Functie", max_length=100, help_text="Bijvoorbeeld: Hoofdtrainer · 2de dan.")
    photo = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Foto",
    )
    photo_alt = models.CharField("Beschrijving van de foto", max_length=200, blank=True, help_text=ALT_HELP)
    bio = models.TextField("Tekst", max_length=500, blank=True)

    panels = [
        FieldPanel("name"),
        FieldPanel("role"),
        FieldPanel("photo"),
        FieldPanel("photo_alt"),
        FieldPanel("bio"),
    ]

    class Meta(Orderable.Meta):
        verbose_name = "trainer"
        verbose_name_plural = "trainers"

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        errors: dict = {}
        require_alt(errors, self, "photo", "photo_alt")
        if errors:
            raise ValidationError(errors)


class ClubPhone(Orderable):
    """One phone number with the name of the person to call. The footer shows the first word of the name (R56)."""

    club = ParentalKey("core.ClubInformation", on_delete=models.CASCADE, related_name="phones")
    name = models.CharField(
        "Naam", max_length=60, help_text="Bijvoorbeeld: Bart Van Kerkhove. In de voettekst staat alleen de voornaam."
    )
    number = models.CharField(
        "Telefoonnummer", max_length=30, help_text="Zoals je het schrijft, bijvoorbeeld 0478 58 28 98."
    )

    panels = [FieldPanel("name"), FieldPanel("number")]

    class Meta(Orderable.Meta):
        verbose_name = "telefoonnummer"
        verbose_name_plural = "telefoonnummers"

    def __str__(self):
        return f"{self.name}: {self.number}"

    def clean(self):
        super().clean()
        if self.number and normalise_phone(self.number) is None:
            raise ValidationError(
                {"number": "Dit is geen geldig telefoonnummer. Schrijf het bijvoorbeeld als 0478 58 28 98."}
            )

    @property
    def tel(self) -> str:
        return normalise_phone(self.number) or ""

    @property
    def short_label(self) -> str:
        return short_label(self.name)


@register_setting(icon="home", name="contactgegevens")
class ClubInformation(ClusterableModel, BaseSiteSetting):
    """Club facts, entered once and shown everywhere (header, footer, contact, location)."""

    club_name = models.CharField("Naam van de club", max_length=100, default="Fuji-Yama Karate Wachtebeke")
    footer_text = models.CharField(
        "Tekst in de voettekst", max_length=200, default="Shotokan karate voor jong en oud, in Wachtebeke."
    )
    email = models.EmailField("E-mailadres van de club", max_length=254, blank=True)
    facebook_url = models.URLField(
        "Facebook-pagina", max_length=300, blank=True, validators=[URLValidator(schemes=["https"])]
    )
    venue_name = models.CharField("Naam van de locatie", max_length=100, blank=True)
    street = models.CharField("Straat en nummer", max_length=100, blank=True)
    postal_code = models.CharField("Postcode", max_length=10, blank=True)
    city = models.CharField("Gemeente", max_length=60, blank=True)
    map_url = models.URLField(
        "Link naar de kaart",
        max_length=500,
        blank=True,
        validators=[URLValidator(schemes=["https"])],
        help_text="De link die opent als iemand op ‘Open in kaart’ klikt.",
    )
    trial_button_label = models.CharField("Knop bovenaan: tekst", max_length=40, default="Gratis proefles")
    trial_sticky_label = models.CharField(
        "Knop onderaan op de gsm: tekst", max_length=40, default="Gratis proefles aanvragen"
    )
    trial_target = models.ForeignKey(
        "wagtailcore.Page",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Beide knoppen openen deze pagina",
        help_text="Laat leeg voor de pagina Contact.",
    )
    copyright_start_year = models.PositiveSmallIntegerField(
        "Beginjaar van de auteursrechtregel",
        default=2024,
        validators=[MinValueValidator(1950), MaxValueValidator(2100)],
        help_text="Bijvoorbeeld 2024 geeft ‘© 2024 – 2026’ in de voettekst.",
    )
    share_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Afbeelding bij delen op sociale media",
        help_text="Standaardafbeelding als de site wordt gedeeld op bijvoorbeeld Facebook.",
    )
    share_image_alt = models.CharField("Beschrijving van de afbeelding", max_length=200, blank=True, help_text=ALT_HELP)
    belt_tooltip = models.TextField(
        "Uitleg bij de gordelstreep",
        max_length=400,
        default=(
            "De kleuren van de gordels, van wit naar zwart: ze tonen de voortgang van een karateka. "
            "De graden vóór de zwarte band heten kyu, daarna dan."
        ),
    )
    osu_tooltip = models.TextField(
        "Uitleg bij Osu!",
        max_length=400,
        default=(
            "押忍 (osu) is de typische karategroet. Vaak verklaard als “duwen” (押) en “volharden” (忍): een "
            "uitdrukking van respect en doorzettingsvermogen, gebruikt als groet, bevestiging en bedanking."
        ),
    )

    panels = [
        MultiFieldPanel(
            [FieldPanel("club_name"), FieldPanel("footer_text"), FieldPanel("copyright_start_year")],
            heading="De club",
        ),
        MultiFieldPanel(
            [FieldPanel("email"), InlinePanel("phones", label="Telefoonnummer"), FieldPanel("facebook_url")],
            heading="Contact",
        ),
        MultiFieldPanel(
            [
                FieldPanel("venue_name"),
                FieldPanel("street"),
                FieldRowPanel([FieldPanel("postal_code"), FieldPanel("city")]),
                FieldPanel("map_url"),
            ],
            heading="Locatie van de trainingen",
        ),
        MultiFieldPanel(
            [
                FieldPanel("trial_button_label"),
                FieldPanel("trial_sticky_label"),
                PageChooserPanel("trial_target", CORE_PAGE_MODELS),
            ],
            heading="Knoppen voor een proefles",
        ),
        MultiFieldPanel([FieldPanel("share_image"), FieldPanel("share_image_alt")], heading="Afbeelding bij delen"),
        MultiFieldPanel(
            [FieldPanel("belt_tooltip"), FieldPanel("osu_tooltip")], heading="Uitleg die verschijnt bij het aanwijzen"
        ),
    ]
    # One query for the settings, trial page and share image: every page shows them.
    select_related = ["trial_target", "share_image"]

    class Meta:
        verbose_name = "Contactgegevens"
        verbose_name_plural = "Contactgegevens"

    def clean(self):
        super().clean()
        errors: dict = {}
        require_alt(errors, self, "share_image", "share_image_alt")
        if errors:
            raise ValidationError(errors)

    @property
    def address_lines(self) -> list[str]:
        town = f"{self.postal_code} {self.city}".strip()
        return [line for line in (self.venue_name, self.street, town) if line]


@register_setting(icon="cogs", name="technisch")
class TechnicalSettings(BaseSiteSetting):
    """Technical settings that only administrators may change."""

    message_retention_months = models.PositiveSmallIntegerField(
        "Bewaartermijn van berichten (maanden)",
        default=12,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
        help_text="Berichten uit het contactformulier worden na dit aantal maanden automatisch gewist. "
        "Pas ook de privacytekst op de pagina Contact aan als je dit wijzigt.",
    )

    panels = [FieldPanel("message_retention_months")]

    class Meta:
        verbose_name = "Technische instellingen"
        verbose_name_plural = "Technische instellingen"


class JobState(models.Model):
    """Last run of a scheduled job. Holds only task names, timestamps and sanitised error codes."""

    name = models.CharField(max_length=60, unique=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error_code = models.CharField(max_length=60, blank=True)

    def __str__(self):
        return self.name
