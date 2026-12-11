"""Matching: asigna a cada publicación su producto canónico.

Para cada publicación sin producto, en orden de confianza:
    1. GTIN (código de barras) igual a uno ya conocido     → mismo producto, seguro
    2. Similitud del nombre (misma marca) ≥ AUTO_THRESHOLD → mismo producto, automático
    3. Similitud entre REVIEW_THRESHOLD y AUTO_THRESHOLD    → candidato "pending": lo confirma una persona
    4. Nada parecido                                        → producto nuevo
"""

import logging
from dataclasses import dataclass

from sqlalchemy import Connection, Engine, text

from miru.match import repository as repo
from miru.match.normalize import brand_key, display_name, name_tokens, similarity

log = logging.getLogger("miru.match")

AUTO_THRESHOLD = 0.85
REVIEW_THRESHOLD = 0.60


@dataclass(frozen=True)
class MatchSummary:
    by_gtin: int = 0
    automatic: int = 0
    to_review: int = 0
    new_products: int = 0


def _new_product(conn: Connection, listing: repo.UnmatchedListing) -> int:
    product_id = repo.create_product(
        conn, name=display_name(listing.title), brand=listing.brand, image_url=listing.image_url
    )
    if listing.gtin:
        repo.add_gtin(conn, product_id, listing.gtin)
    repo.link_listing(conn, listing.id, product_id)
    return product_id


def match_listing(conn: Connection, listing: repo.UnmatchedListing) -> str:
    """Devuelve 'gtin', 'auto', 'review' o 'new'."""
    if listing.gtin and (product_id := repo.product_by_gtin(conn, listing.gtin)):
        repo.link_listing(conn, listing.id, product_id)
        repo.upsert_candidate(conn, listing_id=listing.id, product_id=product_id, score=1.0,
                              method="gtin", status="accepted")
        return "gtin"

    mine = name_tokens(listing.title, listing.brand)
    my_brand = brand_key(listing.brand)
    best: tuple[float, repo.ProductRow] | None = None
    for product in repo.candidate_products(conn, store_id=listing.store_id, brand=listing.brand,
                                           title=listing.title):
        other_brand = brand_key(product.brand)
        if my_brand and other_brand and my_brand != other_brand:
            continue
        score = similarity(mine, name_tokens(product.canonical_name, product.brand))
        if best is None or score > best[0]:
            best = (score, product)

    if best and best[0] >= AUTO_THRESHOLD:
        score, product = best
        repo.link_listing(conn, listing.id, product.id)
        if listing.gtin:
            repo.add_gtin(conn, product.id, listing.gtin)
        repo.upsert_candidate(conn, listing_id=listing.id, product_id=product.id, score=score,
                              method="fuzzy", status="accepted")
        return "auto"

    if best and best[0] >= REVIEW_THRESHOLD:
        score, product = best
        repo.upsert_candidate(conn, listing_id=listing.id, product_id=product.id, score=score,
                              method="fuzzy", status="pending")
        return "review"

    _new_product(conn, listing)
    return "new"


def match_pending(engine: Engine) -> MatchSummary:
    """Procesa todas las publicaciones con precio que aún no tienen producto."""
    with engine.connect() as conn:
        listings = repo.unmatched_listings(conn)

    counts = {"gtin": 0, "auto": 0, "review": 0, "new": 0}
    # Una por transacción y en orden: cada producto nuevo queda disponible para la siguiente
    for listing in listings:
        with engine.begin() as conn:
            outcome = match_listing(conn, listing)
        counts[outcome] += 1
        log.info("  #%d %s → %s", listing.id, (listing.title or "")[:50], outcome)

    summary = MatchSummary(counts["gtin"], counts["auto"], counts["review"], counts["new"])
    if listings:
        log.info("Matching: %d por GTIN · %d automáticos · %d para revisar · %d productos nuevos",
                 *(counts[k] for k in ("gtin", "auto", "review", "new")))
    return summary


# ── Revisión manual ────────────────────────────────────────────────────

class CandidateError(ValueError):
    pass


def _lock(conn: Connection, candidate_id: int):
    row = conn.execute(repo.LOCK_CANDIDATE, {"id": candidate_id}).first()
    if row is None:
        raise CandidateError(f"No existe el candidato #{candidate_id}")
    if row.status != "pending":
        raise CandidateError(f"El candidato #{candidate_id} ya está '{row.status}'")
    return row


def accept_candidate(engine: Engine, candidate_id: int) -> None:
    with engine.begin() as conn:
        row = _lock(conn, candidate_id)
        conn.execute(repo.SET_CANDIDATE_STATUS, {"id": candidate_id, "status": "accepted"})
        conn.execute(repo.REJECT_OTHER_PENDING, {"listing_id": row.listing_id, "id": candidate_id})
        repo.link_listing(conn, row.listing_id, row.product_id)
        if row.gtin:
            repo.add_gtin(conn, row.product_id, row.gtin)


def reject_candidate(engine: Engine, candidate_id: int) -> None:
    """Rechaza el candidato. Si no quedan otros pendientes, la publicación pasa a ser un producto propio."""
    with engine.begin() as conn:
        row = _lock(conn, candidate_id)
        conn.execute(repo.SET_CANDIDATE_STATUS, {"id": candidate_id, "status": "rejected"})
        remaining = conn.execute(repo.COUNT_PENDING_FOR_LISTING, {"listing_id": row.listing_id}).scalar_one()
        if remaining == 0:
            store_id = conn.execute(
                text("SELECT store_id FROM core.listings WHERE id = :id"), {"id": row.listing_id}
            ).scalar_one()
            _new_product(conn, repo.UnmatchedListing(row.listing_id, store_id, row.title, row.brand,
                                                     row.gtin, row.image_url))
