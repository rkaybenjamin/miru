-- ════════════════════════════════════════════════════════════════════
--  0003 · Precio con tarjeta de la tienda
--
--  Las multitiendas chilenas publican hasta tres precios:
--    list_price → "normal" (tachado)
--    price      → internet / oferta: lo que paga cualquier persona
--    card_price → exclusivo con la tarjeta de la tienda (CMR, Ripley, Cencosud…)
--  Las comparaciones entre tiendas usan siempre `price`.
-- ════════════════════════════════════════════════════════════════════

ALTER TABLE core.price_history
    ADD COLUMN card_price numeric(12,2),
    ADD CONSTRAINT price_history_card_price_valid
        CHECK (card_price IS NULL OR (card_price > 0 AND card_price <= price));
