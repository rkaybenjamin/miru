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
| 0 | Base: Docker, PostgreSQL, modelo de datos, migraciones, CI | ✅ |
| 1 | Ingesta de links: scheduler, descarga, raw layer, registro de ejecuciones | ⏳ |
| 2 | Parsing, limpieza, calidad y carga incremental | |
| 3 | Adaptadores por tienda y matching entre tiendas | |
| 4 | API REST (FastAPI) | |
| 5 | Interfaz web | |
| 6 | Automatización (GitHub Actions) y alertas por correo | |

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
│   │   ├── db/                  # conexión
│   │   └── cli.py               # python -m miru <comando>
│   └── tests/
└── .github/workflows/ci.yml     # tests en cada push
```

## Documentación

- [Modelo de datos y decisiones de diseño](docs/data_model.md)
