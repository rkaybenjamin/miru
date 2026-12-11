# miru

Pega el link de un producto de cualquier tienda online y miru revisa su precio automáticamente, guarda el historial y te avisa por correo cuando cambia.

Por dentro es un **pipeline de datos**: extracción periódica, capa *raw*, limpieza, validación de calidad, carga incremental en PostgreSQL y análisis en SQL.

```
 Links de usuarios          Raw layer               Parsing y limpieza          Core              Servicio
┌──────────────────┐     ┌────────────────────┐     ┌─────────────────────┐     ┌──────────────┐    ┌─────────┐
│ Scheduler: elige │     │ HTML comprimido +  │     │ Adaptador por tienda│     │ products     │    │ FastAPI │──▶ Next.js
│ links a revisar  │───▶ │ status HTTP +      │───▶ │ → JSON-LD → meta →  │──▶  │ listings     │──▶ │         │
│ (next_check_at)  │     │ run_id             │     │ selectores          │  ▲  │ price_history│    └─────────┘
└──────────────────┘     └────────────────────┘     └──────────┬──────────┘  │  └──────────────┘
                                                               └─ Data Quality ┘ → Alertas por correo
                  GitHub Actions cada hora: fetch → raw → parse → quality → load → match → alertas
```

## Stack

Python 3.12 · PostgreSQL 16 · SQLAlchemy 2 · Alembic · pandas · FastAPI · Next.js + TypeScript + Tailwind + Recharts · Docker Compose · GitHub Actions

## Estado

| Etapa | Contenido | Estado |
|---|---|---|
| 0 | Base: Docker, PostgreSQL, modelo de datos, migraciones, CI | Listo |
| 1 | Ingesta de links: scheduler, descarga, raw layer, registro de ejecuciones | Listo |
| 2 | Parsing, limpieza, calidad y carga incremental | Listo |
| 3 | Adaptadores por tienda y matching entre tiendas | Listo |
| 4 | API REST (FastAPI) con cuentas de usuario | Listo |
| 5 | Interfaz web (Next.js) | Listo |
| 6 | Automatización (GitHub Actions) y alertas por correo | - |

## Cómo ejecutarlo (Windows)

