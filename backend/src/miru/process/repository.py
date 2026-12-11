"""SQL de la etapa de transformación y carga (raw → core)."""

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Connection, text

from miru.parse.extract import Extracted
from miru.quality.checks import CheckResult

# ── Qué procesar ───────────────────────────────────────────────────────

PENDING_FETCH_IDS = text("""
    SELECT id
    FROM raw.page_fetches
    WHERE parse_status = 'pending'
      AND (CAST(:run_id AS bigint) IS NULL OR ingestion_run_id = CAST(:run_id AS bigint))
    ORDER BY id
    LIMIT :limit
""")

# Para reprocesar: todo lo que tiene HTML vuelve a "pending"
RESET_FOR_REPROCESS = text("""
    UPDATE raw.page_fetches
    SET parse_status = 'pending'
    WHERE body_gzip IS NOT NULL AND parse_status <> 'pending'
""")

# Toma una página para procesarla. SKIP LOCKED: si otro proceso ya la tiene, se salta.
LOCK_FETCH = text("""
    SELECT f.id, f.listing_id, f.requested_url, f.final_url, f.fetched_at,
           f.content_type, f.body_gzip, l.currency AS listing_currency, s.domain
    FROM raw.page_fetches f
    JOIN core.listings l ON l.id = f.listing_id
    JOIN core.stores s ON s.id = l.store_id
    WHERE f.id = :id AND f.parse_status = 'pending'
    FOR UPDATE OF f SKIP LOCKED
""")


def pending_fetch_ids(conn: Connection, *, run_id: int | None, limit: int) -> list[int]:
    return list(conn.execute(PENDING_FETCH_IDS, {"run_id": run_id, "limit": limit}).scalars())


def reset_for_reprocess(conn: Connection) -> int:
    return conn.execute(RESET_FOR_REPROCESS).rowcount


# ── Precio anterior ────────────────────────────────────────────────────

LAST_OBSERVATION = text("""
    SELECT id, price, is_suspicious
    FROM core.price_history
    WHERE listing_id = :listing_id AND observed_at < :observed_at
    ORDER BY observed_at DESC
    LIMIT 1
""")

LAST_TRUSTED_PRICE = text("""
    SELECT price
    FROM core.price_history
    WHERE listing_id = :listing_id AND observed_at < :observed_at AND NOT is_suspicious
    ORDER BY observed_at DESC
    LIMIT 1
""")

CONFIRM_OBSERVATION = text("UPDATE core.price_history SET is_suspicious = false WHERE id = :id")


@dataclass(frozen=True)
class Observation:
    id: int
    price: Decimal
    is_suspicious: bool


def last_observation(conn: Connection, listing_id: int, before: datetime) -> Observation | None:
    row = conn.execute(LAST_OBSERVATION, {"listing_id": listing_id, "observed_at": before}).first()
    return Observation(*row) if row else None


def last_trusted_price(conn: Connection, listing_id: int, before: datetime) -> Decimal | None:
    return conn.execute(
        LAST_TRUSTED_PRICE, {"listing_id": listing_id, "observed_at": before}
    ).scalar_one_or_none()


def confirm_observation(conn: Connection, observation_id: int) -> None:
    conn.execute(CONFIRM_OBSERVATION, {"id": observation_id})


# ── Calidad ────────────────────────────────────────────────────────────

DELETE_QUALITY_FOR_FETCH = text("DELETE FROM ops.quality_results WHERE page_fetch_id = :fetch_id")

INSERT_QUALITY = text("""
    INSERT INTO ops.quality_results (ingestion_run_id, page_fetch_id, check_name, severity, passed, details)
    VALUES (:run_id, :fetch_id, :name, :severity, :passed, CAST(:details AS jsonb))
""")


def replace_quality_results(
    conn: Connection, *, run_id: int, fetch_id: int, results: list[CheckResult]
) -> None:
    """Reprocesar una página reemplaza sus resultados de calidad, no los acumula."""
    conn.execute(DELETE_QUALITY_FOR_FETCH, {"fetch_id": fetch_id})
    if results:
        conn.execute(
            INSERT_QUALITY,
            [
                {"run_id": run_id, "fetch_id": fetch_id, "name": r.name, "severity": r.severity,
                 "passed": r.passed, "details": json.dumps(r.details, ensure_ascii=False)}
                for r in results
            ],
        )


# ── Carga ──────────────────────────────────────────────────────────────

# Idempotente: reprocesar la misma página actualiza su fila (page_fetch_id es UNIQUE)
UPSERT_PRICE = text("""
    INSERT INTO core.price_history (
        listing_id, page_fetch_id, observed_at, price, list_price, card_price, currency, in_stock,
        is_suspicious, parser
    ) VALUES (
        :listing_id, :fetch_id, :observed_at, :price, :list_price, :card_price, :currency, :in_stock,
        :is_suspicious, :parser
    )
    ON CONFLICT (page_fetch_id) DO UPDATE SET
        price         = EXCLUDED.price,
        list_price    = EXCLUDED.list_price,
        card_price    = EXCLUDED.card_price,
        currency      = EXCLUDED.currency,
        in_stock      = EXCLUDED.in_stock,
        is_suspicious = EXCLUDED.is_suspicious,
        parser        = EXCLUDED.parser
    RETURNING id
""")

