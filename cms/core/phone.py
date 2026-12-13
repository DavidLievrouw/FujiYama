"""Phone numbers: editors type them the way people write them; the site derives a valid `tel:` value."""

import re

_ALLOWED = re.compile(r"^\+?[\d\s./()-]+$")


def normalise_phone(number: str) -> str | None:
    """Return the number in international form (`+32478582898`), or None when it is not a plausible number.

    Belgian numbers may be written with a leading 0 or 0032; other countries need the international prefix."""
    text = (number or "").strip()
    if not text or not _ALLOWED.match(text):
        return None
    if text.count("+") > 1 or ("+" in text and not text.startswith("+")):
        return None
    digits = re.sub(r"\D", "", text)
    if text.startswith("+"):
        international = digits
    elif digits.startswith("00"):
        international = digits[2:]
    elif digits.startswith("0"):
        international = "32" + digits[1:]
    else:
        return None
    if international.startswith("32"):
        valid = 10 <= len(international) <= 11  # 32 + 8 (fixed line) or 9 (mobile) digits
    else:
        valid = 8 <= len(international) <= 15
    return "+" + international if valid else None


def short_label(name: str) -> str:
    """The first word of a phone name, for the narrow footer (R56): 'Bart Van Kerkhove' becomes 'Bart'."""
    parts = (name or "").split()
    return parts[0] if parts else ""
