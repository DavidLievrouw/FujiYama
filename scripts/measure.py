"""Measurement helper for the M8 performance pass (README, "Performance and resources").

Run from the repository root against the local stack (`docker-compose.local.yml`, `--profile stats` for Matomo):

    cd cms; uv run python ..\\scripts\\measure.py <command> [options]

Standard library only (Pillow, from the cms environment, builds the upload photo). It holds no secrets: sessions are
created inside the running local stack and live only in this process. Commands:

    stats      sample `docker stats` for a number of seconds (S1 idle)
    burst      S2: a burst of GET requests over the public pages
    admin      S3: an administrator and an editor open the dashboard, every list and the first edit form
    upload     S4: two simultaneous uploads of the largest allowed photo, then the first rendition view
    jobs       S5: every jobs task 200 times in a row (RSS and database connections)
    archive    S6: one Matomo core:archive run
    transfer   bytes on the wire per page, with and without gzip
    headers    response headers of representative URLs, written to a file (compare two files with a diff)
    oracle     normalised HTML of the public pages with a frozen clock, written to a file
    queries    SQL query count and time per URL in the running stack
    health     seconds until a service reports healthy after a restart
"""

# Local measurement tool: fixed docker/http arguments, no untrusted input; embedded session scripts keep long lines.
# ruff: noqa: S310, S603, S607, E501
import argparse
import gzip
import json
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Python resolves "localhost" to ::1 first and waits 2 s per connection: connect by IPv4, keep the Host header.
BASE = "http://127.0.0.1:8080"
HOST = {"Host": "localhost:8080"}
PREFIX = "fuji-yama-local-"
CMS = PREFIX + "cms"
JOBS = PREFIX + "jobs"
ALL_SERVICES = ["web", "cms", "jobs", "mailpit", "matomo", "matomo-archiver"]
PUBLIC_PAGES = ["/", "/training/", "/kalender/", "/over-ons/", "/contact/"]
CALENDAR_VIEWS = ["/kalender/", "/kalender/?maanden=12", "/kalender/2026/12/"]
UNITS = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "kB": 1000, "MB": 1000**2, "GB": 1000**3}
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def containers(names=None):
    return [PREFIX + name for name in (names or ALL_SERVICES)]


def run(*command, stdin=None, timeout=900):
    result = subprocess.run(command, input=stdin, capture_output=True, timeout=timeout, check=False)
    return result.returncode, result.stdout.decode("utf-8", "replace"), result.stderr.decode("utf-8", "replace")


def in_container(name, script, args=("manage.py", "shell")):
    code, out, err = run("docker", "exec", "-i", name, "python", *args, stdin=script.encode("utf-8"))
    if code != 0:
        sys.exit(f"docker exec failed ({code}): {err[-800:]}")
    return out


def marked(out, marker):
    """The JSON that follows a marker on its own line (the Django shell also prints log lines)."""
    for line in out.splitlines():
        if line.startswith(marker):
            return json.loads(line[len(marker) :])
    sys.exit(f"no {marker} line in the output: {out[-500:]}")


def mib(text):
    match = re.match(r"([\d.]+)\s*([A-Za-z]+)", text.strip())
    return float(match.group(1)) * UNITS[match.group(2)] / 1024**2


