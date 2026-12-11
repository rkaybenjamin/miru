"""Matching entre tiendas y comparación de precios, con PostgreSQL real."""

from decimal import Decimal

import pytest
from sqlalchemy import text

from miru.match import repository as repo
from miru.match.matcher import (
    CandidateError,
    MatchSummary,
    accept_candidate,
    match_pending,
    reject_candidate,
)


def listing_with_price(db, domain, title, brand, price, *, gtin=None, card=None):
    """Crea una publicación con un precio ya cargado (como si hubiera pasado por la etapa 2)."""
    with db.begin() as conn:
        store = conn.execute(text(
            "INSERT INTO core.stores (domain, name) VALUES (:d, :d) "
            "ON CONFLICT (domain) DO UPDATE SET domain = EXCLUDED.domain RETURNING id"
        ), {"d": domain}).scalar_one()
        listing = conn.execute(text(
            "INSERT INTO core.listings (store_id, url, url_normalized, status, title, brand, gtin) "
            "VALUES (:s, :u, :u, 'active', :t, :b, :g) RETURNING id"
        ), {"s": store, "u": f"{domain}/{title}", "t": title, "b": brand, "g": gtin}).scalar_one()
        run = conn.execute(
            text("INSERT INTO ops.ingestion_runs (trigger) VALUES ('manual') RETURNING id")
        ).scalar_one()
        fetch = conn.execute(text(
            "INSERT INTO raw.page_fetches (ingestion_run_id, listing_id, requested_url) "
            "VALUES (:r, :l, 'u') RETURNING id"
        ), {"r": run, "l": listing}).scalar_one()
        conn.execute(text(
            "INSERT INTO core.price_history (listing_id, page_fetch_id, observed_at, price, card_price, "
            "currency, parser) VALUES (:l, :f, now(), :p, :c, 'CLP', 'test')"
        ), {"l": listing, "f": fetch, "p": price, "c": card})
    return listing


def product_of(db, listing_id):
    with db.connect() as conn:
        return conn.execute(
            text("SELECT product_id FROM core.listings WHERE id = :id"), {"id": listing_id}
        ).scalar_one()


def pending(db):
    with db.connect() as conn:
        return conn.execute(repo.PENDING_CANDIDATES).all()


@pytest.fixture
def airpods(db):
    ripley = listing_with_price(db, "simple.ripley.cl", "AUDIFONOS INALAMBRICOS APPLE AIRPODS 4 - BLANCO",
                                "APPLE", 129990, card=119990)
    falabella = listing_with_price(
        db, "falabella.com", "AUDÍFONOS INALÁMBRICOS APPLE AIRPODS 4 COLOR BLANCO NUEVOS", "APPLE", 170990
    )
    paris = listing_with_price(db, "paris.cl", "Apple AirPods 4", "Apple", 132990, card=127990)
    return ripley, falabella, paris


def test_airpods_in_three_stores(db, airpods):
    ripley, falabella, paris = airpods

    summary = match_pending(db)

    assert summary == MatchSummary(by_gtin=0, automatic=1, to_review=1, new_products=1)
    assert product_of(db, ripley) is not None
    assert product_of(db, falabella) == product_of(db, ripley)   # mismas palabras → automático
    assert product_of(db, paris) is None                          # nombre más corto → revisión
    [candidate] = pending(db)
    assert candidate.domain == "paris.cl"
    assert 0.6 <= float(candidate.score) < 0.85


def test_accepting_review_links_listing_and_compare_ranks_stores(db, airpods):
    ripley, _, paris = airpods
    match_pending(db)
    [candidate] = pending(db)

    accept_candidate(db, candidate.id)

    assert product_of(db, paris) == product_of(db, ripley)
    assert pending(db) == []
    with db.connect() as conn:
        rows = conn.execute(repo.COMPARE).all()
    assert [(r.domain, r.price, r.position) for r in rows] == [
        ("simple.ripley.cl", Decimal("129990.00"), 1),
        ("paris.cl", Decimal("132990.00"), 2),
        ("falabella.com", Decimal("170990.00"), 3),
    ]
    assert rows[0].stores == 3
    assert rows[0].worst_price - rows[0].best_price == Decimal("41000.00")


def test_rejecting_review_creates_its_own_product(db, airpods):
    ripley, _, paris = airpods
    match_pending(db)
    [candidate] = pending(db)

    reject_candidate(db, candidate.id)

    assert product_of(db, paris) is not None
    assert product_of(db, paris) != product_of(db, ripley)
    with pytest.raises(CandidateError):
        accept_candidate(db, candidate.id)   # ya no está pendiente


def test_gtin_wins_over_different_names(db):
    a = listing_with_price(db, "tienda-a.cl", "Perfume Rayhaan Aquatica 100 ml", "Rayhaan", 28900,
                           gtin="6297001571330")
    b = listing_with_price(db, "tienda-b.cl", "RYH AQUATICA EDP H", "Rayhaan", 31990, gtin="6297001571330")

    summary = match_pending(db)

    assert summary.by_gtin == 1
    assert product_of(db, a) == product_of(db, b)


def test_different_brands_never_match(db):
    a = listing_with_price(db, "tienda-a.cl", "Polerón Club Fleece gris", "Nike", 39990)
    b = listing_with_price(db, "tienda-b.cl", "Polerón Club Fleece gris", "Adidas", 35990)
    match_pending(db)
    assert product_of(db, a) != product_of(db, b)


def test_matching_twice_does_not_duplicate_products(db, airpods):
    match_pending(db)
    second = match_pending(db)
    assert second == MatchSummary()   # solo quedaba la de Paris, y está pendiente de revisión
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.products")).scalar_one() == 1
