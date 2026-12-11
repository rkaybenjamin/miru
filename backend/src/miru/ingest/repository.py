"""Acceso a datos de la ingesta.

SQL explícito (SQLAlchemy Core + text()): cada consulta se puede leer, copiar
a psql y explicar tal cual.
"""

import gzip
import hashlib
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text

from miru.ingest.fetcher import FetchResult
from miru.ingest.policy import ListingUpdate
from miru.parse.adapters import adapter_name_for

# ── Alta de links ──────────────────────────────────────────────────────

UPSERT_STORE = text("""
    INSERT INTO core.stores (domain, name, adapter)
    VALUES (:domain, :name, :adapter)
    ON CONFLICT (domain) DO UPDATE SET adapter = EXCLUDED.adapter
    RETURNING id
""")

# Si varias personas siguen el mismo link, se revisa con el intervalo más corto.
# Si estaba en pausa (nadie la seguía), vuelve a revisarse de inmediato.
UPSERT_LISTING = text("""
    INSERT INTO core.listings (store_id, url, url_normalized, check_interval_hours)
    VALUES (:store_id, :url, :url_normalized, :interval)
    ON CONFLICT (url_normalized) DO UPDATE SET
        check_interval_hours = LEAST(core.listings.check_interval_hours, EXCLUDED.check_interval_hours),
        status = CASE WHEN core.listings.status = 'paused' THEN 'pending' ELSE core.listings.status END,
        next_check_at = CASE WHEN core.listings.status = 'paused' THEN now()
                             ELSE core.listings.next_check_at END
    RETURNING id, (xmax = 0) AS created
""")

UPSERT_USER = text("""
    INSERT INTO core.users (email)
    VALUES (:email)
    ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email
    RETURNING id
""")

UPSERT_LISTING_ALERT = text("""
    INSERT INTO core.price_alerts (user_id, listing_id, rule, target_price)
    VALUES (:user_id, :listing_id, :rule, :target_price)
    ON CONFLICT (user_id, listing_id) WHERE listing_id IS NOT NULL DO UPDATE
        SET rule = EXCLUDED.rule, target_price = EXCLUDED.target_price, is_active = true
    RETURNING id
""")


@dataclass(frozen=True)
class AddedLink:
    listing_id: int
    alert_id: int
    created: bool


def add_link(
    conn: Connection,
    *,
    url: str,
    url_normalized: str,
    domain: str,
    store_name: str,
    email: str,
    interval_hours: int,
    rule: str,
    target_price: float | None,
) -> AddedLink:
    store_id = conn.execute(
        UPSERT_STORE, {"domain": domain, "name": store_name, "adapter": adapter_name_for(domain) or "generic"}
    ).scalar_one()
    row = conn.execute(
        UPSERT_LISTING,
        {"store_id": store_id, "url": url, "url_normalized": url_normalized, "interval": interval_hours},
    ).one()
    user_id = conn.execute(UPSERT_USER, {"email": email.strip().lower()}).scalar_one()
    alert_id = conn.execute(
        UPSERT_LISTING_ALERT,
        {"user_id": user_id, "listing_id": row.id, "rule": rule, "target_price": target_price},
    ).scalar_one()
    return AddedLink(listing_id=row.id, alert_id=alert_id, created=bool(row.created))


# ── Ejecuciones ────────────────────────────────────────────────────────

CREATE_RUN = text("INSERT INTO ops.ingestion_runs (trigger) VALUES (:trigger) RETURNING id")

SET_RUN_DUE = text("UPDATE ops.ingestion_runs SET listings_due = :due WHERE id = :id")

FINISH_RUN = text("""
    UPDATE ops.ingestion_runs
    SET status = :status, finished_at = now(),
        fetched_ok = :fetched_ok, fetched_failed = :fetched_failed, error = :error
    WHERE id = :id
""")


def create_run(conn: Connection, trigger: str) -> int:
    return conn.execute(CREATE_RUN, {"trigger": trigger}).scalar_one()


def set_run_due(conn: Connection, run_id: int, due: int) -> None:
    conn.execute(SET_RUN_DUE, {"id": run_id, "due": due})


def finish_run(
    conn: Connection, run_id: int, *, status: str, fetched_ok: int, fetched_failed: int, error: str | None
) -> None:
    conn.execute(
        FINISH_RUN,
        {"id": run_id, "status": status, "fetched_ok": fetched_ok,
         "fetched_failed": fetched_failed, "error": error},
    )


# ── Scheduler ──────────────────────────────────────────────────────────