class Sampler:
    """`docker stats` streamed about once a second: memory (MiB), CPU % and PIDs per container."""

    def __init__(self, names):
        self.names = names
        self.rows = defaultdict(list)
        self.process = None

    def start(self):
        self.process = subprocess.Popen(
            ["docker", "stats", "--format", "{{json .}}", *self.names],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        threading.Thread(target=self._read, daemon=True).start()
        time.sleep(3)  # the first sample is not representative
        return self

    def _read(self):
        for line in self.process.stdout:
            line = ANSI.sub("", line).strip()
            if not line.startswith("{"):
                continue
            row = json.loads(line)
            self.rows[row["Name"]].append(
                (mib(row["MemUsage"].split("/")[0]), float(row["CPUPerc"].rstrip("%")), int(row["PIDs"]))
            )

    def stop(self):
        self.process.terminate()
        return self

    def summary(self):
        result = {}
        for name, rows in sorted(self.rows.items()):
            memory, cpu, pids = zip(*rows, strict=True)
            result[name.removeprefix(PREFIX)] = {
                "samples": len(rows),
                "mem_median_mib": round(statistics.median(memory), 1),
                "mem_peak_mib": round(max(memory), 1),
                "cpu_mean_pct": round(statistics.mean(cpu), 2),
                "cpu_peak_pct": round(max(cpu), 1),
                "pids_peak": max(pids),
            }
        return result


def inspect_state():
    """OOMKilled and restart count per service."""
    result = {}
    for name in containers():
        code, out, _ = run("docker", "inspect", "-f", "{{.State.OOMKilled}} {{.RestartCount}}", name)
        if code == 0:
            result[name.removeprefix(PREFIX)] = out.strip()
    return result


def db_connections():
    script = (
        "from django.db import connection\n"
        "c = connection.cursor()\n"
        "c.execute(\"select count(*) from information_schema.processlist where user = 'fujiyama'\")\n"
        "print('CONNECTIONS ' + str(c.fetchone()[0] - 1))\n"  # minus this shell's own connection
    )
    return int(in_container(CMS, script).split("CONNECTIONS ")[1].split()[0])


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Session:
    """A tiny cookie-keeping HTTP client (redirects are not followed) for the local stack."""

    def __init__(self, cookies=None):
        self.cookies = dict(cookies or {})
        self.opener = urllib.request.build_opener(_NoRedirect)

    def request(self, path, data=None, headers=None, method=None):
        merged = {"Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items()), **HOST, **(headers or {})}
        request = urllib.request.Request(BASE + path, data=data, headers=merged, method=method)
        started = time.perf_counter()
        try:
            response = self.opener.open(request, timeout=120)
        except urllib.error.HTTPError as error:
            response = error
        body = response.read()
        for header in response.headers.get_all("Set-Cookie") or []:
            name, _, rest = header.partition("=")
            self.cookies[name] = rest.split(";")[0]
        return response.code, body, time.perf_counter() - started

    def get(self, path, headers=None):
        return self.request(path, headers=headers)


SESSIONS_SCRIPT = r"""
import os
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice

User = get_user_model()
admin = User.objects.get(email__iexact=os.environ["INITIAL_ADMIN_EMAIL"])
editor, _ = User.objects.get_or_create(
    email="m8-editor@example.test", defaults={"first_name": "Sam", "last_name": "Meting", "is_active": True}
)
editor.groups.add(Group.objects.get(name="Redacteur"))
keys = {}
for label, user in (("admin", admin), ("editor", editor)):
    User.objects.filter(pk=user.pk).update(must_change_password=False)
    device = TOTPDevice.objects.filter(user=user, confirmed=True).first() or TOTPDevice.objects.create(
        user=user, name="m8", confirmed=True
    )
    client = Client()
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    keys[label] = session.session_key
print("SESSIONS " + ",".join(f"{k}={v}" for k, v in keys.items()))
"""


def admin_sessions():
    out = in_container(CMS, SESSIONS_SCRIPT)
    line = re.search(r"SESSIONS (\S+)", out).group(1)
    return dict(pair.split("=") for pair in line.split(","))


def percentile(values, share):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * share))]


def cmd_stats(args):
    sampler = Sampler(containers()).start()
    time.sleep(args.seconds)
    print(json.dumps(sampler.stop().summary(), indent=1))
    print("state (OOMKilled, restarts):", inspect_state())


def cmd_burst(args):
    urls = [*PUBLIC_PAGES, "/kalender/?maanden=12", "/kalender/2026/12/"]
    plan = [urls[i % len(urls)] for i in range(args.requests)]
    sampler = Sampler(containers()).start()
    statuses, timings = defaultdict(int), []

    def fetch(path):
        status, _, elapsed = Session().get(path)
        return status, elapsed

    started = time.perf_counter()
    with ThreadPoolExecutor(args.concurrency) as pool:
        for status, elapsed in pool.map(fetch, plan):
            statuses[status] += 1
            timings.append(elapsed)
    total = time.perf_counter() - started
    time.sleep(3)
    summary = sampler.stop().summary()
    print(
        json.dumps(
            {
                "requests": len(plan),
                "seconds": round(total, 1),
                "statuses": dict(statuses),
                "latency_ms": {
                    "median": round(statistics.median(timings) * 1000),
                    "p95": round(percentile(timings, 0.95) * 1000),
                    "max": round(max(timings) * 1000),
                },
                "services": summary,
                "db_connections_after": db_connections(),
                "state": inspect_state(),
            },
            indent=1,
        )
    )


