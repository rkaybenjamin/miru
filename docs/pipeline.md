# Pipeline

## Etapa 1 · Ingesta

```
python -m miru run
   │
   ├─ 1. ops.ingestion_runs  ← nueva ejecución (status = running)
   │
   ├─ 2. Scheduler: reclama lo que toca revisar
   │       SELECT … WHERE next_check_at <= now() FOR UPDATE SKIP LOCKED
   │       y corre next_check_at 15 min hacia adelante ("lease")
   │
   ├─ 3. Descarga en paralelo
   │       un hilo por tienda · en orden dentro de cada tienda · pausa entre páginas
   │
   ├─ 4. Por cada página, en una transacción:
   │       · raw.page_fetches ← HTML comprimido, status HTTP, tiempo, sha256
   │       · core.listings    ← nuevo estado y próxima revisión
   │
   └─ 5. ops.ingestion_runs ← status final y contadores
```

### Decisiones

**Reclamar con `FOR UPDATE SKIP LOCKED` y un *lease*.** Si dos ejecuciones corren al mismo tiempo (por ejemplo, el cron y una ejecución manual), cada una toma filas distintas en vez de bloquearse o duplicar trabajo. El *lease* resuelve el caso en que el proceso muere a mitad de camino: las publicaciones reclamadas vuelven a estar disponibles cuando vencen los 15 minutos. No hace falta un proceso aparte que las "libere".

**Los hilos solo descargan; la base la escribe el hilo principal.** Evita compartir conexiones entre hilos y mantiene cada escritura en una transacción corta y atómica: o se guarda la página *y* se reprograma la publicación, o ninguna de las dos cosas.

**Un hilo por tienda.** Dentro de una misma tienda las páginas se piden una a la vez, con una pausa entre ellas (`FETCH_PER_DOMAIN_DELAY_SECONDS`). Varias tiendas se descargan en paralelo. Así la ejecución es rápida sin cargar a ningún sitio con muchas solicitudes simultáneas.

**El descargador nunca lanza excepciones.** Un timeout o un error de conexión también son datos: quedan en `raw.page_fetches.error` y cuentan en las estadísticas de la ejecución.

**Solo librería estándar para descargar (`urllib`).** Las necesidades son simples (GET, redirecciones, timeout, gzip) y así no se agrega una dependencia.

### Estados de una publicación

| Resultado | Nuevo estado | Próxima revisión |
|---|---|---|
| 2xx | `active` | dentro de su intervalo (1, 3, 6, 12 o 24 h) |
| 404 / 410 | `not_found` | no se vuelve a revisar |
| 401 / 403 / 429 | `error` → `blocked` al 5.º fallo seguido | backoff; luego se detiene |
| timeout, red, 5xx | `error` | backoff: 15 min, 30, 60, 120… (máximo: su intervalo) |

Un éxito reinicia el contador de fallos.

### Qué queda en `raw.page_fetches`

| Columna | Para qué |
|---|---|
| `body_gzip` | HTML comprimido (solo en respuestas 2xx). Es lo que la etapa 2 va a leer. |
| `content_sha256` | Huella del HTML: permite detectar páginas idénticas sin descomprimirlas. |
| `parse_status` | `pending` = falta extraer el precio · `skipped` = no hay nada que procesar. |
| `http_status`, `error`, `elapsed_ms` | Diagnóstico: qué tiendas fallan, cuáles son lentas. |

## Etapa 2 · Transformación, calidad y carga

```
raw.page_fetches (parse_status = pending)
   │
   ├─ 1. Descomprimir el HTML
   ├─ 2. Lector genérico ─── JSON-LD (schema.org Product) ──┐
   │                    └─── metaetiquetas (respaldo) ──────┴─→ nombre, precio, precio normal,
   │                                                            moneda, stock, marca, SKU, GTIN, imagen
   ├─ 3. ¿Sin datos de producto? → ¿es un login / captcha? (bloqueo silencioso)
   ├─ 4. Validaciones de calidad ──→ ops.quality_results (todas, pasen o no)
   │
   ├─ pasa  → core.price_history (upsert) · core.listings (título, marca, SKU…) · parse_status = parsed
   └─ falla → se retira cualquier precio previo de esa página · listing = blocked / error · parse_status = rejected
```

`python -m miru run` hace la descarga y este procesamiento en la misma ejecución.
`python -m miru process --all` reprocesa **todo el historial** desde la capa raw, sin volver a descargar.

### Validaciones

| Validación | Severidad | Qué revisa |
|---|---|---|
| `not_blocked_page` | error | La página no es un login, captcha o verificación |
| `price_present` | error | Se encontró un precio |
| `price_in_range` | error | Mayor que cero y dentro del rango de `numeric(12,2)` |
| `currency_valid` | error | Código de 3 letras |
| `currency_present` | warning | Si falta, se asume la moneda de la publicación (CLP) |
| `currency_expected` | warning | La moneda es la esperada |
| `list_price_plausible` | warning | El precio "normal" no es absurdo (más de 10× el actual se descarta) |
| `price_change_plausible` | warning | Cambio de más de ±70 % respecto del último precio confiable → **sospechoso** |
| `clp_without_decimals` | warning | Un precio en CLP con decimales suele ser un error de lectura |

