"""Compiles cms/locale/*/LC_MESSAGES/django.po to .mo with the standard library only.

Django's compilemessages needs GNU gettext, which neither the development machine nor the image has. The catalog is
small and simple (single-line msgid/msgstr, no plurals or contexts), so a few lines suffice. Commit the .mo file:
a test checks that it matches the .po."""

import re
import struct
from array import array
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
LINE = re.compile(r'^(msgid|msgstr)?\s*"(.*)"\s*$')


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m.group(1), m.group(0)), text)


def read_po(text: str) -> dict[str, str]:
    catalog: dict[str, str] = {}
    key = value = None
    part = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = LINE.match(line)
        if not match:
            raise ValueError(f"line {number}: only msgid/msgstr with quoted strings are supported")
        keyword, chunk = match.groups()
        chunk = _unescape(chunk)
        if keyword == "msgid":
            if key is not None:
                catalog[key] = value or ""
            key, value, part = chunk, None, "msgid"
        elif keyword == "msgstr":
            value, part = chunk, "msgstr"
        elif part == "msgid":
            key += chunk
        elif part == "msgstr":
            value += chunk
        else:
            raise ValueError(f"line {number}: a continuation line without msgid or msgstr")
    if key is not None:
        catalog[key] = value or ""
    return catalog


def write_mo(catalog: dict[str, str]) -> bytes:
    """The GNU .mo layout, as written by CPython's Tools/i18n/msgfmt.py."""
    keys = sorted(catalog)
    ids = strs = b""
    offsets = []
    for key in keys:
        key_bytes, value_bytes = key.encode(), catalog[key].encode()
        offsets.append((len(ids), len(key_bytes), len(strs), len(value_bytes)))
        ids += key_bytes + b"\0"
        strs += value_bytes + b"\0"
    key_start = 7 * 4 + 16 * len(keys)
    value_start = key_start + len(ids)
    key_offsets: list[int] = []
    value_offsets: list[int] = []
    for id_offset, id_length, str_offset, str_length in offsets:
        key_offsets += [id_length, id_offset + key_start]
        value_offsets += [str_length, str_offset + value_start]
    header = struct.pack("Iiiiiii", 0x950412DE, 0, len(keys), 7 * 4, 7 * 4 + len(keys) * 8, 0, 0)
    return header + array("i", key_offsets + value_offsets).tobytes() + ids + strs


def compile_po(po_path: Path) -> bytes:
    return write_mo(read_po(po_path.read_text(encoding="utf-8")))


def project_catalogs() -> list[Path]:
    return sorted(path for base in settings.LOCALE_PATHS for path in Path(base).glob("*/LC_MESSAGES/django.po"))


class Command(BaseCommand):
    help = "Compile the project's own translation catalogs (cms/locale) without GNU gettext."

    def handle(self, *args, **options):
        catalogs = project_catalogs()
        if not catalogs:
            raise CommandError("No django.po found under LOCALE_PATHS.")
        for po_path in catalogs:
            po_path.with_suffix(".mo").write_bytes(compile_po(po_path))
            self.stdout.write(f"Compiled {po_path.relative_to(settings.BASE_DIR)}")
