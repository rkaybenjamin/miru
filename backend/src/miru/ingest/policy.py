"""Reglas de reintento y programación de revisiones.

Funciones puras (sin base de datos ni red): fáciles de probar y de explicar.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum


class Outcome(StrEnum):
    SUCCESS = "success"        # 2xx con contenido
    NOT_FOUND = "not_found"    # 404 / 410: el producto ya no existe
    BLOCKED = "blocked"        # 403 / 429: la tienda rechaza la lectura
    TRANSIENT = "transient"    # timeout, error de red, 5xx...: reintentar


def classify(http_status: int | None, network_error: str | None) -> Outcome:
    if network_error is not None or http_status is None:
        return Outcome.TRANSIENT
    if 200 <= http_status < 300:
        return Outcome.SUCCESS
    if http_status in (404, 410):
        return Outcome.NOT_FOUND
    if http_status in (401, 403, 429):
        return Outcome.BLOCKED
    return Outcome.TRANSIENT


@dataclass(frozen=True)
class ListingUpdate:
    status: str
    next_check_at: datetime
    consecutive_failures: int
    succeeded: bool


BASE_BACKOFF_MINUTES = 15


def backoff_minutes(failures: int, interval_hours: int) -> int:
    """15, 30, 60, 120... minutos, sin superar el intervalo normal del link."""
    minutes = BASE_BACKOFF_MINUTES * 2 ** max(failures - 1, 0)
    return min(minutes, interval_hours * 60)


def next_state(
    outcome: Outcome,
    *,
    now: datetime,
    interval_hours: int,
    previous_failures: int,
    max_failures: int,
    blocked_after: int = 2,
) -> ListingUpdate:
    """Decide el nuevo estado de una publicación después de intentar descargarla."""
    if outcome is Outcome.SUCCESS:
        return ListingUpdate("active", now + timedelta(hours=interval_hours), 0, True)

    if outcome is Outcome.NOT_FOUND:
        # Se deja de revisar. La fecha queda en el futuro, aunque no se usa.
        return ListingUpdate("not_found", now + timedelta(hours=interval_hours), previous_failures + 1, False)

    failures = previous_failures + 1
    # 401/403/429 seguidos: la tienda está rechazando la lectura; no tiene
    # sentido insistir tantas veces como con un error de red.
    if outcome is Outcome.BLOCKED and failures >= min(blocked_after, max_failures):
        return ListingUpdate("blocked", now + timedelta(hours=interval_hours), failures, False)
    if failures >= max_failures and outcome is Outcome.TRANSIENT:
        # Muchos errores seguidos: se sigue intentando, pero solo a su intervalo normal
        return ListingUpdate("error", now + timedelta(hours=interval_hours), failures, False)

    return ListingUpdate(
        "error",
        now + timedelta(minutes=backoff_minutes(failures, interval_hours)),
        failures,
        False,
    )
