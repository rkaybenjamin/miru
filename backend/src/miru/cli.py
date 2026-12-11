"""Línea de comandos de miru.

    python -m miru db-check                  → verifica conexión, migraciones y tablas
    python -m miru add-link URL --email X    → empieza a seguir un producto
    python -m miru run                       → descarga lo que toca y carga los precios
    python -m miru process [--all]           → procesa páginas pendientes (--all: reprocesa todo)
    python -m miru prices                    → último precio de cada publicación
    python -m miru compare                   → en qué tienda está más barato cada producto
    python -m miru matches                   → cruces entre tiendas por confirmar
    python -m miru match-accept ID / match-reject ID
    python -m miru set-password EMAIL        → crea la cuenta o le asigna contraseña
    python -m miru quality                   → validaciones que más fallan
    python -m miru runs                      → últimas ejecuciones
    python -m miru listings                  → publicaciones y su estado
"""

import argparse
import getpass
import logging
import re
import sys
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from miru.config import get_settings
from miru.db import get_engine
from miru.ingest import repository as repo
from miru.ingest.fetcher import Fetcher
from miru.ingest.runner import run_ingestion
from miru.logging_setup import setup_logging
from miru.match import repository as match_repo
from miru.match.matcher import CandidateError, accept_candidate, match_pending, reject_candidate
from miru.process import repository as process_repo
from miru.process.processor import process_pending
from miru.urls import InvalidUrlError, parse_product_url, store_name_from_domain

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
    "core.sessions",
    "ops.ingestion_runs",
    "ops.quality_results",
    "ops.alert_events",
}


# ── db-check ───────────────────────────────────────────────────────────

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


# ── add-link ───────────────────────────────────────────────────────────

def cmd_add_link(args: argparse.Namespace) -> int:
    if args.rule == "below_target" and args.target is None:
        log.error("La regla below_target necesita --target (precio objetivo)")
        return 2
    try:
        url, normalized, domain = parse_product_url(args.url)
    except InvalidUrlError as exc:
        log.error("Link inválido: %s", exc)
        return 2

    with get_engine().begin() as conn:
        added = repo.add_link(
            conn,
            url=url,
            url_normalized=normalized,
            domain=domain,
            store_name=store_name_from_domain(domain),
            email=args.email,
            interval_hours=args.interval,
            rule=args.rule,
            target_price=args.target,
        )
    verb = "Nueva publicación" if added.created else "Publicación existente"
    log.info("%s #%d (%s), alerta #%d para %s", verb, added.listing_id, domain, added.alert_id, args.email)
    log.info("Se descargará en la próxima ejecución: python -m miru run")
    return 0


# ── run ────────────────────────────────────────────────────────────────

def cmd_run(args: argparse.Namespace) -> int:
    s = get_settings()
    fetcher = Fetcher(
        user_agent=s.fetch_user_agent,
        timeout_seconds=s.fetch_timeout_seconds,
        max_bytes=s.fetch_max_bytes,
        per_domain_delay_seconds=s.fetch_per_domain_delay_seconds,
    )
    summary = run_ingestion(
        get_engine(),
        fetcher,
        trigger=args.trigger,
        batch_size=args.limit or s.run_batch_size,
        lease_minutes=s.run_lease_minutes,
        max_failures=s.max_consecutive_failures,
        blocked_after=s.blocked_after_failures,
        workers=s.fetch_workers,
    )
    log.info("Estado: %s. Detalle con: python -m miru prices", summary.status)
    # Que algunas tiendas fallen es un resultado normal, no un error del programa
    return 0


# ── process ────────────────────────────────────────────────────────────

def cmd_process(args: argparse.Namespace) -> int:
    engine = get_engine()
    with engine.begin() as conn:
        run_id = repo.create_run(conn, "reprocess")
        if args.all:
            reset = process_repo.reset_for_reprocess(conn)
            log.info("Reprocesando todo: %d páginas vuelven a 'pending'", reset)
    result = process_pending(engine, run_id=run_id, only_this_run=False)
    match_pending(engine)
    status = "success" if result.rejected == 0 and result.failed == 0 else "partial"
    with engine.begin() as conn:
        repo.finish_run(conn, run_id, status=status, fetched_ok=0, fetched_failed=0, error=None)
    log.info("Ejecución #%d (reproceso): %d precios cargados · %d rechazadas · %d con error",
             run_id, result.parsed_ok, result.rejected, result.failed)
    return 0


