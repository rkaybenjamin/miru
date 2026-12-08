DROP INDEX IF EXISTS core.price_history_fetch_lookup_idx;
DROP INDEX IF EXISTS ops.quality_results_fetch_idx;
ALTER TABLE raw.page_fetches DROP COLUMN IF EXISTS parser_version, DROP COLUMN IF EXISTS parsed_at;
DROP INDEX IF EXISTS core.listings_gtin_idx;
ALTER TABLE core.listings DROP COLUMN IF EXISTS image_url, DROP COLUMN IF EXISTS gtin, DROP COLUMN IF EXISTS brand;
