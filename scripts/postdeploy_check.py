"""Read-only checks of a deployed site (M9; PLAN-2.md, "Placement of the later decisions").

Usage (from the repository root, with the development machine's uv):

    cd cms
    uv run python ..\\scripts\\postdeploy_check.py https://fuji-yama.dalion.eu --matomo-url https://stats.fuji-yama.dalion.eu

Everything is a plain GET unless an opt-in flag says otherwise:

    --ip-check       one failed sign-in with a made-up address, to see which client address the application stores
    --contact-test   one contact-form message marked TEST (needs Playwright's Chromium; the owner deletes it afterwards)

No load, no scans, no attack probes (R60). Nothing secret is read or printed. Exit code 1 when a check fails.
Without https (the local stack) the TLS, HSTS-redirect and Secure-cookie checks are skipped, not passed.
"""

import argparse
import gzip
import http.client
import re
import socket
import ssl
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

PAGES = ("/", "/training/", "/kalender/", "/over-ons/", "/contact/")
USER_AGENT = "FujiYamaPostDeployCheck/1.0"
IP_CHECK_USER = "m9-ipcheck@example.invalid"


@dataclass
class Response:
    status: int
    headers: dict[str, list[str]]
    body: bytes

    def header(self, name: str) -> str:
        return ", ".join(self.headers.get(name.lower(), []))

    def count(self, name: str) -> int:
        return len(self.headers.get(name.lower(), []))

    @property
    def text(self) -> str:
        body = gzip.decompress(self.body) if self.header("content-encoding") == "gzip" else self.body
        return body.decode("utf-8", "replace")


@dataclass
class Report:
    rows: list[tuple[str, str, str]] = field(default_factory=list)

    def add(self, state: str, name: str, detail: str = "") -> None:
        self.rows.append((state, name, detail))
        print(f"{state:5} {name}" + (f"  ({detail})" if detail else ""))

    def check(self, condition: bool, name: str, detail: str = "") -> bool:
        self.add("PASS" if condition else "FAIL", name, "" if condition else detail)
        return condition

    @property
    def failures(self) -> int:
        return sum(1 for state, _, _ in self.rows if state == "FAIL")


class Site:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        parts = urlsplit(self.base)
        self.https = parts.scheme == "https"
        self.host = parts.hostname or ""
        self.port = parts.port or (443 if self.https else 80)
        self.netloc = parts.netloc

    def get(
        self, path: str, headers: dict[str, str] | None = None, *, method: str = "GET", body: bytes | None = None
    ) -> Response:
        if self.https:
            connection: http.client.HTTPConnection = http.client.HTTPSConnection(
                self.host, self.port, timeout=20, context=ssl.create_default_context()
            )
        else:
            connection = http.client.HTTPConnection(self.host, self.port, timeout=20)
        request_headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity", **(headers or {})}
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            collected: dict[str, list[str]] = {}
            for name, value in response.getheaders():
                collected.setdefault(name.lower(), []).append(value)
            return Response(response.status, collected, response.read())
        finally:
            connection.close()


def check_pages(site: Site, report: Report, matomo_url: str) -> str:
    home_html = ""
    for path in PAGES:
        response = site.get(path)
        ok = report.check(response.status == 200, f"{path} answers 200", f"got {response.status}")
        if not ok:
            continue
        html = response.text
        if path == "/":
            home_html = html
        report.check(bool(re.search(r'<html lang="nl', html)), f"{path} is Dutch", "no lang=nl on <html>")
        canonical = re.search(r'<link rel="canonical" href="([^"]+)"', html)
        report.check(
            bool(canonical) and canonical.group(1).startswith(site.base),
            f"{path} canonical URL is on this host",
            canonical.group(1) if canonical else "no canonical link",
        )
        report.check("noindex" not in html.lower(), f"{path} is indexable (R52)", "noindex found")
        if matomo_url:
            report.check(
                f"{matomo_url}" in response.header("content-security-policy"), f"{path} CSP names the statistics origin"
            )
    return home_html


