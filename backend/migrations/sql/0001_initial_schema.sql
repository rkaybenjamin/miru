-- ════════════════════════════════════════════════════════════════════
--  miru · esquema inicial
--
--  Tres capas, cada una en su propio schema:
--    raw   → datos tal como llegaron (HTML comprimido). Permite reprocesar.
--    core  → modelo normalizado: tiendas, productos, publicaciones, precios.
--    ops   → operación del pipeline: ejecuciones, calidad de datos, envíos.
-- ════════════════════════════════════════════════════════════════════

CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- búsqueda aproximada por nombre

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS ops;


-- ────────────────────────────────────────────────────────────────────
--  OPS · ejecuciones del pipeline (data ingestion log)
-- ────────────────────────────────────────────────────────────────────
CREATE TABLE ops.ingestion_runs (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trigger         text        NOT NULL CHECK (trigger IN ('schedule', 'manual', 'reprocess', 'api')),
    status          text        NOT NULL DEFAULT 'running'
                                CHECK (status IN ('running', 'success', 'partial', 'failed')),
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    listings_due    integer     NOT NULL DEFAULT 0 CHECK (listings_due   >= 0),
    fetched_ok      integer     NOT NULL DEFAULT 0 CHECK (fetched_ok     >= 0),
    fetched_failed  integer     NOT NULL DEFAULT 0 CHECK (fetched_failed >= 0),
    parsed_ok       integer     NOT NULL DEFAULT 0 CHECK (parsed_ok      >= 0),
    rejected        integer     NOT NULL DEFAULT 0 CHECK (rejected       >= 0),
    error           text,
    CONSTRAINT ingestion_runs_finished_after_start
        CHECK (finished_at IS NULL OR finished_at >= started_at)
);

CREATE INDEX ingestion_runs_started_idx ON ops.ingestion_runs (started_at DESC);


-- ────────────────────────────────────────────────────────────────────
--  CORE · catálogo
-- ────────────────────────────────────────────────────────────────────

-- Una tienda = un dominio. El adaptador indica qué parser específico usar.
CREATE TABLE core.stores (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    domain      text        NOT NULL UNIQUE CHECK (domain = lower(domain) AND domain <> ''),
    name        text        NOT NULL,
    adapter     text        NOT NULL DEFAULT 'generic',
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.categories (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parent_id   bigint REFERENCES core.categories (id) ON DELETE RESTRICT,
    name        text   NOT NULL,
    slug        text   NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9-]+$')
);

