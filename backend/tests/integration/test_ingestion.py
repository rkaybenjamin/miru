"""Ingesta de punta a punta: PostgreSQL real + servidor HTTP local."""

import gzip
from datetime import timedelta

import pytest
from sqlalchemy import text

from miru.ingest import repository as repo
from miru.ingest.fetcher import Fetcher
from miru.ingest.runner import run_ingestion
from miru.urls import parse_product_url
from tests.support.http_server import PRODUCT_HTML, serve


@pytest.fixture(scope="module")
def base_url():
    with serve() as url:
        yield url


@pytest.fixture
def fetcher():
    return Fetcher(user_agent="miru-tests", timeout_seconds=1.0, per_domain_delay_seconds=0)


def add(conn, url, *, email="ana@correo.cl", interval=6):
    clean, normalized, domain = parse_product_url(url, allow_private=True)
    return repo.add_link(
        conn, url=clean, url_normalized=normalized, domain=domain, store_name="Local",
        email=email, interval_hours=interval, rule="any_change", target_price=None,
    )


# ── Alta de links ──────────────────────────────────────────────────────

def test_same_link_from_two_users_is_one_listing(db, base_url):
    with db.begin() as conn:
        first = add(conn, f"{base_url}/ok?utm_source=ig", email="ana@correo.cl", interval=12)
        second = add(conn, f"{base_url}/ok", email="beto@correo.cl", interval=3)

    assert first.created and not second.created
    assert first.listing_id == second.listing_id
    assert first.alert_id != second.alert_id

    with db.connect() as conn:
        interval = conn.execute(
            text("SELECT check_interval_hours FROM core.listings WHERE id = :id"), {"id": first.listing_id}
        ).scalar_one()
        alerts = conn.execute(text("SELECT count(*) FROM core.price_alerts")).scalar_one()
    assert interval == 3   # se usa el intervalo más corto
    assert alerts == 2


def test_adding_same_link_twice_updates_alert(db, base_url):
    with db.begin() as conn:
        a = add(conn, f"{base_url}/ok")
        b = add(conn, f"{base_url}/ok")
    assert a.alert_id == b.alert_id


# ── Ejecución ──────────────────────────────────────────────────────────

def test_run_stores_pages_in_raw_and_reschedules(db, base_url, fetcher):
    with db.begin() as conn:
        ok = add(conn, f"{base_url}/ok").listing_id
        gone = add(conn, f"{base_url}/404").listing_id
        broken = add(conn, f"{base_url}/500").listing_id

    summary = run_ingestion(db, fetcher)

    assert summary.status == "partial"
    assert (summary.due, summary.fetched_ok, summary.fetched_failed) == (3, 1, 2)
    assert (summary.parsed_ok, summary.rejected) == (1, 0)

    with db.connect() as conn:
        fetches = {
            r.listing_id: r
            for r in conn.execute(text(
                "SELECT listing_id, http_status, parse_status, body_gzip, content_sha256, error "
                "FROM raw.page_fetches"
            ))
        }
        listings = {
            r.id: r
            for r in conn.execute(text(
                "SELECT id, status, consecutive_failures, last_checked_at, last_success_at, next_check_at "
                "FROM core.listings"
            ))
        }
        run = conn.execute(text("SELECT * FROM ops.ingestion_runs")).one()

    # Capa raw: la página buena se guarda comprimida (y en la misma ejecución se procesa)
    assert fetches[ok].http_status == 200
    assert fetches[ok].parse_status == "parsed"
    assert gzip.decompress(bytes(fetches[ok].body_gzip)) == PRODUCT_HTML
    assert len(fetches[ok].content_sha256) == 64
    # Las fallidas quedan registradas pero sin cuerpo
    assert fetches[gone].http_status == 404 and fetches[gone].body_gzip is None
    assert fetches[broken].parse_status == "skipped"

    # Programación de la próxima revisión
    assert listings[ok].status == "active"
    assert listings[ok].next_check_at - listings[ok].last_checked_at == timedelta(hours=6)
    assert listings[ok].last_success_at == listings[ok].last_checked_at
    assert listings[gone].status == "not_found"
    assert listings[broken].status == "error"
    assert listings[broken].consecutive_failures == 1
    assert listings[broken].next_check_at - listings[broken].last_checked_at == timedelta(minutes=15)
    assert listings[broken].last_success_at is None

    # Registro de la ejecución
    assert (run.status, run.listings_due, run.fetched_ok, run.fetched_failed) == ("partial", 3, 1, 2)
    assert run.finished_at is not None


def test_second_run_finds_nothing_due(db, base_url, fetcher):
    with db.begin() as conn:
        add(conn, f"{base_url}/ok")
        add(conn, f"{base_url}/500")
    run_ingestion(db, fetcher)
    second = run_ingestion(db, fetcher)
    assert second.due == 0
    assert second.status == "success"


def test_concurrent_claims_never_take_the_same_listing(db, base_url):
    with db.begin() as conn:
        for i in range(4):
            add(conn, f"{base_url}/ok?item={i}")

    with db.connect() as c1, db.connect() as c2:
        t1 = c1.begin()
        first = repo.claim_due(c1, limit=10, lease_minutes=15)
        t2 = c2.begin()
        second = repo.claim_due(c2, limit=10, lease_minutes=15)  # filas bloqueadas → las salta
        t1.commit()
        t2.commit()

    assert len(first) == 4
    assert second == []