def check_slashless_paths(site: Site, report: Report) -> None:
    # The old JouwWeb site had no trailing slashes, so these are the URLs search engines and visitors still use.
    for path in PAGES[1:]:
        response = site.get(path.rstrip("/"))
        location = response.header("location")
        stays_on_https = location == path or location.startswith(f"{site.base}{path}")
        report.check(
            response.status == 301 and stays_on_https,
            f"{path.rstrip('/')} redirects once, permanently, to {path} (no http:// hop)",
            f"{response.status} {location}",
        )


def check_headers(site: Site, report: Report, matomo_url: str) -> None:
    home = site.get("/")
    csp = home.header("content-security-policy")
    report.check(
        "default-src 'none'" in csp and "unsafe-inline" not in csp and "unsafe-eval" not in csp,
        "public CSP is strict",
        csp,
    )
    third_party = [
        origin for origin in re.findall(r"https?://[^\s;']+", csp) if origin.rstrip("/") != matomo_url.rstrip("/")
    ]
    report.check(not third_party, "public CSP has no third-party origin", ", ".join(third_party))
    report.check(
        ("script-src 'self' " + matomo_url.rstrip("/") in csp) if matomo_url else ("script-src 'self';" in csp),
        "public CSP script-src matches MATOMO_URL",
        csp,
    )
    expected = {
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "referrer-policy": "strict-origin-when-cross-origin",
        "cross-origin-opener-policy": "same-origin",
        "cross-origin-resource-policy": "same-origin",
    }
    for name, value in expected.items():
        report.check(home.header(name) == value, f"header {name}: {value}", home.header(name) or "missing")
    report.check("permissions-policy" in home.headers, "header permissions-policy present")
    report.check("set-cookie" not in home.headers, "the home page sets no cookie (R8)", home.header("set-cookie"))
    if site.https:
        hsts = home.header("strict-transport-security")
        report.check(hsts.startswith("max-age="), "HSTS present", hsts or "missing")
        report.check(
            home.count("strict-transport-security") == 1,
            "HSTS appears once",
            f"{home.count('strict-transport-security')} times",
        )
    else:
        report.add("SKIP", "HSTS (not https)")

    login = site.get("/beheer/login/")
    admin_csp = login.header("content-security-policy")
    report.check(login.status == 200, "/beheer/login/ answers 200", f"got {login.status}")
    report.check(
        "no-store" in login.header("cache-control"), "admin responses are no-store", login.header("cache-control")
    )
    report.check("frame-ancestors 'self'" in admin_csp, "admin CSP is the admin one", admin_csp)
    cookies = login.headers.get("set-cookie", [])
    report.check(all("HttpOnly" in c for c in cookies), "admin cookies are HttpOnly")
    report.check(all("SameSite=Lax" in c or "SameSite=Strict" in c for c in cookies), "admin cookies are SameSite")
    if site.https:
        report.check(
            all("Secure" in c for c in cookies),
            "admin cookies are Secure",
            "; ".join(c.split(";")[0].split("=")[0] for c in cookies),
        )
    else:
        report.add("SKIP", "Secure cookies (not https)")
    redirect = site.get("/beheer/")
    report.check(
        redirect.status in (301, 302) and "/beheer/login/" in redirect.header("location"),
        "/beheer/ sends anonymous visitors to the login",
        f"{redirect.status} {redirect.header('location')}",
    )


def check_compression(site: Site, report: Report) -> None:
    plain = site.get("/")
    packed = site.get("/", {"Accept-Encoding": "gzip"})
    report.check(
        packed.header("content-encoding") == "gzip",
        "the home page is compressed",
        packed.header("content-encoding") or "none",
    )
    report.check(
        packed.count("content-encoding") == 1,
        "Content-Encoding appears once (R62)",
        f"{packed.count('content-encoding')} times",
    )
    report.check(
        "accept-encoding" in packed.header("vary").lower(), "Vary names Accept-Encoding", packed.header("vary")
    )
    report.check(packed.text == plain.text, "compressed and plain bodies are identical")
    for path in ("/contact/", "/beheer/login/"):
        response = site.get(path, {"Accept-Encoding": "gzip"})
        report.check(
            response.header("content-encoding") == "",
            f"{path} is not compressed (BREACH)",
            response.header("content-encoding"),
        )