EDIT_LINK = re.compile(r'href="(/beheer/[^"?]*/edit/[^"]+)"')
LISTS = [
    "/beheer/",
    "/beheer/pages/",
    "/beheer/snippets/",
    "/beheer/snippets/training/trainingslot/",
    "/beheer/snippets/training/closureperiod/",
    "/beheer/snippets/training/sessionoverride/",
    "/beheer/snippets/club_calendar/calendarevent/",
    "/beheer/snippets/core/trainer/",
    "/beheer/snippets/training/faqitem/",
    "/beheer/snippets/training/traininggroup/",
    "/beheer/berichten/",
    "/beheer/users/",
    "/beheer/images/",
    "/beheer/account/",
    "/beheer/handleiding/",
]


def crawl(session):
    """Every list, then the first edit form found in each. Returns (path, status, seconds) rows."""
    rows = []
    for path in LISTS:
        status, body, elapsed = session.get(path)
        rows.append((path, status, elapsed))
        if status == 200:
            match = EDIT_LINK.search(body.decode("utf-8", "replace"))
            if match:
                edit = match.group(1)
                status, _, elapsed = session.get(edit)
                rows.append((edit, status, elapsed))
    return rows


def cmd_admin(args):
    sessions = admin_sessions()
    sampler = Sampler(containers(["web", "cms", "jobs"])).start()
    report = {}
    for role in ("admin", "editor"):
        session = Session({"sessionid": sessions[role]})
        rows = [row for _ in range(max(args.repeat, 1)) for row in crawl(session)]
        statuses = defaultdict(int)
        for _, status, _ in rows:
            statuses[status] += 1
        report[role] = {
            "requests": len(rows),
            "statuses": dict(statuses),
            "median_ms": round(statistics.median(r[2] for r in rows) * 1000),
            "slowest": [(r[0], r[1], round(r[2] * 1000)) for r in sorted(rows, key=lambda r: -r[2])[:3]],
        }
    time.sleep(3)
    report["services"] = sampler.stop().summary()
    report["db_connections_after"] = db_connections()
    print(json.dumps(report, indent=1))


def make_photo(directory):
    """A 4000 x 4000 JPEG just under the 5 MiB upload limit (R21)."""
    from PIL import Image

    path = Path(directory) / "m8-largest.jpg"
    noise = Image.effect_noise((4000, 4000), 18)
    gradient = Image.linear_gradient("L").resize((4000, 4000))
    image = Image.merge("RGB", (noise, gradient, Image.blend(noise, gradient, 0.5)))
    for quality in range(95, 30, -5):
        image.save(path, "JPEG", quality=quality)
        if path.stat().st_size < 5 * 1024 * 1024 - 4096:
            break
    return path


def multipart(fields, file_field, filename, content):
    boundary = uuid.uuid4().hex
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields.items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
        "Content-Type: image/jpeg\r\n\r\n".encode()
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def cmd_upload(args):
    import tempfile

    sessions = admin_sessions()
    with tempfile.TemporaryDirectory() as directory:
        content = make_photo(directory).read_bytes()
    print(f"photo: {len(content) / 1024 / 1024:.2f} MiB")
    session = Session({"sessionid": sessions["admin"]})
    _, body, _ = session.get("/beheer/images/multiple/add/")
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', body.decode("utf-8", "replace"))
    csrf = token.group(1) if token else session.cookies.get("csrftoken", "")
    sampler = Sampler(containers(["web", "cms"])).start()

    def upload(index):
        data, content_type = multipart({"csrfmiddlewaretoken": csrf}, "files[]", f"m8-{index}.jpg", content)
        status, response, elapsed = Session(session.cookies).request(
            "/beheer/images/multiple/add/",
            data=data,
            headers={"Content-Type": content_type, "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest"},
        )
        return status, response[:160].decode("utf-8", "replace"), round(elapsed, 1)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(upload, range(2)))
    listing_status, _, listing_time = session.get("/beheer/images/")
    time.sleep(3)
    print(
        json.dumps(
            {
                "uploads": results,
                "first_listing_view": [listing_status, round(listing_time, 1)],
                "services": sampler.stop().summary(),
                "state": inspect_state(),
            },
            indent=1,
        )
    )


JOBS_SCRIPT = r"""
from django.db import connection
from django.utils import timezone
from core import jobs

def rss():
    with open("/proc/self/status") as handle:
        return next(int(line.split()[1]) for line in handle if line.startswith("VmRSS"))

def connections():
    cursor = connection.cursor()
    cursor.execute("select count(*) from information_schema.processlist where user = 'fujiyama'")
    return cursor.fetchone()[0]

for task in (*jobs.POLL_TASKS, *jobs.DAILY_TASKS):
    jobs.run_task(task, timezone.now())
    before, conns_before = rss(), connections()
    for _ in range(200):
        assert jobs.run_task(task, timezone.now()), task.name
    after = rss()
    print(f"JOBTASK {task.name} rss_before_kib={before} rss_after_kib={after} growth_kib={after - before} "
          f"connections_before={conns_before} connections_after={connections()}")
"""