# ── prices / quality ───────────────────────────────────────────────────

def _money(value) -> str:
    return "—" if value is None else "$" + f"{value:,.0f}".replace(",", ".")


def cmd_prices(_args: argparse.Namespace) -> int:
    with get_engine().connect() as conn:
        rows = conn.execute(process_repo.LATEST_PRICES).all()
    _print_table(
        ["#", "tienda", "estado", "precio", "normal", "tarjeta", "stock", "obs.", "leído", "producto"],
        [[r.id, r.domain, r.status, _money(r.price) + (" ⚠" if r.is_suspicious else ""),
          _money(r.list_price), _money(r.card_price), {True: "sí", False: "no"}.get(r.in_stock, "—"),
          r.observations,
          r.observed_at, r.title[:45]] for r in rows],
    )
    return 0


def cmd_compare(_args: argparse.Namespace) -> int:
    with get_engine().connect() as conn:
        rows = conn.execute(match_repo.COMPARE).all()
    if not rows:
        log.info("Todavía no hay productos con precio")
        return 0
    current = None
    for r in rows:
        if r.product_id != current:
            current = r.product_id
            spread = r.worst_price - r.best_price
            extra = f" · diferencia {_money(spread)}" if r.stores > 1 else ""
            print(f"\n▸ {r.canonical_name}  ({r.stores} {'tiendas' if r.stores > 1 else 'tienda'}{extra})")
        medal = "★" if r.position == 1 and r.stores > 1 else " "
        card = f"  · con tarjeta {_money(r.card_price)}" if r.card_price else ""
        normal = f"  · normal {_money(r.list_price)}" if r.list_price else ""
        print(f"   {medal} {r.domain:<22} {_money(r.price):>10}{card}{normal}")
    pending = 0
    with get_engine().connect() as conn:
        pending = len(conn.execute(match_repo.PENDING_CANDIDATES).all())
    if pending:
        print(f"\n{pending} cruce(s) por confirmar: python -m miru matches")
    return 0


def cmd_match(_args: argparse.Namespace) -> int:
    match_pending(get_engine())
    return 0


def cmd_matches(_args: argparse.Namespace) -> int:
    with get_engine().connect() as conn:
        rows = conn.execute(match_repo.PENDING_CANDIDATES).all()
    if not rows:
        log.info("No hay cruces pendientes de revisión")
        return 0
    for r in rows:
        print(f"\n#{r.id}  similitud {float(r.score):.0%}")
        print(f"   {r.domain:<20} {r.listing_title}")
        print(f"   ¿es el mismo que?    {r.product_name}  ({r.product_stores})")
    print("\nConfirma con:  python -m miru match-accept ID")
    print("Descarta con:  python -m miru match-reject ID")
    return 0


def _review(args: argparse.Namespace, action, verb: str) -> int:
    try:
        action(get_engine(), args.id)
    except CandidateError as exc:
        log.error("%s", exc)
        return 2
    log.info("Cruce #%d %s", args.id, verb)
    return 0


def cmd_match_accept(args: argparse.Namespace) -> int:
    return _review(args, accept_candidate, "confirmado")


def cmd_match_reject(args: argparse.Namespace) -> int:
    return _review(args, reject_candidate, "descartado: la publicación queda como producto propio")


def cmd_quality(_args: argparse.Namespace) -> int:
    with get_engine().connect() as conn:
        rows = conn.execute(process_repo.FAILED_CHECKS).all()
    if not rows:
        log.info("Ninguna validación ha fallado")
        return 0
    _print_table(
        ["validación", "severidad", "veces", "última vez", "última tienda"],
        [[r.check_name, r.severity, r.times, r.last_seen, r.last_store] for r in rows],
    )
    return 0


# ── runs / listings ────────────────────────────────────────────────────

def _fmt(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        return value.astimezone().strftime("%d-%m %H:%M")
    return str(value)


def _print_table(headers: list[str], rows: list[list]) -> None:
    cells = [[_fmt(v) for v in row] for row in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h) for i, h in enumerate(headers)]
    print("  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)))
    print("  ".join("─" * w for w in widths))
    for r in cells:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)))


