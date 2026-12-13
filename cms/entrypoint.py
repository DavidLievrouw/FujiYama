"""Container entrypoint for the `cms` service.

`serve` (default): check media access, run startup (preflight, migrations, bootstrap under a DB lock), then exec
gunicorn bound to the internal `cms-http` address and loopback only. Any other command runs as given, without implicit
migration, account creation or reset (used by `jobs` and one-off commands).
"""

import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ALIAS = os.environ.get("CMS_HTTP_ALIAS", "cms-http")
PORT = 8000


def fail(message: str) -> None:
    print(f"entrypoint: {message}", file=sys.stderr, flush=True)
    sys.exit(1)


def check_media() -> None:
    media = Path(os.environ.get("MEDIA_ROOT", "/app/media"))
    if not media.is_dir():
        fail("MEDIA_ROOT does not exist.")
    try:
        with tempfile.NamedTemporaryFile(dir=media, prefix=".write-check-") as handle:
            handle.write(b"ok")
            handle.flush()
    except OSError:
        fail("MEDIA_ROOT is not writable by this user (expected UID 10001).")


def resolve_alias() -> str:
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(ALIAS, PORT, socket.AF_INET, socket.SOCK_STREAM)}
    except socket.gaierror:
        fail(f"Cannot resolve the internal alias {ALIAS!r}; is the service attached to the internal network?")
    if len(addresses) != 1:
        fail(f"Alias {ALIAS!r} must resolve to exactly one address.")
    return addresses.pop()


def serve() -> None:
    check_media()
    startup = subprocess.run([sys.executable, "manage.py", "startup"], check=False)
    if startup.returncode != 0:
        fail("startup failed; not starting the web server.")
    internal_ip = resolve_alias()
    arguments = [
        "gunicorn",
        "fujiyama.wsgi:application",
        "--workers",
        os.environ.get("GUNICORN_WORKERS", "2"),
        "--bind",
        f"{internal_ip}:{PORT}",
        "--bind",
        f"127.0.0.1:{PORT}",
        "--worker-tmp-dir",
        "/tmp",  # noqa: S108
        "--timeout",
        "30",
        "--error-logfile",
        "-",
    ]
    os.execvp("gunicorn", arguments)


def main() -> None:
    command = sys.argv[1:]
    if not command or command == ["serve"]:
        serve()
    os.execvp(command[0], command)


if __name__ == "__main__":
    main()
