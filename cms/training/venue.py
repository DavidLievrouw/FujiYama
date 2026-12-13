"""A venue snapshot (name, address, map link) and the club's default venue (R45)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Venue:
    name: str = ""
    address: str = ""
    map_url: str = ""

    def __bool__(self) -> bool:
        return bool(self.name or self.address or self.map_url)


def club_venue() -> Venue:
    """The default venue from the club information. Empty when the club information does not exist yet."""
    from core.models import ClubInformation

    info = ClubInformation.objects.filter(site__is_default_site=True).first()
    if info is None:
        return Venue()
    town = f"{info.postal_code} {info.city}".strip()
    address = ", ".join(part for part in (info.street, town) if part)
    return Venue(name=info.venue_name, address=address, map_url=info.map_url)
