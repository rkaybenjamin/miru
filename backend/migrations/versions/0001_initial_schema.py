"""Esquema inicial: capas raw, core y ops.

El DDL vive en migrations/sql/ como SQL plano para que sea fácil de leer y
revisar. Esta migración solo lo ejecuta.

Revision ID: 0001
Revises:
"""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(filename: str) -> None:
    sql = (SQL_DIR / filename).read_text(encoding="utf-8")
    # no_parameters: el driver recibe el script tal cual (varias sentencias, sin placeholders)
    op.get_bind().execution_options(no_parameters=True).exec_driver_sql(sql)


def upgrade() -> None:
    _run("0001_initial_schema.sql")


def downgrade() -> None:
    _run("0001_initial_schema_down.sql")
