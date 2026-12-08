"""Línea de comandos de miru.

    python -m miru db-check     → verifica conexión, migraciones y tablas
"""

import argparse
import logging
import sys

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from miru.config import get_settings
from miru.db import get_engine
from miru.logging_setup import setup_logging

log = logging.getLogger("miru.cli")

EXPECTED_TABLES = {
    "raw.page_fetches",
    "core.stores",
    "core.categories",
    "core.products",
    "core.product_identifiers",
    "core.listings",
    "core.price_history",
    "core.match_candidates",
    "core.users",
    "core.price_alerts",
    "ops.ingestion_runs",
    "ops.quality_results",
    "ops.alert_events",
}


def cmd_db_check(_args: argparse.Namespace) -> int:
    try:
        with get_engine().connect() as conn:
            version = conn.execute(text("SHOW server_version")).scalar_one()
            log.info("Conectado a PostgreSQL %s", version)

            revision = None
            if _has_alembic_table(conn):
                revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
            if revision is None:
                log.error("No hay migraciones aplicadas. Ejecuta: alembic upgrade head")
                return 1
            log.info("Migración aplicada: %s", revision)

            rows = conn.execute(
                text(
                    "SELECT table_schema || '.' || table_name FROM information_schema.tables "
                    "WHERE table_schema IN ('raw', 'core', 'ops')"
                )
            ).scalars()
            found = set(rows)
    except OperationalError as exc:
        log.error("No se pudo conectar a la base de datos: %s", exc.orig)
        return 1

    missing = EXPECTED_TABLES - found
    if missing:
        log.error("Faltan tablas: %s", ", ".join(sorted(missing)))
        return 1

    log.info("Las %d tablas esperadas existen:", len(EXPECTED_TABLES))
    for name in sorted(found & EXPECTED_TABLES):
        log.info("  · %s", name)
    return 0


def _has_alembic_table(conn) -> bool:
    return bool(conn.execute(text("SELECT to_regclass('public.alembic_version') IS NOT NULL")).scalar_one())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="miru", description="Pipeline de precios de miru")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("db-check", help="Verifica conexión, migraciones y tablas")
    check.set_defaults(func=cmd_db_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    setup_logging(get_settings().log_level)
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
