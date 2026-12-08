-- ════════════════════════════════════════════════════════════════════
--  0002 · Atributos de producto en la publicación y trazabilidad del parser
-- ════════════════════════════════════════════════════════════════════

-- Lo que el lector extrae de la página. La marca y el GTIN sirven en la
-- etapa 3 para reconocer el mismo producto en distintas tiendas.
ALTER TABLE core.listings
    ADD COLUMN brand     text,
    ADD COLUMN gtin      text,
    ADD COLUMN image_url text;

CREATE INDEX listings_gtin_idx ON core.listings (gtin) WHERE gtin IS NOT NULL;

-- Cuándo y con qué versión del lector se procesó cada página. Permite
-- reprocesar solo lo que se leyó con una versión antigua.
ALTER TABLE raw.page_fetches
    ADD COLUMN parsed_at      timestamptz,
    ADD COLUMN parser_version text;

CREATE INDEX quality_results_fetch_idx ON ops.quality_results (page_fetch_id);
CREATE INDEX price_history_fetch_lookup_idx ON core.price_history (listing_id, observed_at DESC)
    WHERE NOT is_suspicious;
