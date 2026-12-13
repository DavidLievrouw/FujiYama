"""Club facts, kept in one place. Milestone 2 moves them into editable site settings; templates never hard-code them."""

CLUB_NAME = "Fuji-Yama Karate Wachtebeke"
CLUB_TAGLINE = "Shotokan karate voor jong en oud, in Wachtebeke."
CONTACT_EMAIL = "info@fuji-yama-karate.be"
PHONES = [
    {"name": "Bart", "number": "0478 58 28 98", "tel": "+32478582898"},
    {"name": "Céline", "number": "0477 73 35 10", "tel": "+32477733510"},
]
FACEBOOK_URL = "https://www.facebook.com/p/Fuji-Yama-Karate-Wachtebeke-100050519636327/"
COPYRIGHT_START_YEAR = 2024
TRIAL_BUTTON_LABEL = "Gratis proefles"
TRIAL_STICKY_LABEL = "Gratis proefles aanvragen"
BELT_TOOLTIP = (
    "De kleuren van de gordels, van wit naar zwart: ze tonen de voortgang van een karateka. "
    "De graden vóór de zwarte band heten kyu, daarna dan."
)
OSU_TOOLTIP = (
    "押忍 (osu) is de typische karategroet. Vaak verklaard als “duwen” (押) en “volharden” (忍): een uitdrukking "
    "van respect en doorzettingsvermogen, gebruikt als groet, bevestiging en bedanking."
)

MENU = [
    {"label": "Home", "path": "/"},
    {"label": "Training", "path": "/training/"},
    {"label": "Kalender", "path": "/kalender/"},
    {"label": "Over ons", "path": "/over-ons/"},
    {"label": "Contact", "path": "/contact/"},
]
CONTACT_PATH = "/contact/"
