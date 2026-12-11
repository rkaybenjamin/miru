"""Dependencias de FastAPI: configuración, conexión a la base y usuario actual."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import Connection, Engine

from miru.api import queries as q
from miru.api.security import token_hash
from miru.config import Settings

SESSION_COOKIE = "miru_session"


@dataclass(frozen=True)
class CurrentUser:
    id: int
    email: str


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


def get_conn(engine: Engine = Depends(get_engine)) -> Iterator[Connection]:
    """Una transacción por request: commit si todo sale bien, rollback si hay error.

    Los endpoints que escriben llaman a conn.commit() antes de responder, para
    que el cambio ya esté guardado cuando el cliente reciba la respuesta (y
    antes de que corra cualquier tarea en segundo plano).
    """
    with engine.connect() as conn:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def current_user(
    request: Request,
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Inicia sesión para continuar")
    row = conn.execute(q.SESSION_USER, {"token_hash": token_hash(token)}).first()
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tu sesión expiró. Vuelve a iniciar sesión")

    # Sesión deslizante: si se usó hace más de un día, se extiende
    now = datetime.now(UTC)
    if now - row.last_seen_at > timedelta(days=1):
        conn.execute(
            q.TOUCH_SESSION,
            {"id": row.session_id, "expires_at": now + timedelta(days=settings.session_days)},
        )
    return CurrentUser(id=row.user_id, email=row.email)
