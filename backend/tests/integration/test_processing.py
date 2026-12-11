"""Transformación y carga con PostgreSQL real y las páginas de tests/fixtures/pages."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from miru.ingest import repository as ingest_repo
from miru.ingest.fetcher import Fetcher, FetchResult
from miru.ingest.policy import ListingUpdate
from miru.ingest.runner import run_ingestion
from miru.process import repository as process_repo
from miru.process.processor import process_pending
from miru.urls import parse_product_url
from tests.support.http_server import serve

PAGES = Path(__file__).resolve().parent.parent / "fixtures" / "pages"
T0 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def fixture_page(name: str) -> bytes:
    return (PAGES / name).read_bytes()


def product_page(price: str) -> bytes:
    return (
        '<html><head><script type="application/ld+json">'
        f'{{"@type":"Product","name":"Polerón gris","offers":{{"price":"{price}","priceCurrency":"CLP"}}}}'
        "</script></head><body></body></html>"
    ).encode()


def store_page(engine, url: str, body: bytes, fetched_at: datetime, final_url: str | None = None):
    """Simula una descarga ya hecha: deja la página en raw como 'pending'."""
    clean, normalized, domain = parse_product_url(url, allow_private=True)
    with engine.begin() as conn:
        added = ingest_repo.add_link(
            conn, url=clean, url_normalized=normalized, domain=domain, store_name="Tienda",
            email="ana@correo.cl", interval_hours=6, rule="any_change", target_price=None,
        )
        run_id = ingest_repo.create_run(conn, "manual")
        result = FetchResult(
            requested_url=clean, final_url=final_url or clean, http_status=200, elapsed_ms=10,
            content_type="text/html; charset=utf-8", body=body, error=None,
        )
        fetch_id = ingest_repo.save_fetch(
            conn, run_id=run_id, listing_id=added.listing_id, result=result, fetched_at=fetched_at,
            update=ListingUpdate("active", fetched_at + timedelta(hours=6), 0, True),
        )
    return added.listing_id, run_id, fetch_id


def one(engine, sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).one()


def scalar(engine, sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


# ── Páginas reales ─────────────────────────────────────────────────────

def test_ripley_page_loads_price_and_product_data(db):
    listing, run_id, fetch = store_page(
        db, "https://simple.ripley.cl/airpods-4", fixture_page("simple.ripley.cl.html"), T0
    )

    summary = process_pending(db, run_id=run_id, only_this_run=True)

    assert (summary.parsed_ok, summary.rejected, summary.failed) == (1, 0, 0)
    price = one(db, "SELECT * FROM core.price_history WHERE page_fetch_id = :f", f=fetch)
    assert price.price == Decimal("129990")          # internet
    assert price.list_price == Decimal("189990")     # normal
    assert price.card_price == Decimal("119990")     # con Tarjeta Ripley
    assert price.currency == "CLP"
    assert price.in_stock is True
    assert price.parser == "jsonld+ripley"
    assert price.observed_at == T0

    row = one(db, "SELECT * FROM core.listings WHERE id = :id", id=listing)
    assert row.title == "AUDIFONOS INALAMBRICOS APPLE AIRPODS 4 - BLANCO"
    assert row.brand == "APPLE"
    assert row.external_id == "23453542"
    assert row.status == "active"

    f = one(db, "SELECT parse_status, parser_version, parsed_at FROM raw.page_fetches WHERE id = :i", i=fetch)
    assert f.parse_status == "parsed" and f.parser_version and f.parsed_at

    assert scalar(db, "SELECT count(*) FROM ops.quality_results WHERE page_fetch_id = :f AND NOT passed "
                      "AND severity = 'error'", f=fetch) == 0
    assert scalar(db, "SELECT parsed_ok FROM ops.ingestion_runs WHERE id = :id", id=run_id) == 1


def test_mercadolibre_login_wall_blocks_the_listing(db):
    listing, run_id, fetch = store_page(
        db, "https://www.mercadolibre.cl/p/MLC1031455940", fixture_page("mercadolibre.cl.html"), T0
    )

    summary = process_pending(db, run_id=run_id, only_this_run=True)

    assert (summary.parsed_ok, summary.rejected) == (0, 1)
    assert scalar(db, "SELECT count(*) FROM core.price_history") == 0
    assert scalar(db, "SELECT status FROM core.listings WHERE id = :id", id=listing) == "blocked"
    assert scalar(db, "SELECT parse_status FROM raw.page_fetches WHERE id = :id", id=fetch) == "rejected"
    failed = scalar(
        db, "SELECT check_name FROM ops.quality_results WHERE page_fetch_id = :f AND NOT passed", f=fetch
    )
    assert failed == "not_blocked_page"


def test_page_without_price_marks_listing_error(db):
    listing, run_id, _ = store_page(db, "https://t.cl/home", b"<html><body>Hola</body></html>", T0)
    process_pending(db, run_id=run_id, only_this_run=True)
    assert scalar(db, "SELECT status FROM core.listings WHERE id = :id", id=listing) == "error"


# ── Reproceso ──────────────────────────────────────────────────────────

def test_reprocessing_does_not_duplicate_prices_or_quality_results(db):
    _, run_id, fetch = store_page(db, "https://t.cl/a", product_page("19990"), T0)
    process_pending(db, run_id=run_id, only_this_run=True)
    first_id = scalar(db, "SELECT id FROM core.price_history WHERE page_fetch_id = :f", f=fetch)
    checks = scalar(db, "SELECT count(*) FROM ops.quality_results WHERE page_fetch_id = :f", f=fetch)

    with db.begin() as conn:
        assert process_repo.reset_for_reprocess(conn) == 1
    process_pending(db, run_id=run_id, only_this_run=False)

    assert scalar(db, "SELECT count(*) FROM core.price_history") == 1
    assert scalar(db, "SELECT id FROM core.price_history WHERE page_fetch_id = :f", f=fetch) == first_id
    assert scalar(db, "SELECT count(*) FROM ops.quality_results WHERE page_fetch_id = :f", f=fetch) == checks


# ── Precios sospechosos ────────────────────────────────────────────────

def test_big_drop_is_suspicious_until_confirmed_by_next_reading(db):
    url = "https://t.cl/poleron"
    _, r1, _ = store_page(db, url, product_page("19990"), T0)
    _, r2, f2 = store_page(db, url, product_page("1990"), T0 + timedelta(hours=6))
    _, r3, f3 = store_page(db, url, product_page("1990"), T0 + timedelta(hours=12))

    for run_id in (r1, r2, r3):
        process_pending(db, run_id=run_id, only_this_run=True)

    with db.connect() as conn:
        rows = conn.execute(text("SELECT page_fetch_id, is_suspicious FROM core.price_history")).all()
    sus = {r.page_fetch_id: r.is_suspicious for r in rows}
    # La segunda lectura (-90 %) quedó sospechosa; la tercera repitió el precio y la confirmó
    assert sus[f2] is False
    assert sus[f3] is False
    assert len(sus) == 3


def test_big_drop_alone_stays_suspicious(db):
    url = "https://t.cl/zapatilla"
    _, r1, _ = store_page(db, url, product_page("49990"), T0)
    _, r2, f2 = store_page(db, url, product_page("990"), T0 + timedelta(hours=6))
    process_pending(db, run_id=r1, only_this_run=True)
    process_pending(db, run_id=r2, only_this_run=True)
    assert scalar(db, "SELECT is_suspicious FROM core.price_history WHERE page_fetch_id = :f", f=f2) is True


# ── De punta a punta ───────────────────────────────────────────────────

def test_run_downloads_and_loads_price(db):
    with serve() as base_url:
        clean, normalized, domain = parse_product_url(f"{base_url}/ok", allow_private=True)
        with db.begin() as conn:
            ingest_repo.add_link(
                conn, url=clean, url_normalized=normalized, domain=domain, store_name="Local",
                email="ana@correo.cl", interval_hours=6, rule="any_change", target_price=None,
            )
        fetcher = Fetcher(user_agent="miru-tests", timeout_seconds=1.0, per_domain_delay_seconds=0)
        summary = run_ingestion(db, fetcher)

    assert (summary.status, summary.parsed_ok, summary.rejected) == ("success", 1, 0)
    assert scalar(db, "SELECT price FROM core.price_history") == Decimal("19990")
