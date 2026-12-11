"""Cuentas: registro, inicio y cierre de sesión."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import Connection

from miru.api import queries as q
from miru.api.deps import SESSION_COOKIE, CurrentUser, current_user, get_conn, get_settings
from miru.api.schemas import Credentials, LoginInput, UserOut
from miru.api.security import hash_password, needs_rehash, new_session_token, token_hash, verify_password
from miru.config import Settings

router = APIRouter(prefix="/auth", tags=["cuentas"])


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "desconocido"


def _check_rate(request: Request) -> None:
    if not request.app.state.auth_limiter.hit(_client_key(request)):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Demasiados intentos. Espera unos minutos antes de volver a intentarlo",
        )


def _start_session(
    conn: Connection, response: Response, request: Request, settings: Settings, user_id: int
) -> None:
    token = new_session_token()
    conn.execute(
        q.CREATE_SESSION,
        {
            "user_id": user_id,
            "token_hash": token_hash(token),
            "expires_at": datetime.now(UTC) + timedelta(days=settings.session_days),
            "user_agent": (request.headers.get("user-agent") or "")[:300],
        },
    )
    conn.execute(q.MARK_LOGIN, {"id": user_id})
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 24 * 3600,
        httponly=True,                 # JavaScript no puede leerla
        secure=settings.cookie_secure,  # solo por HTTPS en producción
        samesite="lax",                # no viaja en formularios de otros sitios
        path="/",
    )


def _profile(conn: Connection, user_id: int, settings: Settings) -> UserOut:
    row = conn.execute(q.USER_PROFILE, {"id": user_id}).one()
    return UserOut(id=row.id, email=row.email, created_at=row.created_at,
                   links_count=row.links_count, links_limit=settings.max_links_per_user)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED,
             summary="Crear una cuenta (y quedar con la sesión iniciada)")
def register(
    body: Credentials,
    request: Request,
    response: Response,
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> UserOut:
    _check_rate(request)
    user_id = conn.execute(
        q.CREATE_USER, {"email": body.email, "password_hash": hash_password(body.password)}
    ).scalar_one_or_none()
    if user_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una cuenta con ese correo")
    _start_session(conn, response, request, settings, user_id)
    conn.commit()
    return _profile(conn, user_id, settings)


@router.post("/login", response_model=UserOut, summary="Iniciar sesión")
def login(
    body: LoginInput,
    request: Request,
    response: Response,
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> UserOut:
    _check_rate(request)
    user = conn.execute(q.USER_BY_EMAIL, {"email": body.email}).first()
    # verify_password se ejecuta aunque el usuario no exista: misma demora en ambos casos
    ok = verify_password(body.password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Correo o contraseña incorrectos")
    if needs_rehash(user.password_hash):
        conn.execute(q.SET_PASSWORD, {"id": user.id, "password_hash": hash_password(body.password)})
    request.app.state.auth_limiter.reset(_client_key(request))
    _start_session(conn, response, request, settings, user.id)
    conn.commit()
    return _profile(conn, user.id, settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Cerrar sesión")
def logout(request: Request, response: Response, conn: Connection = Depends(get_conn)) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        conn.execute(q.DELETE_SESSION, {"token_hash": token_hash(token)})
        conn.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=UserOut, summary="Usuario con la sesión iniciada")
def me(
    user: CurrentUser = Depends(current_user),
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> UserOut:
    return _profile(conn, user.id, settings)