**Error** = el precio no se carga. **Warning** = se carga y queda registrado.

### Precios sospechosos

Una caída de 90 % de una revisión a otra puede ser una oferta real o una página que cargó mal. El precio se carga con `is_suspicious = true` y **no** se usa como referencia para la siguiente comparación. Si la revisión siguiente **repite el mismo precio**, se confirma: las dos observaciones dejan de ser sospechosas. Así, en la etapa 6, las alertas por correo se mandan solo con precios confirmados.

### Idempotencia y reproceso

- `price_history.page_fetch_id` es `UNIQUE`: procesar dos veces la misma página **actualiza** su fila, no crea otra.
- Los resultados de calidad de una página se **reemplazan** al reprocesarla, no se acumulan.
- Si una página que antes se aceptaba ahora se rechaza (por ejemplo, porque mejoró la detección de bloqueos), su precio se **retira** del historial.
- `raw.page_fetches.parser_version` registra con qué versión del lector se procesó cada página.

### Bloqueos

| Tipo | Cómo se detecta | Resultado |
|---|---|---|
| Explícito (Shopify) | HTTP 401/403/429 | `error` al primero, `blocked` al segundo seguido |
| Silencioso (Mercado Libre) | HTTP 200, pero sin datos de producto y con señales de login/captcha | `blocked` |

## Etapa 3 · Adaptadores por tienda y matching

### Tres precios por observación

Las multitiendas chilenas publican hasta tres precios para el mismo producto:

| Columna | Qué es | Ejemplo (AirPods 4 en Ripley) |
|---|---|---|
| `list_price` | Precio "normal", tachado | $189.990 |
| `price` | Internet / oferta: **lo que paga cualquier persona** | $129.990 |
| `card_price` | Exclusivo con la tarjeta de la tienda (Ripley, CMR, Cencosud…) | $119.990 |

Las comparaciones entre tiendas usan siempre `price`. Comparar el precio con tarjeta de una tienda contra el precio internet de otra sería engañoso.

### Adaptadores

El lector genérico encuentra *un* precio. Un adaptador sabe dónde publica cada tienda los otros dos:

| Tienda | Dónde están los precios |
|---|---|
| Ripley | Datos de Next.js (`__NEXT_DATA__`): `price.master` / `sale` / `ripley` |
| Paris | `data-cnstrc-item-price` marca el precio internet; las ofertas del JSON-LD dan normal y tarjeta |
| Falabella | Atributos `data-internet-price`, `data-normal-price`, `data-cmr-price` |

Reglas:
- Se eligen por dominio (`miru/parse/adapters/__init__.py`). Agregar una tienda es una función nueva más una línea en el registro.
- **Si un adaptador falla** (por ejemplo, porque la tienda cambió su HTML), se usa el resultado del lector genérico y queda registrado en el log. La lectura nunca se pierde por culpa de un adaptador.
- El campo `parser` del historial dice qué se usó: `jsonld`, `meta`, `jsonld+ripley`…

### Limpieza de códigos de barras

Falabella publica `"gtin13": "null"`, la palabra *null* como texto. Un GTIN mal leído es peor que no tener GTIN, porque uniría productos distintos. Por eso un GTIN solo se acepta si tiene 8, 12, 13 o 14 dígitos **y su dígito verificador es correcto**. Los UPC de 12 dígitos se normalizan a 13.

### Matching entre tiendas

```
publicación con precio, sin producto
   │
   ├─ 1. ¿GTIN conocido? ─────────────────────────────→ mismo producto (seguro)
   ├─ 2. Productos candidatos: misma marca, sin otra publicación de la misma tienda,
   │     ordenados por similitud trigram (pg_trgm)
   ├─ 3. Puntaje del nombre (sin tildes, marca ni palabras de relleno)
   │        ≥ 0,85  → mismo producto (automático)
   │     0,60–0,85  → candidato "pending": lo confirma una persona
   │        < 0,60  → producto nuevo
```

**Puntaje:** promedio entre Jaccard (penaliza palabras de más) y contención (tolera nombres cortos). Si ambos nombres tienen números (modelo, capacidad, talla) y no comparten ninguno, el puntaje se reduce a la mitad: *AirPods 4* no es *AirPods Pro 2*.

| Tienda | Nombre | Palabras clave | Resultado |
|---|---|---|---|
| Ripley | AUDIFONOS INALAMBRICOS APPLE AIRPODS 4 - BLANCO | airpods, 4, blanco | producto nuevo |
| Falabella | AUDÍFONOS INALÁMBRICOS APPLE AIRPODS 4 COLOR BLANCO NUEVOS | airpods, 4, blanco | automático (1,00) |
| Paris | Apple AirPods 4 | airpods, 4 | revisión (0,83) |

**Por qué hay revisión humana:** un falso positivo (unir dos productos distintos) arruina la comparación de precios. Uno negativo solo deja dos productos separados. Ante la duda, el sistema pregunta (`python -m miru matches`) en vez de adivinar.