# Reclama las publicaciones que toca revisar:
#   · FOR UPDATE SKIP LOCKED: dos ejecuciones simultáneas nunca toman la misma fila.
#   · "Lease": se corre next_check_at unos minutos hacia adelante. Si el proceso
#     muere a mitad de camino, la publicación vuelve a estar disponible al vencer.
CLAIM_DUE = text("""
    WITH due AS (
        SELECT id
        FROM core.listings
        WHERE status IN ('pending', 'active', 'error')
          AND next_check_at <= now()
        ORDER BY next_check_at
        LIMIT :limit
        FOR UPDATE SKIP LOCKED
    )
    UPDATE core.listings AS l
    SET next_check_at = now() + make_interval(mins => :lease_minutes)
    FROM due, core.stores AS s
    WHERE l.id = due.id AND s.id = l.store_id
    RETURNING l.id, l.url, s.domain, l.check_interval_hours, l.consecutive_failures
""")


# Variante para "revisar ahora": publicaciones específicas, aunque no les toque
CLAIM_IDS = text("""
    WITH chosen AS (
        SELECT id
        FROM core.listings
        WHERE id = ANY(CAST(:ids AS bigint[]))
          AND status IN ('pending', 'active', 'error')
        FOR UPDATE SKIP LOCKED
    )
    UPDATE core.listings AS l
    SET next_check_at = now() + make_interval(mins => :lease_minutes)
    FROM chosen, core.stores AS s
    WHERE l.id = chosen.id AND s.id = l.store_id
    RETURNING l.id, l.url, s.domain, l.check_interval_hours, l.consecutive_failures
""")


@dataclass(frozen=True)
class DueListing:
    id: int
    url: str
    domain: str
    check_interval_hours: int
    consecutive_failures: int


def claim_due(
    conn: Connection, *, limit: int, lease_minutes: int, listing_ids: list[int] | None = None
) -> list[DueListing]:
    if listing_ids is not None:
        rows = conn.execute(CLAIM_IDS, {"ids": listing_ids, "lease_minutes": lease_minutes}).all()
    else:
        rows = conn.execute(CLAIM_DUE, {"limit": limit, "lease_minutes": lease_minutes}).all()
    return [DueListing(*r) for r in rows]


# ── Capa raw ───────────────────────────────────────────────────────────

INSERT_FETCH = text("""
    INSERT INTO raw.page_fetches (
        ingestion_run_id, listing_id, requested_url, final_url, fetched_at, http_status,
        elapsed_ms, content_type, content_sha256, body_gzip, error, parse_status
    ) VALUES (
        :run_id, :listing_id, :requested_url, :final_url, :fetched_at, :http_status,
        :elapsed_ms, :content_type, :content_sha256, :body_gzip, :error, :parse_status
    )
    RETURNING id
""")

UPDATE_LISTING_AFTER_FETCH = text("""
    UPDATE core.listings
    SET status               = :status,
        next_check_at        = :next_check_at,
        consecutive_failures = :failures,
        last_checked_at      = :checked_at,
        last_success_at      = CASE WHEN :succeeded THEN :checked_at ELSE last_success_at END
    WHERE id = :id
""")


def save_fetch(
    conn: Connection,
    *,
    run_id: int,
    listing_id: int,
    result: FetchResult,
    fetched_at: datetime,
    update: ListingUpdate,
) -> int:
    """Guarda la página en raw y actualiza la programación de la publicación (misma transacción)."""
    body = result.body if result.ok else None
    fetch_id = conn.execute(
        INSERT_FETCH,
        {
            "run_id": run_id,
            "listing_id": listing_id,
            "requested_url": result.requested_url,
            "final_url": result.final_url,
            "fetched_at": fetched_at,
            "http_status": result.http_status,
            "elapsed_ms": result.elapsed_ms,
            "content_type": (result.content_type or None) and result.content_type[:200],
            "content_sha256": hashlib.sha256(body).hexdigest() if body is not None else None,
            "body_gzip": gzip.compress(body, compresslevel=6) if body is not None else None,
            "error": result.error[:500] if result.error else None,
            "parse_status": "pending" if body is not None else "skipped",
        },
    ).scalar_one()
    conn.execute(
        UPDATE_LISTING_AFTER_FETCH,
        {
            "id": listing_id,
            "status": update.status,
            "next_check_at": update.next_check_at,
            "failures": update.consecutive_failures,
            "checked_at": fetched_at,
            "succeeded": update.succeeded,
        },
    )
    return fetch_id


# ── Consultas para la CLI ──────────────────────────────────────────────

RECENT_RUNS = text("""
    SELECT id, trigger, status, started_at,
           round(extract(epoch FROM finished_at - started_at)::numeric, 1) AS seconds,
           listings_due, fetched_ok, fetched_failed, parsed_ok, rejected, error
    FROM ops.ingestion_runs
    ORDER BY id DESC
    LIMIT :limit
""")

LISTINGS_OVERVIEW = text("""
    SELECT l.id, s.domain, l.status, l.check_interval_hours, l.consecutive_failures,
           l.last_checked_at, l.next_check_at,
           (SELECT count(*) FROM raw.page_fetches f WHERE f.listing_id = l.id) AS fetches,
           l.url
    FROM core.listings l
    JOIN core.stores s ON s.id = l.store_id
    ORDER BY l.id
""")
