"""Query counts of the public pages on a large dataset (M8, R62).

The ceilings are the counts measured on five years of data (see `large_dataset.py`): a page that starts to issue one
query per row (an N+1) would grow with the data and fail here. Wall-clock time is never asserted.
"""

from datetime import datetime

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from core import seed
from core.tests.large_dataset import build_large_dataset
from core.tests.test_admin import verify
from training import clock
from training.constants import UTC

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # Wednesday 16/12/2026, 13:00 in Brussels

CEILINGS = {
    "/": 19,
    "/training/": 18,
    "/kalender/": 17,
    "/over-ons/": 11,
    "/contact/": 8,
    "/kalender/?maanden=12": 17,
    "/kalender/2026/12/": 17,
}

# Admin list screens for an administrator and an editor (the higher of the two); the closure and one-off lists once
# issued a query per row for "Voor wie?".
ADMIN_CEILINGS = {
    "/beheer/": 33,
    "/beheer/snippets/training/trainingslot/": 17,
    "/beheer/snippets/training/closureperiod/": 18,
    "/beheer/snippets/training/sessionoverride/": 18,
    "/beheer/snippets/club_calendar/calendarevent/": 18,
    "/beheer/snippets/core/trainer/": 17,
    "/beheer/snippets/training/faqitem/": 17,
    "/beheer/snippets/training/traininggroup/": 17,
    "/beheer/berichten/": 17,
    "/beheer/images/": 21,
    "/beheer/account/": 23,
    "/beheer/handleiding/": 15,
}


@pytest.fixture
def large(home, settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path
    monkeypatch.setattr(clock, "now", lambda: NOW)
    seed.seed_sample_content()  # the real photos, cards, links and trainers, as on the live site
    build_large_dataset()


@pytest.mark.parametrize("url", CEILINGS)
def test_a_public_page_stays_within_its_query_ceiling_on_a_large_dataset(client, large, url):
    client.get(url)  # warm the caches the pages share
    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)
    assert response.status_code == 200
    assert len(queries) <= CEILINGS[url], [q["sql"][:120] for q in queries.captured_queries]


@pytest.mark.parametrize("who", ["administrator", "editor"])
@pytest.mark.parametrize("url", ADMIN_CEILINGS)
def test_an_admin_list_stays_within_its_query_ceiling_on_a_large_dataset(large, admin_user, editor_user, who, url):
    client = Client()
    if who == "administrator":
        verify(client, admin_user)
    else:
        client.force_login(editor_user)
    client.get(url)
    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)
    assert response.status_code == 200
    assert len(queries) <= ADMIN_CEILINGS[url], [q["sql"][:120] for q in queries.captured_queries]
