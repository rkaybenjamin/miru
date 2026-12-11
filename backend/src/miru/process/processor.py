"""Transformación y carga: raw.page_fetches (pending) → core.price_history.

Por cada página pendiente, en una transacción:
    1. Descomprime el HTML guardado en la capa raw
    2. Extrae el producto (lector genérico) y detecta bloqueos silenciosos
    3. Corre las validaciones de calidad contra el último precio confiable
    4. Si pasa: carga el precio (upsert) y actualiza la publicación
       Si no:   retira un precio previo de esa página y marca la publicación
    5. Registra los resultados de calidad y el estado de la página

No vuelve a descargar nada: por eso se puede reprocesar todo el historial.
"""

import gzip
import logging
import re
from dataclasses import dataclass

from sqlalchemy import Engine

from miru.parse.extract import PARSER_VERSION, analyze_page
from miru.process import repository as repo
from miru.quality.checks import run_checks

log = logging.getLogger("miru.process")

_CHARSET = re.compile(r"charset=([\w-]+)", re.IGNORECASE)


@dataclass(frozen=True)
class ProcessSummary:
    parsed_ok: int
    rejected: int
    failed: int


def _decode(body: bytes, content_type: str | None) -> str:
    match = _CHARSET.search(content_type or "")
    encoding = match.group(1) if match else "utf-8"
    try:
        return body.decode(encoding, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _process_one(conn, fetch_id: int, run_id: int) -> str | None:
    """Procesa una página. Devuelve 'parsed', 'rejected' o None si otro proceso la tomó."""
    row = conn.execute(repo.LOCK_FETCH, {"id": fetch_id}).first()
    if row is None:
        return None

    html = _decode(gzip.decompress(bytes(row.body_gzip)), row.content_type)
    analysis = analyze_page(html, row.requested_url, row.final_url, row.domain)
    product = analysis.product

    # Precio de referencia. Si la observación anterior quedó como sospechosa y
    # ahora se repite el mismo precio, se confirma: era un cambio real.
    last = repo.last_observation(conn, row.listing_id, row.fetched_at)
    previous = repo.last_trusted_price(conn, row.listing_id, row.fetched_at)
    confirm_id = None
    if last is not None and last.is_suspicious and product.price == last.price:
        previous, confirm_id = last.price, last.id

    report = run_checks(analysis, previous_price=previous, expected_currency=row.listing_currency.strip())
    repo.replace_quality_results(conn, run_id=run_id, fetch_id=fetch_id, results=report.results)

    if report.accepted:
        parser = product.method or "unknown"
        if product.adapter:
            parser += f"+{product.adapter}"
        repo.upsert_price(
            conn,
            listing_id=row.listing_id,
            fetch_id=fetch_id,
            observed_at=row.fetched_at,
            price=report.price,
            list_price=report.list_price,
            card_price=report.card_price,
            currency=report.currency,
            in_stock=product.in_stock,
            is_suspicious=report.is_suspicious,
            parser=parser,
        )
        if confirm_id is not None:
            repo.confirm_observation(conn, confirm_id)
        repo.update_listing_from_product(conn, row.listing_id, product)
        repo.mark_fetch(conn, fetch_id, status="parsed", version=PARSER_VERSION)
        flag = " (sospechoso)" if report.is_suspicious else ""
        log.info("  ✓ página %d → $%s %s%s · %s", fetch_id, f"{report.price:,.0f}".replace(",", "."),
                 report.currency, flag, (product.title or "")[:50])
        return "parsed"

    repo.delete_price_for_fetch(conn, fetch_id)
    repo.set_listing_status(conn, row.listing_id, "blocked" if report.blocked else "error")
    repo.mark_fetch(conn, fetch_id, status="rejected", version=PARSER_VERSION)
    reason = report.errors[0].details.get("reason") if report.blocked else report.errors[0].name
    log.warning("  ✗ página %d rechazada: %s", fetch_id, reason)
    return "rejected"


def process_pending(engine: Engine, *, run_id: int, only_this_run: bool, limit: int = 5000) -> ProcessSummary:
    """Procesa las páginas pendientes (las de esta ejecución, o todas)."""
    with engine.connect() as conn:
        ids = repo.pending_fetch_ids(conn, run_id=run_id if only_this_run else None, limit=limit)
    if ids:
        log.info("Procesando %d páginas", len(ids))

    parsed = rejected = failed = 0
    for fetch_id in ids:
        try:
            with engine.begin() as conn:
                outcome = _process_one(conn, fetch_id, run_id)
        except Exception:
            # Un error inesperado en una página no debe detener las demás
            log.exception("  ✗ página %d: error inesperado al procesar", fetch_id)
            with engine.begin() as conn:
                repo.mark_fetch(conn, fetch_id, status="failed", version=PARSER_VERSION)
            failed += 1
            continue
        if outcome == "parsed":
            parsed += 1
        elif outcome == "rejected":
            rejected += 1

    with engine.begin() as conn:
        repo.add_run_parse_counts(conn, run_id, parsed_ok=parsed, rejected=rejected + failed)
    return ProcessSummary(parsed, rejected, failed)
