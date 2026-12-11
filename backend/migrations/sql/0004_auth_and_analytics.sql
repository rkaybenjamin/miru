-- ════════════════════════════════════════════════════════════════════
--  0004 · Cuentas de usuario y capa analytics
-- ════════════════════════════════════════════════════════════════════

-- ── Cuentas ─────────────────────────────────────────────────────────
-- password_hash NULL = usuario creado por la CLI que todavía no tiene contraseña.
ALTER TABLE core.users
    ADD COLUMN password_hash text,
    ADD COLUMN is_active     boolean NOT NULL DEFAULT true,
    ADD COLUMN last_login_at timestamptz;

-- Sesiones: el navegador guarda un token aleatorio en una cookie; aquí solo
-- se guarda su hash SHA-256. Si la tabla se filtrara, los tokens no sirven.
CREATE TABLE core.sessions (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       bigint      NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
    token_hash    char(64)    NOT NULL UNIQUE,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now(),
    expires_at    timestamptz NOT NULL,
    user_agent    text,
    CONSTRAINT sessions_expire_after_creation CHECK (expires_at > created_at)
);

CREATE INDEX sessions_user_idx    ON core.sessions (user_id);
CREATE INDEX sessions_expires_idx ON core.sessions (expires_at);

CREATE INDEX price_alerts_user_idx ON core.price_alerts (user_id, created_at DESC);


-- ── Analytics ───────────────────────────────────────────────────────
-- Vistas de solo lectura sobre core. Los precios sospechosos se excluyen.
CREATE SCHEMA IF NOT EXISTS analytics;

-- Último precio confiable de cada publicación
CREATE VIEW analytics.listing_latest AS
SELECT DISTINCT ON (l.id)
       l.id          AS listing_id,
       l.product_id,
       l.store_id,
       s.domain,
       s.name        AS store_name,
       l.url,
       l.title,
       l.status,
       p.price,
       p.list_price,
       p.card_price,
       p.currency,
       p.in_stock,
       p.observed_at
FROM core.listings l
JOIN core.stores s ON s.id = l.store_id
LEFT JOIN core.price_history p ON p.listing_id = l.id AND NOT p.is_suspicious
ORDER BY l.id, p.observed_at DESC NULLS LAST;

-- Un precio por publicación y por día (el mínimo del día, en hora de Chile).
-- Base de los gráficos y de las estadísticas: si un producto se revisa cada
-- hora y otro cada 24 h, ambos pesan lo mismo por día.
CREATE VIEW analytics.listing_daily_price AS
SELECT listing_id,
       (observed_at AT TIME ZONE 'America/Santiago')::date AS day,
       min(price)      AS price,
       min(card_price) AS card_price,
       min(list_price) AS list_price
FROM core.price_history
WHERE NOT is_suspicious
GROUP BY listing_id, (observed_at AT TIME ZONE 'America/Santiago')::date;

-- Mínimo, máximo y promedio histórico (sobre precios diarios)
CREATE VIEW analytics.listing_stats AS
SELECT listing_id,
       min(price)              AS min_price,
       max(price)              AS max_price,
       round(avg(price), 0)    AS avg_price,
       count(*)                AS days_observed,
       min(day)                AS first_day,
       max(day)                AS last_day
FROM analytics.listing_daily_price
GROUP BY listing_id;

-- Último cambio de precio de cada publicación (para "mayores variaciones")
CREATE VIEW analytics.listing_last_change AS
WITH ordered AS (
    SELECT listing_id, price, observed_at,
           lag(price) OVER (PARTITION BY listing_id ORDER BY observed_at) AS previous_price
    FROM core.price_history
    WHERE NOT is_suspicious
)
SELECT DISTINCT ON (listing_id)
       listing_id,
       previous_price,
       price                                                   AS current_price,
       observed_at                                             AS changed_at,
       round((price - previous_price) / previous_price * 100, 1) AS change_pct
FROM ordered
WHERE previous_price IS NOT NULL AND price <> previous_price
ORDER BY listing_id, observed_at DESC;
