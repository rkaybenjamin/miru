from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import text

from miru.api.app import create_app
from miru.api.deps import SESSION_COOKIE
from miru.api.security import token_hash
from tests.api.conftest import PASSWORD, make_settings, register


def test_register_starts_a_session(client):
    user = register(client)
    assert user["email"] == "ana@correo.cl"
    assert user["links_count"] == 0 and user["links_limit"] == 30

    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "ana@correo.cl"


def test_cookie_is_http_only_and_lax(client):
    r = client.post("/auth/register", json={"email": "ana@correo.cl", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_email_is_normalized(client):
    assert register(client, email="  Ana@Correo.CL ")["email"] == "ana@correo.cl"


def test_duplicate_email_is_rejected(client, new_client):
    register(client)
    other = new_client()
    r = other.post("/auth/register", json={"email": "ANA@correo.cl", "password": PASSWORD})
    assert r.status_code == 409


def test_short_password_and_bad_email(client):
    assert (
        client.post("/auth/register", json={"email": "ana@correo.cl", "password": "corta"}).status_code == 422
    )
    assert (
        client.post("/auth/register", json={"email": "sin-arroba", "password": PASSWORD}).status_code == 422
    )


def test_password_is_hashed_with_argon2(client, db):
    register(client)
    with db.connect() as conn:
        stored = conn.execute(text("SELECT password_hash FROM core.users")).scalar_one()
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_session_token_is_stored_hashed(client, db):
    register(client)
    token = client.cookies.get(SESSION_COOKIE)
    with db.connect() as conn:
        stored = conn.execute(text("SELECT token_hash FROM core.sessions")).scalar_one()
    assert stored != token
    assert stored == token_hash(token)


def test_login_logout(client, new_client):
    register(client)
    browser = new_client()

    assert (
        browser.post("/auth/login", json={"email": "ana@correo.cl", "password": "otra-clave"}).status_code
        == 401
    )
    assert (
        browser.post("/auth/login", json={"email": "nadie@correo.cl", "password": PASSWORD}).status_code
        == 401
    )

    r = browser.post("/auth/login", json={"email": "Ana@Correo.cl", "password": PASSWORD})
    assert r.status_code == 200
    assert browser.get("/auth/me").status_code == 200

    assert browser.post("/auth/logout").status_code == 204
    assert browser.get("/auth/me").status_code == 401
    assert client.get("/auth/me").status_code == 200  # la otra sesión sigue viva


def test_wrong_password_and_unknown_email_give_the_same_message(client, new_client):
    register(client)
    b = new_client()
    wrong = b.post("/auth/login", json={"email": "ana@correo.cl", "password": "otra-clave"}).json()
    unknown = b.post("/auth/login", json={"email": "nadie@correo.cl", "password": PASSWORD}).json()
    assert wrong == unknown


def test_expired_session_is_rejected(client, db):
    register(client)
    with db.begin() as conn:
        conn.execute(
            text("UPDATE core.sessions SET created_at = :t - interval '31 days', expires_at = :t"),
            {"t": datetime.now(UTC) - timedelta(seconds=1)},
        )
    assert client.get("/auth/me").status_code == 401


def test_cli_user_without_password_cannot_login(client, db):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO core.users (email) VALUES ('cli@correo.cl')"))
    r = client.post("/auth/login", json={"email": "cli@correo.cl", "password": PASSWORD})
    assert r.status_code == 401


def test_too_many_attempts_are_blocked(db):
    app = create_app(settings=make_settings(auth_attempts_per_window=3), engine=db)
    with TestClient(app) as c:
        codes = [
            c.post("/auth/login", json={"email": "x@correo.cl", "password": "nada-nada"}).status_code
            for _ in range(4)
        ]
    assert codes == [401, 401, 401, 429]


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"