# Si al reprocesar la página ya no pasa las validaciones, su precio se retira
DELETE_PRICE_FOR_FETCH = text("DELETE FROM core.price_history WHERE page_fetch_id = :fetch_id")

# Datos del producto. El SKU solo se guarda si no choca con otra publicación de la misma tienda.
UPDATE_LISTING_FROM_PRODUCT = text("""
    UPDATE core.listings AS l SET
        title     = COALESCE(CAST(:title AS text), l.title),
        brand     = COALESCE(CAST(:brand AS text), l.brand),
        gtin      = COALESCE(CAST(:gtin AS text), l.gtin),
        image_url = COALESCE(CAST(:image_url AS text), l.image_url),
        external_id = COALESCE(l.external_id, (
            SELECT CAST(:sku AS text)
            WHERE CAST(:sku AS text) IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM core.listings o
                  WHERE o.store_id = l.store_id AND o.external_id = CAST(:sku AS text) AND o.id <> l.id
              )
        )),
        status = CASE WHEN l.status IN ('paused', 'not_found') THEN l.status ELSE 'active' END
    WHERE l.id = :listing_id
""")

SET_LISTING_STATUS = text("""
    UPDATE core.listings SET status = :status
    WHERE id = :listing_id AND status NOT IN ('paused', 'not_found')
""")

MARK_FETCH = text("""
    UPDATE raw.page_fetches
    SET parse_status = :status, parsed_at = now(), parser_version = :version
    WHERE id = :fetch_id
""")

ADD_RUN_PARSE_COUNTS = text("""
    UPDATE ops.ingestion_runs
    SET parsed_ok = parsed_ok + :parsed_ok, rejected = rejected + :rejected
    WHERE id = :run_id
""")


def upsert_price(
    conn: Connection,
    *,
    listing_id: int,
    fetch_id: int,
    observed_at: datetime,
    price: Decimal,
    list_price: Decimal | None,
    card_price: Decimal | None,
    currency: str,
    in_stock: bool | None,
    is_suspicious: bool,
    parser: str,
) -> int:
    return conn.execute(
        UPSERT_PRICE,
        {"listing_id": listing_id, "fetch_id": fetch_id, "observed_at": observed_at, "price": price,
         "list_price": list_price, "card_price": card_price, "currency": currency, "in_stock": in_stock,
         "is_suspicious": is_suspicious, "parser": parser},
    ).scalar_one()


def delete_price_for_fetch(conn: Connection, fetch_id: int) -> None:
    conn.execute(DELETE_PRICE_FOR_FETCH, {"fetch_id": fetch_id})


def update_listing_from_product(conn: Connection, listing_id: int, product: Extracted) -> None:
    conn.execute(
        UPDATE_LISTING_FROM_PRODUCT,
        {"listing_id": listing_id, "title": product.title, "brand": product.brand, "gtin": product.gtin,
         "image_url": product.image_url, "sku": product.sku},
    )


def set_listing_status(conn: Connection, listing_id: int, status: str) -> None:
    conn.execute(SET_LISTING_STATUS, {"listing_id": listing_id, "status": status})


def mark_fetch(conn: Connection, fetch_id: int, *, status: str, version: str) -> None:
    conn.execute(MARK_FETCH, {"fetch_id": fetch_id, "status": status, "version": version})


def add_run_parse_counts(conn: Connection, run_id: int, *, parsed_ok: int, rejected: int) -> None:
    conn.execute(ADD_RUN_PARSE_COUNTS, {"run_id": run_id, "parsed_ok": parsed_ok, "rejected": rejected})


# ── Consultas para la CLI ──────────────────────────────────────────────

LATEST_PRICES = text("""
    SELECT DISTINCT ON (l.id)
           l.id, s.domain, l.status, coalesce(l.title, l.url) AS title,
           p.price, p.list_price, p.card_price, p.currency, p.in_stock, p.is_suspicious, p.observed_at,
           (SELECT count(*) FROM core.price_history h WHERE h.listing_id = l.id) AS observations
    FROM core.listings l
    JOIN core.stores s ON s.id = l.store_id
    LEFT JOIN core.price_history p ON p.listing_id = l.id
    ORDER BY l.id, p.observed_at DESC NULLS LAST
""")

FAILED_CHECKS = text("""
    SELECT q.check_name, q.severity, count(*) AS times, max(q.checked_at) AS last_seen,
           (array_agg(s.domain ORDER BY q.checked_at DESC))[1] AS last_store
    FROM ops.quality_results q
    JOIN raw.page_fetches f ON f.id = q.page_fetch_id
    JOIN core.listings l ON l.id = f.listing_id
    JOIN core.stores s ON s.id = l.store_id
    WHERE NOT q.passed
    GROUP BY q.check_name, q.severity
    ORDER BY times DESC
""")