def check_files(site: Site, report: Report, home_html: str) -> None:
    robots = site.get("/robots.txt")
    report.check(
        robots.status == 200 and "Disallow: /beheer/" in robots.text,
        "robots.txt blocks only the admin",
        robots.text[:120],
    )
    report.check(f"Sitemap: {site.base}/sitemap.xml" in robots.text, "robots.txt points to the sitemap on this host")
    sitemap = site.get("/sitemap.xml")
    locations = re.findall(r"<loc>([^<]+)</loc>", sitemap.text)
    report.check(
        sitemap.status == 200 and len(locations) == 5,
        "sitemap.xml lists five pages",
        f"{sitemap.status}, {len(locations)} entries",
    )
    report.check(
        all(loc.startswith(site.base + "/") for loc in locations), "sitemap URLs are on this host", ", ".join(locations)
    )

    missing = site.get("/dit-bestaat-niet-m9/")
    report.check(
        "DEBUG = True" not in missing.text,
        "Django debug mode is off (the local stack runs with it on)",
        "technical 404 page",
    )
    report.check(
        missing.status == 404 and bool(re.search(r'<html lang="nl', missing.text)) and "<link" in missing.text,
        "the 404 page is the styled Dutch one",
        str(missing.status),
    )
    for path in ("/.env", "/.git/config", "/admin/", "/api/", "/_web_ok"):
        response = site.get(path)
        report.check(response.status in (403, 404), f"{path} is not served", f"got {response.status}")

    stylesheet = re.search(r'href="(/static/[^"]+\.[0-9a-f]{8,}\.css)"', home_html)
    if stylesheet:
        response = site.get(stylesheet.group(1))
        report.check(
            response.status == 200 and "immutable" in response.header("cache-control"),
            "hashed static files are immutable",
            response.header("cache-control"),
        )
    else:
        report.add("WARN", "the stylesheet has no content hash in its name (expected only with DJANGO_DEBUG on)")
    image = re.search(r'src="(/media/[^"]+)"', home_html)
    if image:
        response = site.get(image.group(1))
        report.check(
            response.status == 200 and response.header("x-content-type-options") == "nosniff",
            "media is served with nosniff",
            str(response.status),
        )
        report.check(
            "default-src 'none'" in response.header("content-security-policy"), "media carries a locked-down CSP"
        )
    else:
        report.add("WARN", "no image found on the home page to test media delivery")


def check_tls(site: Site, report: Report) -> None:
    if not site.https:
        report.add("SKIP", "TLS and the http-to-https redirect (not https)")
        return
    plain = Site(f"http://{site.netloc if site.port != 443 else site.host}")
    try:
        response = plain.get("/")
        report.check(
            response.status in (301, 302, 307, 308) and response.header("location").startswith("https://"),
            "plain http redirects to https",
            f"{response.status} {response.header('location')}",
        )
    except OSError as exc:
        report.add("FAIL", "plain http redirects to https", f"connection failed: {type(exc).__name__}")
    context = ssl.create_default_context()
    with (
        socket.create_connection((site.host, site.port), timeout=20) as raw,
        context.wrap_socket(raw, server_hostname=site.host) as tls,
    ):
        certificate = tls.getpeercert() or {}
        expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(certificate["notAfter"]), UTC)
        days = (expires - datetime.now(UTC)).days
        report.check(days >= 14, "the certificate is valid for at least 14 more days", f"{days} days")
        report.check(tls.version() in ("TLSv1.2", "TLSv1.3"), "TLS 1.2 or newer", str(tls.version()))


TRACKER_SCRIPT = re.compile(r"/static/js/stats(\.[0-9a-f]+)?\.js")