def cmd_jobs(args):
    sampler = Sampler(containers(["jobs"])).start()
    out = in_container(JOBS, JOBS_SCRIPT)
    print("\n".join(line for line in out.splitlines() if line.startswith("JOBTASK")))
    print(json.dumps(sampler.stop().summary(), indent=1))


def cmd_archive(args):
    sampler = Sampler(containers(["matomo", "matomo-archiver"])).start()
    started = time.perf_counter()
    code, _, _ = run(
        "docker", "exec", PREFIX + "matomo-archiver", "php", "console", "core:archive", "--url=http://localhost:8081"
    )
    elapsed = time.perf_counter() - started
    time.sleep(2)
    print(json.dumps({"exit": code, "seconds": round(elapsed, 1), "services": sampler.stop().summary()}, indent=1))


ASSET = re.compile(r'(?:src|href)="(/static/[^"]+)"')
FONT = re.compile(r"url\(\s*['\"]?([^)'\"]+\.woff2?)")
KINDS = {".css": "css", ".js": "js", ".woff2": "font", ".woff": "font"}


def kind_of(path):
    return KINDS.get(Path(path.split("?")[0]).suffix.lower(), "img")


def cmd_transfer(args):
    """Wire bytes per page: the HTML, the `/static/` files it references, and the fonts its stylesheets reference."""
    report = {}
    for page in PUBLIC_PAGES:
        for gz in (False, True):
            accept = {"Accept-Encoding": "gzip" if gz else "identity"}
            html = Session().request(page, headers=accept)[1]
            text = (gzip.decompress(html) if html[:2] == b"\x1f\x8b" else html).decode("utf-8", "replace")
            totals = defaultdict(int)
            totals["html"] = len(html)
            queue, seen = sorted(set(ASSET.findall(text))), set()
            while queue:
                path = queue.pop()
                if path in seen:
                    continue
                seen.add(path)
                body = Session().get(path, headers=accept)[1]
                totals[kind_of(path)] += len(body)
                if kind_of(path) == "css":
                    css = Session().get(path, headers={"Accept-Encoding": "identity"})[1].decode("utf-8", "replace")
                    queue.extend(
                        font if font.startswith("/") else path.rsplit("/", 1)[0] + "/" + font
                        for font in FONT.findall(css)
                    )
            totals["total"] = sum(totals.values())
            report.setdefault(page, {})["gzip" if gz else "plain"] = dict(totals)
    print(json.dumps(report, indent=1))


HEADER_URLS = ["/", "/training/", "/kalender/", "/over-ons/", "/contact/", "/healthz", "/beheer/login/", "/nope-404/"]


def header_lines(response):
    return [f"{k.lower()}: {v}" for k, v in sorted(response.headers.items()) if k.lower() != "date"]


