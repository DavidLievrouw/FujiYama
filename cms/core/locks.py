"""Advisory locks on a dedicated connection, so closing an ordinary connection never releases them (§9c.1, §9c.3)."""

from contextlib import contextmanager

from django.db import connection


class LockNotAcquired(RuntimeError):
    pass


@contextmanager
def advisory_lock(name: str, timeout: int):
    """Hold a MariaDB GET_LOCK on its own connection. Raises LockNotAcquired on timeout; always releases."""
    lock_connection = connection.copy()
    try:
        with lock_connection.cursor() as cursor:
            cursor.execute("SELECT GET_LOCK(%s, %s)", [name, timeout])
            row = cursor.fetchone()
        if not row or row[0] != 1:
            raise LockNotAcquired(f"Could not acquire lock {name!r} within {timeout} seconds.")
        try:
            yield lock_connection
        finally:
            with lock_connection.cursor() as cursor:
                cursor.execute("SELECT RELEASE_LOCK(%s)", [name])
    finally:
        lock_connection.close()


def lock_is_free(name: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT IS_FREE_LOCK(%s)", [name])
        return cursor.fetchone()[0] == 1