def check_matomo(site: Site, report: Report, matomo_url: str, home_html: str) -> None:
    if not matomo_url:
        report.check(not TRACKER_SCRIPT.search(home_html), "no tracker markup without MATOMO_URL")
        return
    report.check(
        bool(TRACKER_SCRIPT.search(home_html)) and "data-matomo-url" in home_html,
        "the home page loads the tracker from its own files",
    )
    stats = Site(matomo_url)
    tracker = stats.get("/matomo.php")
    report.check(tracker.status in (200, 204), "matomo.php answers", f"got {tracker.status}")
    script = stats.get("/matomo.js")
    report.check(script.status == 200, "matomo.js answers", f"got {script.status}")
    login = stats.get("/index.php")
    report.check(login.status in (200, 302), "the Matomo interface answers", f"got {login.status}")
    wizard = stats.get("/index.php?module=Installation&action=welcome")
    report.check(
        "installation" not in wizard.text.lower() or wizard.status != 200,
        "the Matomo installation wizard is closed",
        f"got {wizard.status}",
    )
    if stats.https:
        report.check(
            login.header("strict-transport-security") != "" or tracker.header("strict-transport-security") != "",
            "the statistics host sends HSTS",
        )


def check_client_ip(site: Site, report: Report) -> None:
    """One failed sign-in for an address that does not exist. Axes stores the client address it saw."""
    page = site.get("/beheer/login/")
    token_cookie = next((c.split(";")[0] for c in page.headers.get("set-cookie", []) if c.startswith("csrftoken=")), "")
    field_match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.text)
    if not token_cookie or not field_match:
        report.add("FAIL", "client IP check: could not read the sign-in form")
        return
    form = f"csrfmiddlewaretoken={field_match.group(1)}&username={IP_CHECK_USER}&password=not-a-password"
    started = datetime.now(UTC)
    response = site.get(
        "/beheer/login/",
        {
            "Cookie": token_cookie,
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": f"{site.base}/beheer/login/",
        },
        method="POST",
        body=form.encode(),
    )
    report.check(
        response.status in (200, 429), "client IP check: the failed sign-in was answered", f"got {response.status}"
    )
    print(f"\nClient IP check sent at {started:%Y-%m-%d %H:%M:%S} UTC for the address {IP_CHECK_USER}.")
    print(
        "The owner reads what the application stored (README, 'Real client IP') and compares it with the public address"
    )
    print("of this machine. A private address (10.x, 172.16-31.x, 192.168.x) means the proxy address was stored:")
    print("fix TRUSTED_PROXY.\n")


def check_contact(site: Site, report: Report) -> None:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ImportError:
        report.add("FAIL", "contact test: run this script with `uv run` inside cms/ so Playwright is available")
        return
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(user_agent=USER_AGENT)
            page.goto(f"{site.base}/contact/")
            page.fill("#naam", "TEST")
            page.fill("#email", "test@example.invalid")
            page.fill("#bericht", "TEST - automated go-live check. The owner deletes this message.")
            time.sleep(3)  # the signed form must be at least two seconds old
            page.click("button[type=submit]")
            try:
                page.wait_for_selector(".form-success", timeout=30000)
                report.add("PASS", "contact test: the form accepted the TEST message")
            except PlaywrightTimeout:
                error = (
                    page.locator(".form-error").first.inner_text()
                    if page.locator(".form-error").count()
                    else "no confirmation"
                )
                report.add("FAIL", "contact test", error)
        finally:
            browser.close()
    print("\nDelete the message named TEST under Berichten in the admin. With SMTP on, the club also gets a mail.\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base_url", help="for example https://fuji-yama.dalion.eu")
    parser.add_argument(
        "--matomo-url", default="", help="the statistics origin (MATOMO_URL); leave out when it is not set"
    )
    parser.add_argument(
        "--ip-check", action="store_true", help="make one failed sign-in to learn the stored client address"
    )
    parser.add_argument("--contact-test", action="store_true", help="send one contact message marked TEST")
    arguments = parser.parse_args()

    site = Site(arguments.base_url)
    matomo_url = arguments.matomo_url.rstrip("/")
    report = Report()
    print(f"Checking {site.base} at {datetime.now(UTC):%Y-%m-%d %H:%M:%S} UTC\n")
    home_html = check_pages(site, report, matomo_url)
    check_slashless_paths(site, report)
    check_headers(site, report, matomo_url)
    check_compression(site, report)
    check_files(site, report, home_html)
    check_tls(site, report)
    check_matomo(site, report, matomo_url, home_html)
    if arguments.ip_check:
        check_client_ip(site, report)
    if arguments.contact_test:
        check_contact(site, report)
    print(f"\n{len(report.rows)} checks, {report.failures} failed.")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())
