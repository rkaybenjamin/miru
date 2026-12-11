ALTER TABLE core.price_history
    DROP CONSTRAINT IF EXISTS price_history_card_price_valid,
    DROP COLUMN IF EXISTS card_price;
