"""SQL de la API. Lee de core y de las vistas del esquema analytics."""

from sqlalchemy import text

# ── Usuarios y sesiones ────────────────────────────────────────────────

USER_BY_EMAIL = text("""
    SELECT id, email, password_hash, is_active FROM core.users WHERE email = :email
""")

CREATE_USER = text("""
    INSERT INTO core.users (email, password_hash) VALUES (:email, :password_hash)
    ON CONFLICT (email) DO NOTHING
    RETURNING id
""")

SET_PASSWORD = text("UPDATE core.users SET password_hash = :password_hash WHERE id = :id")

MARK_LOGIN = text("UPDATE core.users SET last_login_at = now() WHERE id = :id")

CREATE_SESSION = text("""
    INSERT INTO core.sessions (user_id, token_hash, expires_at, user_agent)
    VALUES (:user_id, :token_hash, :expires_at, :user_agent)
""")

SESSION_USER = text("""
    SELECT s.id AS session_id, s.last_seen_at, u.id AS user_id, u.email
    FROM core.sessions s
    JOIN core.users u ON u.id = s.user_id
    WHERE s.token_hash = :token_hash AND s.expires_at > now() AND u.is_active
""")

TOUCH_SESSION = text("UPDATE core.sessions SET last_seen_at = now(), expires_at = :expires_at WHERE id = :id")

DELETE_SESSION = text("DELETE FROM core.sessions WHERE token_hash = :token_hash")

DELETE_EXPIRED_SESSIONS = text("DELETE FROM core.sessions WHERE expires_at <= now()")

USER_PROFILE = text("""
    SELECT u.id, u.email, u.created_at,
           (SELECT count(*) FROM core.price_alerts a WHERE a.user_id = u.id) AS links_count
    FROM core.users u
    WHERE u.id = :id
""")

COUNT_USER_ITEMS = text("SELECT count(*) FROM core.price_alerts WHERE user_id = :user_id")


# ── Productos seguidos por un usuario ──────────────────────────────────

_ITEM_SELECT = """
    SELECT a.id, a.rule, a.target_price, a.is_active, a.created_at,
           l.id AS listing_id, l.url, l.title, l.status, l.check_interval_hours, l.last_checked_at,
           l.image_url, l.brand, s.domain AS store,
           lt.price, lt.list_price, lt.card_price, lt.currency, lt.in_stock, lt.observed_at,
           st.min_price, st.max_price, st.avg_price, coalesce(st.days_observed, 0) AS days_observed,
           ch.previous_price, ch.change_pct, ch.changed_at,
           pr.id AS product_id, pr.canonical_name AS product_name,
           ps.stores AS product_stores, ps.best_price AS product_best_price
    FROM core.price_alerts a
    JOIN core.listings l ON l.id = a.listing_id
    JOIN core.stores s ON s.id = l.store_id
    LEFT JOIN analytics.listing_latest lt ON lt.listing_id = l.id
    LEFT JOIN analytics.listing_stats st ON st.listing_id = l.id
    LEFT JOIN analytics.listing_last_change ch ON ch.listing_id = l.id
    LEFT JOIN core.products pr ON pr.id = l.product_id
    LEFT JOIN LATERAL (
        SELECT count(*) AS stores, min(x.price) FILTER (WHERE x.status = 'active') AS best_price
        FROM analytics.listing_latest x
        WHERE x.product_id = l.product_id
    ) ps ON l.product_id IS NOT NULL
    WHERE a.user_id = :user_id AND a.listing_id IS NOT NULL
"""

USER_ITEMS = text(_ITEM_SELECT + " ORDER BY a.created_at DESC, a.id DESC")

USER_ITEM = text(_ITEM_SELECT + " AND a.id = :item_id")

UPDATE_ITEM = text("""
    UPDATE core.price_alerts
    SET rule         = coalesce(CAST(:rule AS text), rule),
        target_price = CASE WHEN CAST(:set_target AS boolean) THEN CAST(:target_price AS numeric)
                            ELSE target_price END,
        is_active    = coalesce(CAST(:is_active AS boolean), is_active)
    WHERE id = :item_id AND user_id = :user_id
    RETURNING id
""")

DELETE_ITEM = text("""
    DELETE FROM core.price_alerts WHERE id = :item_id AND user_id = :user_id RETURNING listing_id
""")

# Si nadie más sigue la publicación, se deja de revisar (queda su historial)
PAUSE_IF_ORPHAN = text("""
    UPDATE core.listings SET status = 'paused'
    WHERE id = :listing_id
      AND status NOT IN ('not_found', 'blocked')
      AND NOT EXISTS (SELECT 1 FROM core.price_alerts a WHERE a.listing_id = :listing_id)
""")

ITEM_LISTING = text("""
    SELECT l.id, l.status, l.last_checked_at
    FROM core.price_alerts a JOIN core.listings l ON l.id = a.listing_id
    WHERE a.id = :item_id AND a.user_id = :user_id
""")


# ── Productos y comparación ────────────────────────────────────────────

PRODUCT = text("SELECT id, canonical_name, brand, image_url FROM core.products WHERE id = :id")

PRODUCT_OFFERS = text("""
    SELECT lt.listing_id, lt.domain AS store, lt.url, lt.title, lt.status,
           lt.price, lt.list_price, lt.card_price, lt.currency, lt.in_stock, lt.observed_at,
           st.min_price, st.max_price, st.avg_price, coalesce(st.days_observed, 0) AS days_observed,
           EXISTS (SELECT 1 FROM core.price_alerts a
                   WHERE a.listing_id = lt.listing_id AND a.user_id = :user_id) AS following,
           rank() OVER (ORDER BY lt.price NULLS LAST) AS position
    FROM analytics.listing_latest lt
    LEFT JOIN analytics.listing_stats st ON st.listing_id = lt.listing_id
    WHERE lt.product_id = :product_id
    ORDER BY lt.price NULLS LAST, lt.listing_id
""")

# El usuario solo puede ver productos en los que sigue al menos una publicación
USER_CAN_SEE_PRODUCT = text("""
    SELECT EXISTS (
        SELECT 1 FROM core.price_alerts a JOIN core.listings l ON l.id = a.listing_id
        WHERE a.user_id = :user_id AND l.product_id = :product_id
    )
""")

PRODUCT_HISTORY = text("""
    SELECT d.listing_id, s.domain AS store, d.day, d.price, d.card_price, d.list_price
    FROM analytics.listing_daily_price d
    JOIN core.listings l ON l.id = d.listing_id
    JOIN core.stores s ON s.id = l.store_id
    WHERE l.product_id = :product_id AND d.day >= current_date - CAST(:days AS integer)
    ORDER BY d.listing_id, d.day
""")

LISTING_HISTORY = text("""
    SELECT d.listing_id, s.domain AS store, d.day, d.price, d.card_price, d.list_price
    FROM analytics.listing_daily_price d
    JOIN core.listings l ON l.id = d.listing_id
    JOIN core.stores s ON s.id = l.store_id
    WHERE d.listing_id = :listing_id AND d.day >= current_date - CAST(:days AS integer)
    ORDER BY d.day
""")
