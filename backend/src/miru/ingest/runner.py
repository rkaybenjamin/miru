"""Orquestación de una ejecución de ingesta.

    1. Abre un registro en ops.ingestion_runs
    2. Reclama las publicaciones que toca revisar (scheduler)
    3. Descarga en paralelo: un hilo por dominio, en orden dentro de cada dominio
    4. Por cada página: guarda en raw y reprograma la publicación (1 transacción)
    5. Procesa las páginas descargadas: extrae, valida y carga precios (miru.process)
    6. Matching: asocia las publicaciones nuevas a su producto canónico (miru.match)
    7. Cierra el registro con el resumen

Las escrituras a la base las hace solo el hilo principal; los hilos solo
descargan. Así no se comparten conexiones entre hilos.
"""

import logging
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine

from miru.ingest import repository as repo
from miru.ingest.fetcher import Fetcher, FetchResult
from miru.ingest.policy import Outcome, classify, next_state
from miru.match.matcher import match_pending
from miru.process.processor import process_pending

log = logging.getLogger("miru.ingest")


@dataclass(frozen=True)
class RunSummary:
    run_id: int
    status: str
    due: int
    fetched_ok: int
    fetched_failed: int
    parsed_ok: int
    rejected: int
    seconds: float


def _utcnow() -> datetime:
    return datetime.now(UTC)


Fetched = tuple[repo.DueListing, FetchResult, datetime]


def _fetch_domain(fetcher: Fetcher, items: list[repo.DueListing]) -> list[Fetched]:
    """Descarga en orden las publicaciones de una misma tienda."""
    out: list[Fetched] = []
    for item in items:
        fetched_at = _utcnow()
        out.append((item, fetcher.fetch(item.url, item.domain), fetched_at))
    return out


def run_ingestion(
    engine: Engine,
    fetcher: Fetcher,
    *,
    trigger: str = "manual",
    batch_size: int = 50,
    lease_minutes: int = 15,
    max_failures: int = 5,
    blocked_after: int = 2,
    workers: int = 4,
    listing_ids: list[int] | None = None,
    now: Callable[[], datetime] = _utcnow,
) -> RunSummary:
    started = now()
    with engine.begin() as conn:
        run_id = repo.create_run(conn, trigger)
    log.info("Ejecución #%d iniciada (%s)", run_id, trigger)

    ok = failed = due_count = parsed = rejected = 0
    try:
        with engine.begin() as conn:
            due = repo.claim_due(conn, limit=batch_size, lease_minutes=lease_minutes, listing_ids=listing_ids)
            repo.set_run_due(conn, run_id, len(due))
        due_count = len(due)
        log.info("%d publicaciones por revisar", due_count)

        by_domain: dict[str, list[repo.DueListing]] = defaultdict(list)
        for item in due:
            by_domain[item.domain].append(item)

        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(by_domain) or 1))) as pool:
            futures = [pool.submit(_fetch_domain, fetcher, items) for items in by_domain.values()]
            for future in as_completed(futures):
                for item, result, fetched_at in future.result():
                    outcome = classify(result.http_status, result.error)
                    update = next_state(
                        outcome,
                        now=fetched_at,
                        interval_hours=item.check_interval_hours,
                        previous_failures=item.consecutive_failures,
                        max_failures=max_failures,
                        blocked_after=blocked_after,
                    )
                    with engine.begin() as conn:
                        repo.save_fetch(
                            conn, run_id=run_id, listing_id=item.id,
                            result=result, fetched_at=fetched_at, update=update,
                        )
                    if outcome is Outcome.SUCCESS:
                        ok += 1
                        log.info("✓ #%d %s %s (%d ms)",
                                 item.id, result.http_status, item.domain, result.elapsed_ms)
                    else:
                        failed += 1
                        log.warning("✗ #%d %s → %s (%s)", item.id, item.domain, update.status,
                                    result.error or f"HTTP {result.http_status}")

        processed = process_pending(engine, run_id=run_id, only_this_run=True)
        parsed, rejected = processed.parsed_ok, processed.rejected + processed.failed
        if parsed:
            match_pending(engine)

        if failed == 0 and rejected == 0:
            status = "success"
        elif parsed == 0 and due_count > 0:
            status = "failed"
        else:
            status = "partial"
        with engine.begin() as conn:
            repo.finish_run(conn, run_id, status=status, fetched_ok=ok, fetched_failed=failed, error=None)

    except Exception as exc:
        log.exception("La ejecución #%d falló", run_id)
        with engine.begin() as conn:
            repo.finish_run(conn, run_id, status="failed", fetched_ok=ok, fetched_failed=failed,
                            error=f"{type(exc).__name__}: {exc}"[:1000])
        raise

    seconds = (now() - started).total_seconds()
    log.info(
        "Ejecución #%d terminada: %s · %d descargadas · %d con error de descarga · "
        "%d precios cargados · %d rechazadas · %.1f s",
        run_id, status, ok, failed, parsed, rejected, seconds,
    )
    return RunSummary(run_id, status, due_count, ok, failed, parsed, rejected, seconds)
