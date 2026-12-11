from sqlalchemy import text

from miru.cli import EXPECTED_TABLES


def test_all_tables_exist(conn):
    rows = conn.execute(
        text(
            "SELECT table_schema || '.' || table_name FROM information_schema.tables "
            "WHERE table_schema IN ('raw', 'core', 'ops')"
        )
    ).scalars()
    assert set(rows) == EXPECTED_TABLES


def test_alembic_at_head(conn):
    assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0004"


def test_categories_seeded(conn):
    slugs = set(conn.execute(text("SELECT slug FROM core.categories")).scalars())
    assert {"ropa", "calzado", "tecnologia", "otros"} <= slugs


def test_trigram_extension_enabled(conn):
    assert conn.execute(text("SELECT count(*) FROM pg_extension WHERE extname = 'pg_trgm'")).scalar_one() == 1


def test_scheduler_query_uses_partial_index(conn):
    # Con la tabla vacía el planner preferiría un seq scan; lo desactivamos para
    # comprobar que el índice parcial calza con la consulta del scheduler.
    conn.execute(text("SET LOCAL enable_seqscan = off"))
    plan = "\n".join(
        conn.execute(
            text(
                "EXPLAIN SELECT id FROM core.listings "
                "WHERE status IN ('pending', 'active', 'error') AND next_check_at <= now() "
                "ORDER BY next_check_at LIMIT 50"
            )
        ).scalars()
    )
    assert "listings_due_idx" in plan
