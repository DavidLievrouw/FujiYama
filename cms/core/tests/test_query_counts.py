"""Query counts of the public pages on a large dataset (M8, R62).

The ceilings are the counts measured on five years of data (see `large_dataset.py`): a page that starts to issue one
query per row (an N+1) would grow with the data and fail here. Wall-clock time is never asserted.
"""

from datetime import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core import seed
from core.tests.large_dataset import build_large_dataset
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
