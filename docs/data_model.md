# Modelo de datos

El esquema está separado en tres capas, cada una en su propio *schema* de PostgreSQL:

| Schema | Rol | Tablas |
|---|---|---|
| `raw` | Datos tal como llegaron. Permite reprocesar sin volver a descargar. | `page_fetches` |
| `core` | Modelo normalizado que usan la API y los análisis. | `stores`, `categories`, `products`, `product_identifiers`, `listings`, `price_history`, `match_candidates`, `users`, `sessions`, `price_alerts` |
| `analytics` | Vistas de solo lectura para la API: estadísticas y tendencias. | `listing_latest`, `listing_daily_price`, `listing_stats`, `listing_last_change` |
| `ops` | Operación del pipeline: qué corrió, qué falló, qué se envió. | `ingestion_runs`, `quality_results`, `alert_events` |

El DDL completo está en [`backend/migrations/sql/0001_initial_schema.sql`](../backend/migrations/sql/0001_initial_schema.sql).

## Diagrama

```mermaid
erDiagram
    stores           ||--o{ listings            : "vende"
    products         ||--o{ listings            : "se publica como"
    categories       ||--o{ products            : "clasifica"
    categories       ||--o{ categories          : "subcategoría"
    products         ||--o{ product_identifiers : "GTIN / MPN"
    listings         ||--o{ price_history       : "tiene"
    page_fetches     ||--o| price_history       : "origina"
    listings         ||--o{ page_fetches        : "se descarga en"
    ingestion_runs   ||--o{ page_fetches        : "descarga"
    ingestion_runs   ||--o{ quality_results     : "valida"
    listings         ||--o{ match_candidates    : "candidato"
    products         ||--o{ match_candidates    : "candidato"
    users            ||--o{ price_alerts        : "sigue"
    listings         ||--o{ price_alerts        : "seguida por"
    products         ||--o{ price_alerts        : "seguido por"
    price_alerts     ||--o{ alert_events        : "dispara"
    price_history    ||--o{ alert_events        : "motiva"
```

## Conceptos clave

**Producto vs. publicación.** Un `product` es el objeto en abstracto ("polerón Nike Club Fleece gris, talla M"). Un `listing` es ese producto en una tienda concreta, identificado por su URL. El mismo producto puede tener publicaciones en varias tiendas: así se comparan precios. `listings.product_id` queda en `NULL` hasta que el proceso de *matching* encuentra a qué producto corresponde.

**Seguir = tener una alerta.** `price_alerts` cumple dos funciones: registra qué sigue cada usuario y con qué regla quiere que le avisen (`any_change`, `drop`, `below_target`). Si dos personas siguen la misma URL, existe **una sola** publicación y la página se descarga una vez.

**El historial solo crece.** `price_history` es una tabla de hechos *append-only*: nunca se actualiza un precio, se agrega una observación nueva. Mínimo, máximo y promedio se calculan con consultas (etapa 4), no se guardan.

## Cambios por migración

| Migración | Cambio |
|---|---|
| `0001` | Esquema inicial (raw, core, ops) |
| `0002` | `core.listings`: `brand`, `gtin`, `image_url` (para el matching entre tiendas). `raw.page_fetches`: `parsed_at`, `parser_version` (trazabilidad del reproceso) |
| `0003` | `core.price_history.card_price`: precio exclusivo con tarjeta de la tienda, con `CHECK (card_price <= price)` |
| `0004` | Cuentas: `core.users.password_hash`, `is_active`, `last_login_at` y la tabla `core.sessions`. Nuevo esquema **`analytics`** con vistas de último precio, precio diario, estadísticas y último cambio |

## Decisiones de diseño

| Decisión | Por qué |
|---|---|
| Guardar el HTML comprimido en `raw.page_fetches` | Si mejora el parser, se puede **reprocesar el historial completo** sin volver a pedir las páginas. Separa extracción de transformación. |
| `price_history.page_fetch_id` es `UNIQUE` | Hace la carga **idempotente**: reprocesar una página actualiza la misma fila en vez de duplicar precios. |
| `listings.url_normalized` es `UNIQUE` | La misma página con distintos `?utm=...` cuenta como una sola publicación. |
| Índice único parcial `(store_id, external_id)` | Si la tienda expone el SKU, detecta duplicados aunque las URL sean distintas. |
| Índice parcial `listings_due_idx` | El scheduler consulta "qué toca revisar" cada hora. El índice solo incluye las publicaciones revisables, así se mantiene pequeño. |
| Índice GIN trigram en `products.canonical_name` | Búsqueda por nombre tolerante a errores de tipeo (`ILIKE`, `%`). |
| `ops.alert_events` con `UNIQUE (alert_id, price_history_id)` | Garantiza que un aviso no se envíe dos veces aunque el pipeline se re-ejecute. |
| `list_price >= price` como `CHECK` | El precio "normal" tachado nunca puede ser menor que el de oferta: protege contra errores de parseo. |
| Restricciones en la base, no solo en Python | Si el pipeline tiene un bug, PostgreSQL igual rechaza el dato inválido. Los tests de `tests/test_constraints.py` lo comprueban. |
| `numeric(12,2)` para precios | Nunca `float` para dinero. Admite decimales para tiendas en USD aunque en CLP no se usen. |