def cmd_runs(args: argparse.Namespace) -> int:
    with get_engine().connect() as conn:
        rows = conn.execute(repo.RECENT_RUNS, {"limit": args.limit}).all()
    _print_table(
        ["#", "origen", "estado", "inicio", "seg", "por revisar", "descargadas", "error descarga",
         "precios", "rechazadas", "detalle"],
        [[r.id, r.trigger, r.status, r.started_at, r.seconds, r.listings_due, r.fetched_ok,
          r.fetched_failed, r.parsed_ok, r.rejected, (r.error or "")[:40]] for r in rows],
    )
    return 0


def cmd_listings(_args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    with get_engine().connect() as conn:
        rows = conn.execute(repo.LISTINGS_OVERVIEW).all()
    _print_table(
        ["#", "tienda", "estado", "cada", "fallos", "última revisión", "próxima", "descargas", "url"],
        [[r.id, r.domain, r.status, f"{r.check_interval_hours} h", r.consecutive_failures,
          r.last_checked_at, "ahora" if r.next_check_at <= now else r.next_check_at, r.fetches,
          r.url[:60]] for r in rows],
    )
    return 0


# ── set-password ───────────────────────────────────────────────────────

SET_PASSWORD_SQL = text("""
    INSERT INTO core.users (email, password_hash) VALUES (:email, :hash)
    ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash
    RETURNING (xmax = 0) AS created
""")


def cmd_set_password(args: argparse.Namespace) -> int:
    from miru.api.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, hash_password

    email = args.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        log.error("El correo no es válido")
        return 2
    password = getpass.getpass("Contraseña nueva: ")
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        log.error("La contraseña debe tener entre %d y %d caracteres",
                  MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH)
        return 2
    if getpass.getpass("Repítela: ") != password:
        log.error("Las contraseñas no coinciden")
        return 2
    with get_engine().begin() as conn:
        params = {"email": email, "hash": hash_password(password)}
        created = conn.execute(SET_PASSWORD_SQL, params).scalar_one()
    verb = "Cuenta creada para" if created else "Contraseña asignada a"
    log.info("%s %s. Ya puede iniciar sesión.", verb, email)
    return 0


# ── Parser ─────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="miru", description="Pipeline de precios de miru")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("db-check", help="Verifica conexión, migraciones y tablas")
    p.set_defaults(func=cmd_db_check)

    p = sub.add_parser("add-link", help="Empieza a seguir el producto de un link")
    p.add_argument("url")
    p.add_argument("--email", required=True, help="A quién avisar")
    p.add_argument("--interval", type=int, default=6, choices=[1, 3, 6, 12, 24],
                   help="Horas entre revisiones")
    p.add_argument("--rule", default="any_change", choices=["any_change", "drop", "below_target"])
    p.add_argument("--target", type=float, help="Precio objetivo (para below_target)")
    p.set_defaults(func=cmd_add_link)

    p = sub.add_parser("run", help="Descarga las publicaciones que toca revisar")
    p.add_argument("--limit", type=int, help="Máximo de publicaciones en esta ejecución")
    p.add_argument("--trigger", default="manual", choices=["manual", "schedule"])
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("process", help="Extrae y carga precios de las páginas pendientes")
    p.add_argument("--all", action="store_true", help="Reprocesa TODAS las páginas guardadas en raw")
    p.set_defaults(func=cmd_process)

    p = sub.add_parser("prices", help="Último precio de cada publicación")
    p.set_defaults(func=cmd_prices)

    p = sub.add_parser("compare", help="En qué tienda está más barato cada producto")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("match", help="Asocia publicaciones sin producto a su producto canónico")
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("matches", help="Cruces entre tiendas pendientes de confirmar")
    p.set_defaults(func=cmd_matches)

    p = sub.add_parser("match-accept", help="Confirma un cruce (mismo producto)")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_match_accept)

    p = sub.add_parser("match-reject", help="Descarta un cruce (son productos distintos)")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_match_reject)

    p = sub.add_parser("set-password", help="Crea una cuenta o le asigna contraseña")
    p.add_argument("email")
    p.set_defaults(func=cmd_set_password)

    p = sub.add_parser("quality", help="Validaciones de calidad que más fallan")
    p.set_defaults(func=cmd_quality)

    p = sub.add_parser("runs", help="Últimas ejecuciones del pipeline")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(func=cmd_runs)

    p = sub.add_parser("listings", help="Publicaciones seguidas y su estado")
    p.set_defaults(func=cmd_listings)

    return parser


def main(argv: list[str] | None = None) -> int:
    setup_logging(get_settings().log_level)
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
