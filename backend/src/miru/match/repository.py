"""SQL del matching entre tiendas."""

from dataclasses import dataclass

from sqlalchemy import Connection, text

# Publicaciones con precio que aún no tienen producto canónico ni candidatos pendientes
UNMATCHED_LISTINGS = text("""
    SELECT l.id, l.store_id, l.title, l.brand, l.gtin, l.image_url
    FROM core.listings l
    WHERE l.product_id IS NULL
      AND l.title IS NOT NULL
      AND EXISTS (SELECT 1 FROM core.price_history p WHERE p.listing_id = l.id)
      AND NOT EXISTS (
          SELECT 1 FROM core.match_candidates c WHERE c.listing_id = l.id AND c.status = 'pending'
      )
    ORDER BY l.id
""")

PRODUCT_BY_GTIN = text("""
    SELECT product_id FROM core.product_identifiers WHERE id_type = 'gtin' AND value = :gtin
""")

# Candidatos: misma marca (o sin marca conocida) y sin otra publicación de la misma tienda.
# El orden por similitud trigram (pg_trgm) deja los más parecidos primero.
CANDIDATE_PRODUCTS = text("""
    SELECT p.id, p.canonical_name, p.brand
    FROM core.products p
    WHERE (CAST(:brand AS text) IS NULL OR p.brand IS NULL OR lower(p.brand) = lower(CAST(:brand AS text)))
      AND NOT EXISTS (
          SELECT 1 FROM core.listings o WHERE o.product_id = p.id AND o.store_id = :store_id
      )
    ORDER BY similarity(p.canonical_name, CAST(:title AS text)) DESC
    LIMIT 50
""")

CREATE_PRODUCT = text("""
    INSERT INTO core.products (canonical_name, brand, image_url)
    VALUES (:name, :brand, :image_url)
    RETURNING id
""")

ADD_GTIN = text("""
    INSERT INTO core.product_identifiers (product_id, id_type, value)
    VALUES (:product_id, 'gtin', :gtin)
    ON CONFLICT (id_type, value) DO NOTHING
""")

LINK_LISTING = text("UPDATE core.listings SET product_id = :product_id WHERE id = :listing_id")

UPSERT_CANDIDATE = text("""
    INSERT INTO core.match_candidates (listing_id, product_id, score, method, status, reviewed_at)
    VALUES (:listing_id, :product_id, :score, :method, :status,
            CASE WHEN CAST(:status AS text) = 'pending' THEN NULL ELSE now() END)
    ON CONFLICT (listing_id, product_id) DO UPDATE
        SET score = EXCLUDED.score, method = EXCLUDED.method,
            status = EXCLUDED.status, reviewed_at = EXCLUDED.reviewed_at
    RETURNING id
""")

LOCK_CANDIDATE = text("""
    SELECT c.id, c.listing_id, c.product_id, c.status, l.title, l.brand, l.gtin, l.image_url
    FROM core.match_candidates c
    JOIN core.listings l ON l.id = c.listing_id
    WHERE c.id = :id
    FOR UPDATE OF c
""")

SET_CANDIDATE_STATUS = text("""
    UPDATE core.match_candidates SET status = :status, reviewed_at = now() WHERE id = :id
""")

# Al aceptar un candidato, los demás pendientes de la misma publicación quedan rechazados
REJECT_OTHER_PENDING = text("""
    UPDATE core.match_candidates SET status = 'rejected', reviewed_at = now()
    WHERE listing_id = :listing_id AND id <> :id AND status = 'pending'
""")

COUNT_PENDING_FOR_LISTING = text("""
    SELECT count(*) FROM core.match_candidates WHERE listing_id = :listing_id AND status = 'pending'
""")

PENDING_CANDIDATES = text("""
    SELECT c.id, c.score, s.domain, l.title AS listing_title, p.canonical_name AS product_name,
           (SELECT string_agg(DISTINCT s2.domain, ', ')
              FROM core.listings l2 JOIN core.stores s2 ON s2.id = l2.store_id
             WHERE l2.product_id = p.id) AS product_stores
    FROM core.match_candidates c
    JOIN core.listings l ON l.id = c.listing_id
    JOIN core.stores s ON s.id = l.store_id
    JOIN core.products p ON p.id = c.product_id
    WHERE c.status = 'pending'
    ORDER BY c.score DESC, c.id
""")

# Comparación: último precio confiable de cada publicación, agrupado por producto
COMPARE = text("""
    WITH latest AS (
        SELECT DISTINCT ON (l.id)
               l.id AS listing_id, l.product_id, s.domain,
               p.price, p.card_price, p.list_price, p.in_stock, p.observed_at
        FROM core.listings l
        JOIN core.stores s ON s.id = l.store_id
        JOIN core.price_history p ON p.listing_id = l.id AND NOT p.is_suspicious
        WHERE l.product_id IS NOT NULL AND l.status = 'active'
        ORDER BY l.id, p.observed_at DESC
    )
    SELECT pr.id AS product_id, pr.canonical_name, lt.domain, lt.price, lt.card_price, lt.list_price,
           lt.in_stock, lt.observed_at,
           rank()     OVER w AS position,
           count(*)   OVER (PARTITION BY pr.id) AS stores,
           min(lt.price) OVER (PARTITION BY pr.id) AS best_price,
           max(lt.price) OVER (PARTITION BY pr.id) AS worst_price
    FROM latest lt
    JOIN core.products pr ON pr.id = lt.product_id
    WINDOW w AS (PARTITION BY pr.id ORDER BY lt.price)
    ORDER BY count(*) OVER (PARTITION BY pr.id) DESC, pr.id, lt.price
""")


@dataclass(frozen=True)
class UnmatchedListing:
    id: int
    store_id: int
    title: str
    brand: str | None
    gtin: str | None
    image_url: str | None


@dataclass(frozen=True)
class ProductRow:
    id: int
    canonical_name: str
    brand: str | None


def unmatched_listings(conn: Connection) -> list[UnmatchedListing]:
    return [UnmatchedListing(*r) for r in conn.execute(UNMATCHED_LISTINGS)]


def product_by_gtin(conn: Connection, gtin: str) -> int | None:
    return conn.execute(PRODUCT_BY_GTIN, {"gtin": gtin}).scalar_one_or_none()


def candidate_products(conn: Connection, *, store_id: int, brand: str | None, title: str) -> list[ProductRow]:
    rows = conn.execute(CANDIDATE_PRODUCTS, {"store_id": store_id, "brand": brand, "title": title})
    return [ProductRow(*r) for r in rows]


def create_product(conn: Connection, *, name: str, brand: str | None, image_url: str | None) -> int:
    return conn.execute(CREATE_PRODUCT, {"name": name, "brand": brand, "image_url": image_url}).scalar_one()


def add_gtin(conn: Connection, product_id: int, gtin: str) -> None:
    conn.execute(ADD_GTIN, {"product_id": product_id, "gtin": gtin})


def link_listing(conn: Connection, listing_id: int, product_id: int) -> None:
    conn.execute(LINK_LISTING, {"listing_id": listing_id, "product_id": product_id})


def upsert_candidate(
    conn: Connection, *, listing_id: int, product_id: int, score: float, method: str, status: str
) -> int:
    return conn.execute(
        UPSERT_CANDIDATE,
        {"listing_id": listing_id, "product_id": product_id, "score": score,
         "method": method, "status": status},
    ).scalar_one()
