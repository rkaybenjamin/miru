# miru: contexto para Claude

miru sigue precios de productos a partir de links de tiendas online. Cada usuario tiene su cuenta, pega links y miru revisa los precios cada cierto tiempo, guarda el historial, compara el mismo producto entre tiendas y (desde la etapa 6) avisa por correo.

Es un proyecto de **ingeniería de datos** para mostrar en entrevistas de práctica. Cada decisión técnica debe poder explicarse y defenderse. No agregar tecnologías solo para que se vean bien.

## Quién trabaja aquí

- El dueño del proyecto usa **Windows + PowerShell + Docker Desktop** y escribe en español. Responder en español y dar los comandos en PowerShell.
- Todo corre en Docker. No asumir Python ni Node instalados en Windows.

## Estructura

```
backend/            Python 3.12: pipeline, API y CLI
  src/miru/
    ingest/         scheduler, descarga (urllib), capa raw, política de reintentos
    parse/          lectura de HTML: JSON-LD, meta, adaptadores por tienda (ripley, paris, falabella)
    quality/        validaciones de calidad (error = se rechaza, warning = se carga marcado)
    process/        raw -> core, carga idempotente
    match/          mismo producto en varias tiendas (GTIN o similitud de nombre)
    api/            FastAPI: cuentas (Argon2id + cookie de sesión), items, productos
    cli.py          comandos: python -m miru <comando>
  migrations/       Alembic; el SQL de cada migración vive en migrations/sql/
  tests/            unit/, integration/, api/ (usan la base miru_test)
frontend/           Next.js 16 + React 19 + TypeScript + Tailwind 4 + Recharts
docs/               data_model.md, pipeline.md, api.md, web.md
docker-compose.yml  db (Postgres 16), api (:8000), web (:3000), backend (perfil cli)
```

Capas de la base: `raw` (HTML comprimido), `core` (modelo normalizado), `ops` (ejecuciones, calidad, alertas), `analytics` (vistas).

## Comandos (PowerShell, en la raíz del proyecto)

```powershell
docker compose build api backend web     # "backend" está en un perfil: hay que nombrarlo
docker compose up -d                     # base + API + web
docker compose run --rm backend pytest   # tests
docker compose run --rm backend ruff check src tests migrations
docker compose run --rm backend python -m miru run        # revisar precios pendientes
docker compose run --rm backend python -m miru process --all
docker compose run --rm backend alembic upgrade head
docker compose logs -f api               # logs
```

Web: http://localhost:3000. API: http://localhost:8000/docs.

## Reglas

**Tiendas y scraping**
- No implementar evasión anti-bot: nada de suplantar huellas TLS o de navegador, navegadores headless para engañar filtros, proxies ni saltarse CAPTCHAs.
- Si una tienda bloquea (403/429 o muro de login), el link queda `blocked` y se informa. El plan para esas tiendas es una extensión de navegador (más adelante).

**Seguridad**
- Nunca subir secretos (.env, claves, contraseñas). Si una página de prueba trae claves de terceros, reemplazarlas por `REDACTED_...` antes de guardarla.
- Nunca pedir contraseñas por chat. Las contraseñas se ingresan con `python -m miru set-password` (usa getpass).

**Código**
- Antes de dar algo por terminado: `pytest` y `ruff check src tests migrations` deben pasar. En el frontend, `npm run typecheck` y `npm run build`.
- SQL explícito con SQLAlchemy Core (`text()`), no ORM.
- Cambios a la base siempre con una migración nueva (SQL en `migrations/sql/` más su archivo en `versions/`). No editar migraciones ya subidas.
- Carga idempotente: reprocesar lo mismo no debe duplicar datos.
- El precio que se compara entre tiendas es el **precio internet**. El precio con tarjeta se muestra, pero no se usa para decidir cuál es más barato.

**Documentación**
- Sin emojis en README ni en docs. En la tabla de etapas se usa "Listo" y "-".
- Al terminar una etapa: actualizar el README (tabla de etapas y cómo correrla) y el doc que corresponda.

**Diseño (web)**
- Fuente Montserrat (incluida en `frontend/app/fonts`), fondo gris muy claro y café medio como acento. Los colores están en `frontend/app/globals.css` (`@theme`).
- Textos simples y directos, sin tono publicitario.

**Git**
- Rama `main`. El CI (GitHub Actions) corre los tests del backend y el build del frontend en cada push.
- Mensajes de commit en español, describiendo qué cambió.

## Estado

Etapas 0 a 5 listas: base de datos, ingesta, parsing y calidad, adaptadores y matching, API con cuentas, interfaz web.

**Siguiente: etapa 6.** Que miru funcione sin el PC del dueño:
- Postgres en la nube (Neon o Supabase).
- GitHub Actions cada hora: `python -m miru run --trigger schedule`.
- API en Render o Fly y web en Vercel, con `COOKIE_SECURE=true`.
- Alertas por correo vía SMTP con la cuenta Gmail creada para miru. Usar `ops.alert_events` para no mandar el mismo aviso dos veces, y no avisar de un precio marcado como sospechoso hasta que se confirme.
- Revisar si las tiendas bloquean las IPs de la nube.

Pendiente después: extensión de navegador para tiendas que bloquean; revisar la API de Mercado Libre.
