"""Las reglas de integridad viven en la base de datos, no solo en el código.

Estos tests comprueban que PostgreSQL rechaza los datos inválidos aunque
algún día el pipeline tenga un bug.
"""

import pytest
from sqlalchemy import text

from tests.conftest import expect_violation


@pytest.fixture
def base(conn):
    """Datos mínimos: 2 tiendas, 1 publicación, 1 ejecución, 2 páginas, 1 usuario."""
    conn.execute(text("""
        INSERT INTO core.stores (domain, name) VALUES ('falabella.com', 'Falabella'), ('paris.cl', 'Paris');
        INSERT INTO core.listings (store_id, url, url_normalized, external_id)
            SELECT id, 'https://falabella.com/p/1?utm=x', 'falabella.com/p/1', 'SKU1'
            FROM core.stores WHERE domain = 'falabella.com';
        INSERT INTO ops.ingestion_runs (trigger) VALUES ('manual');
        INSERT INTO raw.page_fetches (ingestion_run_id, listing_id, requested_url, http_status)
            SELECT r.id, l.id, l.url, 200
            FROM ops.ingestion_runs r, core.listings l, generate_series(1, 2);
        INSERT INTO core.users (email) VALUES ('ana@correo.cl');
    """))
    ids = conn.execute(text("""
        SELECT
            (SELECT id FROM core.stores WHERE domain = 'falabella.com') AS falabella,
            (SELECT id FROM core.stores WHERE domain = 'paris.cl')      AS paris,
            (SELECT id FROM core.listings LIMIT 1)                       AS listing,
            (SELECT min(id) FROM raw.page_fetches)                       AS fetch1,
            (SELECT max(id) FROM raw.page_fetches)                       AS fetch2,
            (SELECT id FROM core.users LIMIT 1)                          AS user_id
    """)).mappings().one()
    return dict(ids)


# ── Tiendas ────────────────────────────────────────────────────────────

def test_store_domain_must_be_lowercase(conn):
    expect_violation(conn, "INSERT INTO core.stores (domain, name) VALUES ('Ripley.cl', 'Ripley')",
                     "stores_domain_check")


# ── Publicaciones ─────────────────────────────────────────────────────

def test_listing_url_is_unique(conn, base):
    expect_violation(
        conn,
        f"INSERT INTO core.listings (store_id, url, url_normalized) "
        f"VALUES ({base['falabella']}, 'https://falabella.com/p/1', 'falabella.com/p/1')",
        "listings_url_normalized_key",
    )


def test_same_sku_same_store_is_rejected(conn, base):
    expect_violation(
        conn,
        f"INSERT INTO core.listings (store_id, url, url_normalized, external_id) "
        f"VALUES ({base['falabella']}, 'u', 'falabella.com/otra', 'SKU1')",
        "listings_store_sku_uq",
    )


def test_same_sku_other_store_is_allowed(conn, base):
    conn.execute(text(
        f"INSERT INTO core.listings (store_id, url, url_normalized, external_id) "
        f"VALUES ({base['paris']}, 'u', 'paris.cl/p/9', 'SKU1')"
    ))


def test_listing_interval_must_be_allowed_value(conn, base):
    expect_violation(
        conn,
        f"INSERT INTO core.listings (store_id, url, url_normalized, check_interval_hours) "
        f"VALUES ({base['falabella']}, 'u', 'falabella.com/p/2', 5)",
        "listings_check_interval_hours_check",
    )


# ── Historial de precios ──────────────────────────────────────────────

def _price_sql(base, fetch_key="fetch1", price="19990", list_price="NULL"):
    return (
        "INSERT INTO core.price_history "
        "(listing_id, page_fetch_id, observed_at, price, list_price, currency, parser) "
        f"VALUES ({base['listing']}, {base[fetch_key]}, now(), {price}, {list_price}, 'CLP', 'jsonld')"
    )


def test_one_price_per_fetch(conn, base):
    conn.execute(text(_price_sql(base)))
    expect_violation(conn, _price_sql(base), "price_history_page_fetch_id_key")


def test_price_must_be_positive(conn, base):
    expect_violation(conn, _price_sql(base, "fetch2", price="0"), "price_history_price_check")


def test_list_price_cannot_be_lower_than_price(conn, base):
    expect_violation(conn, _price_sql(base, "fetch2", price="19990", list_price="9990"),
                     "price_history_list_price_valid")


# ── Usuarios y alertas ────────────────────────────────────────────────

@pytest.mark.parametrize("email", ["Ana@correo.cl", "sin-arroba", "a@b", "a b@c.cl"])
def test_invalid_emails_are_rejected(conn, email):
    expect_violation(conn, f"INSERT INTO core.users (email) VALUES ('{email}')", "users_email_check")


def test_user_cannot_follow_same_listing_twice(conn, base):
    sql = f"INSERT INTO core.price_alerts (user_id, listing_id) VALUES ({base['user_id']}, {base['listing']})"
    conn.execute(text(sql))
    expect_violation(conn, sql, "price_alerts_user_listing_uq")


def test_target_rule_requires_target_price(conn, base):
    expect_violation(
        conn,
        f"INSERT INTO core.price_alerts (user_id, listing_id, rule) "
        f"VALUES ({base['user_id']}, {base['listing']}, 'below_target')",
        "price_alerts_target_needed",
    )


def test_alert_points_to_listing_or_product_not_both(conn, base):
    product_id = conn.execute(
        text("INSERT INTO core.products (canonical_name) VALUES ('Polerón X') RETURNING id")
    ).scalar_one()
    expect_violation(
        conn,
        f"INSERT INTO core.price_alerts (user_id, listing_id, product_id) "
        f"VALUES ({base['user_id']}, {base['listing']}, {product_id})",
        "price_alerts_one_target",
    )


def test_same_alert_is_not_sent_twice(conn, base):
    conn.execute(text(_price_sql(base)))
    conn.execute(text(
        f"INSERT INTO core.price_alerts (user_id, listing_id) VALUES ({base['user_id']}, {base['listing']})"
    ))
    sql = (
        "INSERT INTO ops.alert_events (alert_id, price_history_id, status) "
        "SELECT a.id, p.id, 'sent' FROM core.price_alerts a, core.price_history p"
    )
    conn.execute(text(sql))
    expect_violation(conn, sql, "alert_events_unique")
