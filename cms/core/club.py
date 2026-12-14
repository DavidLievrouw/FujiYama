"""The fixed menu and the club facts used to seed a fresh site. After seeding, the CMS holds the truth: editors
change the club facts under Instellingen → Contactgegevens, and nothing else reads these at runtime except the menu."""

MENU = [
    {"label": "Home", "path": "/"},
    {"label": "Training", "path": "/training/"},
    {"label": "Kalender", "path": "/kalender/"},
    {"label": "Over ons", "path": "/over-ons/"},
    {"label": "Contact", "path": "/contact/"},
]
CONTACT_PATH = "/contact/"

SEED_CLUB_INFORMATION = {
    "email": "info@fuji-yama-karate.be",
    "facebook_url": "https://www.facebook.com/p/Fuji-Yama-Karate-Wachtebeke-100050519636327/",
    "venue_name": "Vrije Basisschool Sint-Laurens",
    "street": "Dr. Jules Persynplein 5",
    "postal_code": "9185",
    "city": "Lochristi (Wachtebeke)",  # Wachtebeke merged into Lochristi but kept its postcode
    "map_url": "https://www.google.com/maps/search/?api=1&query=Dr.+Jules+Persynplein+5+9185+Wachtebeke",
    "share_image_alt": "De berg Fuji boven de wolken",
}
SEED_PHONES = [
    ("Bart Van Kerkhove", "0478 58 28 98"),
    ("Céline De Munck", "0477 73 35 10"),
]
