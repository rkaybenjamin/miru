"""Comparación entre tiendas e historial, a través de la API."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

from miru.match.matcher import accept_candidate, match_pending
from tests.api.conftest import register
from tests.integration.test_matching import listing_with_price


def follow_listing(db, email, listing_id):
    with db.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO core.price_alerts (user_id, listing_id) "
                "SELECT id, :l FROM core.users WHERE email = :e"
            ),
            {"l": listing_id, "e": email},
        )


def airpods(db):
    ripley = listing_with_price(
        db,
        "simple.ripley.cl",
        "AUDIFONOS INALAMBRICOS APPLE AIRPODS 4 - BLANCO",
        "APPLE",
        129990,
        card=119990,
    )
    falabella = listing_with_price(
        db, "falabella.com", "AUDÍFONOS INALÁMBRICOS APPLE AIRPODS 4 COLOR BLANCO NUEVOS", "APPLE", 170990
    )
    paris = listing_with_price(db, "paris.cl", "Apple AirPods 4", "Apple", 132990, card=127990)
    match_pending(db)
    with db.connect() as conn:
        candidate = conn.execute(
            text("SELECT id FROM core.match_candidates WHERE status = 'pending'")
        ).scalar_one()
        product = conn.execute(
            text("SELECT product_id FROM core.listings WHERE id = :id"), {"id": ripley}
        ).scalar_one()
    accept_candidate(db, candidate)
    return product, ripley, falabella, paris


def test_compare_stores(client, db):
    register(client)
    product, ripley, falabella, paris = airpods(db)
    follow_listing(db, "ana@correo.cl", falabella)

    r = client.get(f"/products/{product}")

    assert r.status_code == 200
    body = r.json()
    assert [(o["store"], Decimal(o["now"]["price"]), o["position"]) for o in body["offers"]] == [
        ("simple.ripley.cl", Decimal("129990"), 1),
        ("paris.cl", Decimal("132990"), 2),
        ("falabella.com", Decimal("170990"), 3),
    ]
    assert Decimal(body["best_price"]) == Decimal("129990")
    assert Decimal(body["worst_price"]) == Decimal("170990")
    assert [o["following"] for o in body["offers"]] == [False, False, True]
    assert Decimal(body["offers"][0]["now"]["card_price"]) == Decimal("119990")


def test_my_item_knows_a_cheaper_store_exists(client, db):
    register(client)
    _, _, falabella, _ = airpods(db)
    follow_listing(db, "ana@correo.cl", falabella)

    [item] = client.get("/me/items").json()

    assert item["product"]["stores"] == 3
    assert Decimal(item["product"]["best_price"]) == Decimal("129990")
    assert item["product"]["is_best_here"] is False  # Falabella no es la más barata


def test_product_not_visible_if_i_follow_none_of_its_stores(client, db):
    register(client)
    product, *_ = airpods(db)
    assert client.get(f"/products/{product}").status_code == 404
    assert client.get(f"/products/{product}/history").status_code == 404


def test_product_history_has_one_series_per_store(client, db):
    register(client)
    product, ripley, falabella, paris = airpods(db)
    follow_listing(db, "ana@correo.cl", ripley)

    series = client.get(f"/products/{product}/history?days=30").json()

    assert sorted(s["store"] for s in series) == ["falabella.com", "paris.cl", "simple.ripley.cl"]
    assert all(len(s["points"]) == 1 for s in series)


def test_daily_stats_and_last_change(client, db):
    """Las vistas analytics: un precio por día, estadísticas y último cambio."""
    register(client)
    listing = listing_with_price(db, "t.cl", "Polerón gris", "Marca", 20000)
    follow_listing(db, "ana@correo.cl", listing)
    now = datetime.now(UTC)
    with db.begin() as conn:
        run = conn.execute(text("SELECT id FROM ops.ingestion_runs LIMIT 1")).scalar_one()
        for days_ago, price in [(3, 24000), (2, 22000), (2, 18000)]:
            fetch = conn.execute(
                text(
                    "INSERT INTO raw.page_fetches (ingestion_run_id, listing_id, requested_url) "
                    "VALUES (:r, :l, 'u') RETURNING id"
                ),
                {"r": run, "l": listing},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO core.price_history "
                    "(listing_id, page_fetch_id, observed_at, price, currency, parser) "
                    "VALUES (:l, :f, :t, :p, 'CLP', 'test')"
                ),
                {"l": listing, "f": fetch, "t": now - timedelta(days=days_ago), "p": price},
            )

    [item] = client.get("/me/items").json()

    # Días: hace 3 → 24.000 · hace 2 → mínimo del día 18.000 · hoy → 20.000
    assert Decimal(item["stats"]["min_price"]) == Decimal("18000")
    assert Decimal(item["stats"]["max_price"]) == Decimal("24000")
    assert Decimal(item["stats"]["avg_price"]) == Decimal("20667")
    assert item["stats"]["days_observed"] == 3
    # Último cambio: de 18.000 a 20.000
    assert Decimal(item["last_change"]["previous_price"]) == Decimal("18000")
    assert Decimal(item["last_change"]["change_pct"]) == Decimal("11.1")