def cmd_headers(args):
    home = Session().get("/")[1].decode("utf-8", "replace")
    extra = [
        m.group(1)
        for m in (re.search(r'href="(/static/css/[^"]+\.css)"', home), re.search(r'src="(/media/[^"]+)"', home))
        if m
    ]
    captured = {}
    for path in [*HEADER_URLS, *extra]:
        for label, accept in (("plain", "identity"), ("gzip", "gzip")):
            request = urllib.request.Request(BASE + path, headers={"Accept-Encoding": accept, **HOST})
            try:
                response = urllib.request.urlopen(request, timeout=30)
            except urllib.error.HTTPError as error:
                response = error
            captured[f"{label} {path}"] = [f"status: {response.code}", *header_lines(response)]
    # nginx's own 413 page: a body over the 128 KiB cap on /contact/
    try:
        urllib.request.urlopen(
            urllib.request.Request(BASE + "/contact/", data=b"x" * 200_000, headers=HOST, method="POST"), timeout=30
        )
    except urllib.error.HTTPError as error:
        captured["plain POST /contact/ oversized"] = [f"status: {error.code}", *header_lines(error)]
    Path(args.out).write_text(json.dumps(captured, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{len(captured)} header sets written to {args.out}")


ORACLE_SCRIPT = r"""
import json, re
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo
from django.test import Client

FROZEN = datetime(2026, 12, 16, 13, 0, tzinfo=ZoneInfo("Europe/Brussels"))
URLS = %s
NORMALISE = [
    (re.compile(r'(name="csrfmiddlewaretoken" value=")[^"]+'), r"\1X"),
    (re.compile(r'(name="form_token" value=")[^"]+'), r"\1X"),
    (re.compile(r'(nonce=)[^"&]+'), r"\1X"),
    (re.compile(r'(name="nonce" value=")[^"]+'), r"\1X"),
]
pages = {}
with mock.patch("training.clock.now", return_value=FROZEN):
    client = Client(HTTP_HOST="localhost")
    for url in URLS:
        html = client.get(url).content.decode("utf-8")
        for pattern, replacement in NORMALISE:
            html = pattern.sub(replacement, html)
        pages[url] = html
print("ORACLE" + json.dumps(pages))
"""


def cmd_oracle(args):
    pages = marked(in_container(CMS, ORACLE_SCRIPT % json.dumps([*PUBLIC_PAGES, *CALENDAR_VIEWS[1:]])), "ORACLE")
    Path(args.out).write_text(json.dumps(pages, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{len(pages)} pages written to {args.out}:", {url: len(html) for url, html in pages.items()})


QUERIES_SCRIPT = r"""
import json, os, statistics, time
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice

PUBLIC = %s
ADMIN = %s
User = get_user_model()
admin = User.objects.get(email__iexact=os.environ["INITIAL_ADMIN_EMAIL"])
User.objects.filter(pk=admin.pk).update(must_change_password=False)
device = TOTPDevice.objects.filter(user=admin, confirmed=True).first() or TOTPDevice.objects.create(
    user=admin, name="m8", confirmed=True
)
anonymous = Client(HTTP_HOST="localhost")
signed_in = Client(HTTP_HOST="localhost")
signed_in.force_login(admin)
session = signed_in.session
session[DEVICE_ID_SESSION_KEY] = device.persistent_id
session.save()

def measure(client, url):
    client.get(url)  # warm: caches, renditions
    counts, times, sql = [], [], []
    for _ in range(3):
        with CaptureQueriesContext(connection) as queries:
            started = time.perf_counter()
            response = client.get(url)
            times.append(time.perf_counter() - started)
        counts.append(len(queries))
        sql.append(sum(float(q["time"]) for q in queries.captured_queries) * 1000)
    return [response.status_code, statistics.median(counts), round(statistics.median(sql), 1), round(statistics.median(times) * 1000, 1)]

result = {url: measure(anonymous, url) for url in PUBLIC}
result.update({url: measure(signed_in, url) for url in ADMIN})
print("QUERIES" + json.dumps(result))
"""


def cmd_queries(args):
    public = [*PUBLIC_PAGES, *CALENDAR_VIEWS[1:]]
    data = marked(in_container(CMS, QUERIES_SCRIPT % (json.dumps(public), json.dumps(LISTS))), "QUERIES")
    print(f"{'url':55} status queries sql_ms total_ms")
    for url, (status, count, sql_ms, total_ms) in data.items():
        print(f"{url:55} {status:>6} {count:>7.0f} {sql_ms:>6} {total_ms:>8}")


def cmd_health(args):
    name = PREFIX + args.service
    run("docker", "restart", "-t", "10", name)
    started = time.perf_counter()
    while time.perf_counter() - started < 240:
        if args.service == "cms":
            # Docker's own health state moves in steps of its check interval: poll the endpoint itself
            try:
                if Session().get("/healthz")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.1)
            continue
        _, out, _ = run("docker", "inspect", "-f", "{{.State.Health.Status}}", name)
        if out.strip() == "healthy":
            break
        time.sleep(0.5)
    print(f"{args.service}: healthy after {time.perf_counter() - started:.1f} s (restart included)")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("stats").add_argument("--seconds", type=int, default=60)
    burst = sub.add_parser("burst")
    burst.add_argument("--requests", type=int, default=600)
    burst.add_argument("--concurrency", type=int, default=8)
    sub.add_parser("admin").add_argument("--repeat", type=int, default=1)
    for name in ("upload", "jobs", "archive", "transfer", "queries"):
        sub.add_parser(name)
    for name in ("headers", "oracle"):
        sub.add_parser(name).add_argument("--out", required=True)
    sub.add_parser("health").add_argument("service", choices=["cms", "web", "jobs"])
    args = parser.parse_args()
    globals()[f"cmd_{args.command}"](args)


if __name__ == "__main__":
    main()
