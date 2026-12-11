"""Fixtures compartidas.

Los tests usan una base aparte (TEST_DATABASE_URL). Al iniciar la sesión de
tests se baja y se vuelve a subir todo el esquema con Alembic, así cada corrida
parte limpia y de paso se prueba que las migraciones son reversibles.

Cada test corre dentro de una transacción que se revierte al terminar.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.exc import IntegrityError

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.exit("Define TEST_DATABASE_URL (ver .env.example)", returncode=2)
    if "test" not in (make_url(url).database or ""):
        pytest.exit("Por seguridad, el nombre de la base de tests debe contener 'test'", returncode=2)
    return url


def _alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = _test_database_url()
    cfg = _alembic_config(url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    eng = create_engine(url)
    yield eng
    eng.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        trans = connection.begin()
        yield connection
        trans.rollback()


DATA_TABLES = (
    "ops.alert_events, ops.quality_results, core.price_history, raw.page_fetches, ops.ingestion_runs, "
    "core.match_candidates, core.price_alerts, core.listings, core.product_identifiers, core.products, "
    "core.sessions, core.users, core.stores"
)


@pytest.fixture
def db(engine: Engine) -> Iterator[Engine]:
    """Para tests que hacen commit: deja las tablas vacías antes y después."""

    def wipe() -> None:
        with engine.begin() as connection:
            connection.execute(text(f"TRUNCATE {DATA_TABLES} RESTART IDENTITY CASCADE"))

    wipe()
    yield engine
    wipe()


def expect_violation(conn: Connection, sql: str, constraint: str) -> None:
    """Ejecuta `sql` esperando que falle por la restricción `constraint`."""
    savepoint = conn.begin_nested()
    with pytest.raises(IntegrityError) as exc_info:
        conn.execute(text(sql))
    savepoint.rollback()
    assert constraint in str(exc_info.value), f"Falló, pero no por {constraint}: {exc_info.value}"