-- Producto canónico: "el polerón X de la marca Y", sin importar la tienda.
CREATE TABLE core.products (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    canonical_name  text        NOT NULL CHECK (canonical_name <> ''),
    brand           text,
    category_id     bigint      REFERENCES core.categories (id) ON DELETE SET NULL,
    image_url       text,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX products_name_trgm_idx ON core.products USING gin (canonical_name gin_trgm_ops);
CREATE INDEX products_category_idx  ON core.products (category_id);

-- Identificadores globales (válidos en cualquier tienda). El SKU propio de
-- cada tienda vive en core.listings.external_id.
CREATE TABLE core.product_identifiers (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id  bigint NOT NULL REFERENCES core.products (id) ON DELETE CASCADE,
    id_type     text   NOT NULL CHECK (id_type IN ('gtin', 'mpn')),
    value       text   NOT NULL CHECK (value <> ''),
    CONSTRAINT product_identifiers_unique UNIQUE (id_type, value)
);

CREATE INDEX product_identifiers_product_idx ON core.product_identifiers (product_id);

-- Publicación: un producto en una tienda, identificado por su URL.
-- product_id queda NULL hasta que el matching la asocia a un producto canónico.
CREATE TABLE core.listings (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id              bigint      NOT NULL REFERENCES core.stores (id) ON DELETE RESTRICT,
    product_id            bigint      REFERENCES core.products (id) ON DELETE SET NULL,
    url                   text        NOT NULL,
    url_normalized        text        NOT NULL UNIQUE,
    external_id           text,                   -- SKU de la tienda, si se detecta
    title                 text,
    currency              char(3)     NOT NULL DEFAULT 'CLP',
    status                text        NOT NULL DEFAULT 'pending'
                                      CHECK (status IN ('pending', 'active', 'error', 'blocked', 'not_found', 'paused')),
    check_interval_hours  smallint    NOT NULL DEFAULT 6 CHECK (check_interval_hours IN (1, 3, 6, 12, 24)),
    next_check_at         timestamptz NOT NULL DEFAULT now(),
    last_checked_at       timestamptz,
    last_success_at       timestamptz,
    consecutive_failures  smallint    NOT NULL DEFAULT 0 CHECK (consecutive_failures >= 0),
    created_at            timestamptz NOT NULL DEFAULT now()
);

-- El scheduler busca "lo que toca revisar": índice parcial solo con las revisables
CREATE INDEX listings_due_idx     ON core.listings (next_check_at)
    WHERE status IN ('pending', 'active', 'error');
CREATE INDEX listings_store_idx   ON core.listings (store_id);
CREATE INDEX listings_product_idx ON core.listings (product_id);
-- Misma tienda + mismo SKU = misma publicación aunque la URL traiga otros parámetros
CREATE UNIQUE INDEX listings_store_sku_uq ON core.listings (store_id, external_id)
    WHERE external_id IS NOT NULL;


-- ────────────────────────────────────────────────────────────────────
--  RAW · páginas descargadas (inmutable salvo el estado de proceso)
-- ────────────────────────────────────────────────────────────────────
CREATE TABLE raw.page_fetches (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ingestion_run_id  bigint      NOT NULL REFERENCES ops.ingestion_runs (id) ON DELETE RESTRICT,
    listing_id        bigint      REFERENCES core.listings (id) ON DELETE SET NULL,
    requested_url     text        NOT NULL,
    final_url         text,
    fetched_at        timestamptz NOT NULL DEFAULT now(),
    http_status       smallint,
    elapsed_ms        integer     CHECK (elapsed_ms IS NULL OR elapsed_ms >= 0),
    content_type      text,
    content_sha256    char(64),
    body_gzip         bytea,                       -- HTML comprimido
    error             text,                        -- error de red, timeout, etc.
    parse_status      text        NOT NULL DEFAULT 'pending'
                                  CHECK (parse_status IN ('pending', 'parsed', 'rejected', 'failed', 'skipped'))
);

CREATE INDEX page_fetches_listing_idx ON raw.page_fetches (listing_id, fetched_at DESC);
CREATE INDEX page_fetches_run_idx     ON raw.page_fetches (ingestion_run_id);
CREATE INDEX page_fetches_pending_idx ON raw.page_fetches (fetched_at) WHERE parse_status = 'pending';


-- ────────────────────────────────────────────────────────────────────
--  CORE · historial de precios (tabla de hechos, solo inserción)
-- ────────────────────────────────────────────────────────────────────
CREATE TABLE core.price_history (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    listing_id     bigint        NOT NULL REFERENCES core.listings (id) ON DELETE CASCADE,
    -- 1 observación por página descargada: reprocesar el raw no duplica precios
    page_fetch_id  bigint        NOT NULL UNIQUE REFERENCES raw.page_fetches (id) ON DELETE RESTRICT,
    observed_at    timestamptz   NOT NULL,
    price          numeric(12,2) NOT NULL CHECK (price > 0),
    list_price     numeric(12,2),                  -- precio "normal" tachado, si hay oferta
    currency       char(3)       NOT NULL,
    in_stock       boolean,
    is_suspicious  boolean       NOT NULL DEFAULT false,
    parser         text          NOT NULL,         -- jsonld | meta | selector | adapter:<tienda>
    CONSTRAINT price_history_list_price_valid CHECK (list_price IS NULL OR list_price >= price)
);

CREATE INDEX price_history_listing_time_idx ON core.price_history (listing_id, observed_at DESC);


-- ────────────────────────────────────────────────────────────────────
--  CORE · matching entre tiendas
-- ────────────────────────────────────────────────────────────────────
CREATE TABLE core.match_candidates (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    listing_id   bigint       NOT NULL REFERENCES core.listings (id) ON DELETE CASCADE,
    product_id   bigint       NOT NULL REFERENCES core.products (id) ON DELETE CASCADE,
    score        numeric(5,4) NOT NULL CHECK (score BETWEEN 0 AND 1),
    method       text         NOT NULL CHECK (method IN ('gtin', 'mpn', 'fuzzy')),
    status       text         NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected')),
    created_at   timestamptz  NOT NULL DEFAULT now(),
    reviewed_at  timestamptz,
    CONSTRAINT match_candidates_unique UNIQUE (listing_id, product_id)
);

CREATE INDEX match_candidates_pending_idx ON core.match_candidates (created_at) WHERE status = 'pending';


-- ────────────────────────────────────────────────────────────────────
--  CORE · usuarios y alertas
-- ────────────────────────────────────────────────────────────────────
CREATE TABLE core.users (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email       text        NOT NULL UNIQUE CHECK (email = lower(email) AND email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- Seguir un producto = tener una alerta. Varios usuarios pueden seguir la misma
-- URL y la página se descarga una sola vez.
-- Se apunta a una publicación (una tienda) o a un producto (cualquier tienda).
CREATE TABLE core.price_alerts (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       bigint        NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
    listing_id    bigint        REFERENCES core.listings (id) ON DELETE CASCADE,
    product_id    bigint        REFERENCES core.products (id) ON DELETE CASCADE,
    rule          text          NOT NULL DEFAULT 'any_change'
                                CHECK (rule IN ('any_change', 'drop', 'below_target')),
    target_price  numeric(12,2) CHECK (target_price IS NULL OR target_price > 0),
    is_active     boolean       NOT NULL DEFAULT true,
    created_at    timestamptz   NOT NULL DEFAULT now(),
    CONSTRAINT price_alerts_one_target    CHECK (num_nonnulls(listing_id, product_id) = 1),
    CONSTRAINT price_alerts_target_needed CHECK (rule <> 'below_target' OR target_price IS NOT NULL)
);

CREATE UNIQUE INDEX price_alerts_user_listing_uq ON core.price_alerts (user_id, listing_id) WHERE listing_id IS NOT NULL;
CREATE UNIQUE INDEX price_alerts_user_product_uq ON core.price_alerts (user_id, product_id) WHERE product_id IS NOT NULL;
CREATE INDEX price_alerts_listing_idx ON core.price_alerts (listing_id) WHERE is_active;
CREATE INDEX price_alerts_product_idx ON core.price_alerts (product_id) WHERE is_active;


-- ────────────────────────────────────────────────────────────────────
--  OPS · calidad de datos y envíos
-- ────────────────────────────────────────────────────────────────────
CREATE TABLE ops.quality_results (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ingestion_run_id  bigint      NOT NULL REFERENCES ops.ingestion_runs (id) ON DELETE CASCADE,
    page_fetch_id     bigint      REFERENCES raw.page_fetches (id) ON DELETE CASCADE,
    check_name        text        NOT NULL,
    severity          text        NOT NULL CHECK (severity IN ('error', 'warning')),
    passed            boolean     NOT NULL,
    details           jsonb       NOT NULL DEFAULT '{}'::jsonb,
    checked_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX quality_results_run_idx    ON ops.quality_results (ingestion_run_id);
CREATE INDEX quality_results_failed_idx ON ops.quality_results (check_name, checked_at DESC) WHERE NOT passed;

-- Registro de alertas enviadas. La restricción única evita mandar dos veces
-- el mismo aviso si el pipeline se vuelve a ejecutar.
CREATE TABLE ops.alert_events (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    alert_id          bigint      NOT NULL REFERENCES core.price_alerts (id) ON DELETE CASCADE,
    price_history_id  bigint      NOT NULL REFERENCES core.price_history (id) ON DELETE CASCADE,
    channel           text        NOT NULL DEFAULT 'email' CHECK (channel IN ('email')),
    status            text        NOT NULL CHECK (status IN ('sent', 'failed')),
    error             text,
    created_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT alert_events_unique UNIQUE (alert_id, price_history_id)
);


-- ────────────────────────────────────────────────────────────────────
--  Datos iniciales
-- ────────────────────────────────────────────────────────────────────
INSERT INTO core.categories (name, slug) VALUES
    ('Ropa',         'ropa'),
    ('Calzado',      'calzado'),
    ('Tecnología',   'tecnologia'),
    ('Hogar',        'hogar'),
    ('Deportes',     'deportes'),
    ('Belleza',      'belleza'),
    ('Supermercado', 'supermercado'),
    ('Otros',        'otros');
