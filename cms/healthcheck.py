"""HTTP healthcheck for the `cms` container: GET /healthz on loopback with the configured Host, no redirects."""

import http.client
import os
import sys
from urllib.parse import urlparse


def main() -> int:
    site = urlparse(os.environ.get("SITE_URL", "https://fuji-yama.dalion.eu"))
    host = site.netloc
    try:
        connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=5)
        connection.request("GET", "/healthz", headers={"Host": host})
        status = connection.getresponse().status
    except OSError:
        return 1
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
