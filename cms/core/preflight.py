"""Database capability checks (R1, §9c.1). Fail clearly; never alter the shared server."""

from dataclasses import dataclass

from django.conf import settings
from django.db import connection

MIN_MARIADB = (10, 5)
REQUIRED_COLLATION = "utf8mb4_unicode_ci"
REQUIRED_TIME_ZONES = ("Europe/Brussels", "UTC")


@dataclass(frozen=True)
class Problem:
    code: str
    message: str


def _scalar(cursor, sql, params=None):
    cursor.execute(sql, params or [])
    row = cursor.fetchone()
    return row[0] if row else None


def check_database(conn=None) -> list[Problem]:
    """Return every incompatibility found; an empty list means the database is usable."""
    conn = conn or connection
    problems: list[Problem] = []
    with conn.cursor() as cursor:
        version = _scalar(cursor, "SELECT VERSION()") or ""
        if "mariadb" not in version.lower():
            problems.append(Problem("not_mariadb", "The database server is not MariaDB."))
        else:
            numbers = conn.mysql_version
            if tuple(numbers[:2]) < MIN_MARIADB:
                problems.append(Problem("mariadb_too_old", "MariaDB 10.5 or newer is required."))

        charset = _scalar(cursor, "SELECT @@character_set_database")
        collation = _scalar(cursor, "SELECT @@collation_database")
        if charset != "utf8mb4":
            problems.append(Problem("charset", "The database character set must be utf8mb4."))
        if collation != REQUIRED_COLLATION:
            problems.append(Problem("collation", f"The database collation must be {REQUIRED_COLLATION}."))
        if _scalar(cursor, "SELECT @@character_set_connection") != "utf8mb4":
            problems.append(Problem("connection_charset", "The connection character set must be utf8mb4."))

        sql_mode = (_scalar(cursor, "SELECT @@SESSION.sql_mode") or "").upper().split(",")
        if not {"STRICT_TRANS_TABLES", "STRICT_ALL_TABLES"} & set(sql_mode):
            problems.append(Problem("sql_mode", "Strict SQL mode (STRICT_TRANS_TABLES) is required."))

        engine = _scalar(cursor, "SELECT @@default_storage_engine")
        if engine != "InnoDB":
            problems.append(Problem("engine", "The default storage engine must be InnoDB."))

        isolation = _scalar(cursor, "SELECT @@SESSION.tx_isolation")
        if isolation != "READ-COMMITTED":
            problems.append(Problem("isolation", "The connection must use READ COMMITTED isolation."))

        for zone in REQUIRED_TIME_ZONES:
            if not _scalar(cursor, "SELECT CONVERT_TZ('2024-07-01 12:00:00', 'UTC', %s)", [zone]):
                problems.append(Problem("time_zones", "The named time zone tables are not loaded."))
                break
    return problems


def database_name() -> str:
    return settings.DATABASES["default"]["NAME"]