**Requisitos:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) abierto y [Git](https://git-scm.com/download/win). No necesitas instalar Python ni PostgreSQL: todo corre en contenedores.

Abre **PowerShell** en la carpeta del proyecto:

```powershell
# 1. Crear tu archivo de configuración
Copy-Item .env.example .env

# 2. Levantar PostgreSQL
docker compose up -d db

# 3. Crear las tablas
docker compose run --rm backend alembic upgrade head

# 4. Verificar
docker compose run --rm backend python -m miru db-check

# 5. Correr los tests
docker compose run --rm backend pytest -v
```

La primera vez, el paso 3 tarda un par de minutos porque construye la imagen de Python.

**Resultado esperado del paso 4:**

```
INFO    miru.cli · Conectado a PostgreSQL 16.x
INFO    miru.cli · Migración aplicada: 0001
INFO    miru.cli · Las 13 tablas esperadas existen:
...
```

**Resultado esperado del paso 5:** todos los tests en verde (`passed`).

### Web y API

```powershell
# Primera vez después de actualizar. Se nombran los servicios porque
# "backend" está en un perfil y un build sin nombres lo omite.
docker compose build api backend web

# Levantar la base, la API y la web
docker compose up -d
```

- **La web:** http://localhost:3000 (crear cuenta, pegar links, ver precios y comparaciones). Detalle en [docs/web.md](docs/web.md).
- **La API:** http://localhost:8000/docs (probar cada endpoint desde el navegador). Detalle en [docs/api.md](docs/api.md).

La web se recarga sola al guardar cambios en `frontend/`. La primera carga de cada página tarda unos segundos porque Next.js la compila en ese momento.

### Seguir productos y ejecutar la ingesta

```powershell
# Seguir un producto (cambia el link y el correo)
docker compose run --rm backend python -m miru add-link "https://www.falabella.com/falabella-cl/product/..." --email tu@correo.cl

# Opciones: --interval 1|3|6|12|24 (horas, por defecto 6)
#           --rule any_change|drop|below_target  --target 19990

# Descargar lo que toca revisar y cargar los precios
docker compose run --rm backend python -m miru run

# Último precio de cada publicación
docker compose run --rm backend python -m miru prices

# En qué tienda está más barato cada producto
docker compose run --rm backend python -m miru compare

# Cruces entre tiendas por confirmar, y cómo confirmarlos o descartarlos
docker compose run --rm backend python -m miru matches
docker compose run --rm backend python -m miru match-accept 1
docker compose run --rm backend python -m miru match-reject 1

# Estado de cada publicación (programación, fallos)
docker compose run --rm backend python -m miru listings

# Validaciones de calidad que más fallan
docker compose run --rm backend python -m miru quality

# Últimas ejecuciones
docker compose run --rm backend python -m miru runs

# Reprocesar TODO el historial desde la capa raw (sin volver a descargar)
docker compose run --rm backend python -m miru process --all
```

Después de `run`, cada publicación queda programada para su próxima revisión: si ejecutas `run` de nuevo de inmediato, no hay nada que descargar (`0 publicaciones por revisar`). Así funcionará el cron de la etapa 6.

Para ver las páginas guardadas en la capa raw:

```powershell
docker compose exec db psql -U miru -d miru -c "SELECT id, listing_id, http_status, parse_status, length(body_gzip) AS bytes_gzip, elapsed_ms, error FROM raw.page_fetches ORDER BY id DESC LIMIT 10;"
```

### Comandos útiles

```powershell
# Abrir una consola SQL
docker compose exec db psql -U miru -d miru

# Dentro de psql:  \dn  (schemas)   \dt core.*  (tablas)   \d core.listings  (detalle)   \q  (salir)

# Apagar (los datos se conservan)
docker compose down

# Borrar todo y partir de cero
docker compose down -v
```

### Problemas comunes

| Síntoma | Solución |
|---|---|
| `port is already allocated` en el paso 2 | Ya tienes algo usando el puerto 5432. Cambia `DB_PORT=5433` en `.env`. |
| `error during connect` / `cannot find the file specified` | Docker Desktop no está abierto. Ábrelo y espera a que diga *Engine running*. |
| `database "miru_test" does not exist` al correr tests | El volumen se creó antes de existir el script que crea esa base. Ejecuta `docker compose down -v` y repite desde el paso 2. |

## Estructura

La parte web vive en `frontend/` (Next.js + TypeScript + Tailwind + Recharts):

```
frontend/
├── app/
│   ├── login/page.tsx          # entrar / crear cuenta
│   ├── page.tsx                # mis productos: pegar link + lista
│   ├── productos/[id]/page.tsx # detalle: gráfico, comparación, alerta
│   ├── fonts/                  # Montserrat incluida (licencia OFL)
│   └── globals.css             # sistema de diseño (colores, tipografía)
├── components/                 # piezas reutilizables
├── lib/                        # cliente de la API, formatos, sesión
└── next.config.ts              # /api/... → FastAPI
```

El backend:

```
miru/
├── docker-compose.yml
├── .env.example
├── docker/postgres-init/        # crea la base de tests
├── docs/
│   └── data_model.md            # modelo de datos y decisiones de diseño
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── migrations/
│   │   ├── sql/                 # DDL en SQL plano
│   │   └── versions/            # migraciones de Alembic
│   ├── src/miru/
│   │   ├── config.py            # variables de entorno
│   │   ├── logging_setup.py
│   │   ├── urls.py              # validación y normalización de links
│   │   ├── db/                  # conexión
│   │   ├── ingest/              # etapa 1: extracción
│   │   │   ├── policy.py        # estados, reintentos y backoff (funciones puras)
│   │   │   ├── fetcher.py       # descarga con timeout, límite de tamaño y pausa por tienda
│   │   │   ├── repository.py    # SQL: alta de links, scheduler, raw layer, ejecuciones
│   │   │   └── runner.py        # orquesta una ejecución
│   │   ├── parse/               # etapa 2: transformación
│   │   │   ├── html_doc.py      # lectura liviana del HTML
│   │   │   ├── extract.py       # lector genérico (JSON-LD → metaetiquetas)
│   │   │   ├── adapters/        # etapa 3: Ripley, Paris, Falabella (normal / internet / tarjeta)
│   │   │   ├── blocking.py      # detección de bloqueos silenciosos
│   │   │   ├── gtin.py          # validación de códigos de barras
│   │   │   └── price.py         # "$12.990", "1.299,99"… → Decimal
│   │   ├── quality/checks.py    # validaciones de calidad
│   │   ├── process/             # etapa 2: carga raw → core
│   │   │   ├── repository.py
│   │   │   └── processor.py
│   │   ├── api/                 # etapa 4: API REST (FastAPI)
│   │   │   ├── app.py           # create_app(): routers, CORS, errores
│   │   │   ├── routers/         # auth, items (mis productos), products (comparación)
│   │   │   ├── security.py      # Argon2, tokens de sesión, límite de intentos
│   │   │   ├── queries.py       # SQL (lee de las vistas analytics)
│   │   │   └── schemas.py       # validación de entrada y salida
│   │   ├── match/               # etapa 3: mismo producto en distintas tiendas
│   │   │   ├── normalize.py     # nombres → palabras clave, puntaje de similitud
│   │   │   ├── matcher.py       # GTIN → automático → revisión → nuevo
│   │   │   └── repository.py
│   │   └── cli.py               # python -m miru <comando>
│   └── tests/
│       ├── api/                 # API de punta a punta (cuentas, aislamiento entre usuarios)
│       ├── unit/                # sin base de datos
│       ├── integration/         # PostgreSQL + servidor HTTP local
│       ├── fixtures/pages/      # páginas reales para probar el lector
│       └── support/
└── .github/workflows/ci.yml     # tests en cada push
```

## Documentación

- [Modelo de datos y decisiones de diseño](docs/data_model.md)
- [Pipeline: cómo funciona cada etapa](docs/pipeline.md)
- [API: endpoints, seguridad y decisiones](docs/api.md)
- [Web: pantallas, diseño y decisiones](docs/web.md)
