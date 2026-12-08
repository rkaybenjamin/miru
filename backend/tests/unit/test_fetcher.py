import time

import pytest

from miru.ingest.fetcher import Fetcher
from tests.support.http_server import PRODUCT_HTML, serve


@pytest.fixture(scope="module")
def base_url():
    with serve() as url:
        yield url


@pytest.fixture
def fetcher():
    return Fetcher(
        user_agent="miru-tests", timeout_seconds=1.0, max_bytes=100_000, per_domain_delay_seconds=0
    )


def test_ok(fetcher, base_url):
    r = fetcher.fetch(f"{base_url}/ok", "local")
    assert r.ok
    assert r.http_status == 200
    assert r.body == PRODUCT_HTML
    assert r.content_type.startswith("text/html")
    assert r.elapsed_ms >= 0


def test_gzip_is_decompressed(fetcher, base_url):
    r = fetcher.fetch(f"{base_url}/gzip", "local")
    assert r.ok and r.body == PRODUCT_HTML


def test_redirect_is_followed(fetcher, base_url):
    r = fetcher.fetch(f"{base_url}/redirect", "local")
    assert r.ok
    assert r.final_url.endswith("/ok")


@pytest.mark.parametrize("code", [404, 403, 500])
def test_http_errors_are_results_not_exceptions(fetcher, base_url, code):
    r = fetcher.fetch(f"{base_url}/{code}", "local")
    assert not r.ok
    assert r.http_status == code
    assert r.error is None


def test_timeout(fetcher, base_url):
    r = fetcher.fetch(f"{base_url}/slow", "local")
    assert not r.ok
    assert r.http_status is None
    assert "Timeout" in r.error


def test_size_limit(fetcher, base_url):
    r = fetcher.fetch(f"{base_url}/big", "local")
    assert not r.ok
    assert r.body is None
    assert "límite" in r.error


def test_connection_refused():
    f = Fetcher(user_agent="miru-tests", timeout_seconds=1.0, per_domain_delay_seconds=0)
    r = f.fetch("http://127.0.0.1:9/nada", "local")  # puerto 9: nada escucha
    assert not r.ok
    assert r.http_status is None
    assert r.error


def test_same_domain_waits_between_requests(base_url):
    f = Fetcher(user_agent="miru-tests", timeout_seconds=1.0, per_domain_delay_seconds=0.3)
    start = time.monotonic()
    f.fetch(f"{base_url}/ok", "tienda-a")
    f.fetch(f"{base_url}/ok", "tienda-a")
    assert time.monotonic() - start >= 0.3


def test_different_domains_do_not_wait(base_url):
    f = Fetcher(user_agent="miru-tests", timeout_seconds=1.0, per_domain_delay_seconds=0.5)
    start = time.monotonic()
    f.fetch(f"{base_url}/ok", "tienda-a")
    f.fetch(f"{base_url}/ok", "tienda-b")
    assert time.monotonic() - start < 0.5
