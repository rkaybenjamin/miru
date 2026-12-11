import os

import pytest
from fastapi.testclient import TestClient

from miru.api.app import create_app
from miru.config import Settings
from tests.support.http_server import serve

PASSWORD = "una-clave-segura"


def make_settings(**overrides) -> Settings:
    base = dict(
        database_url=os.environ["TEST_DATABASE_URL"],
        allow_private_urls=True,  # los tests usan un servidor en 127.0.0.1
        cookie_secure=False,
        auth_attempts_per_window=1000,
        manual_check_cooldown_minutes=0,
        fetch_per_domain_delay_seconds=0,
        fetch_timeout_seconds=2,
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def settings():
    return make_settings()


@pytest.fixture
def app(db, settings):
    return create_app(settings=settings, engine=db)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def new_client(app):
    """Fábrica de clientes: cada uno tiene sus propias cookies (otro navegador)."""
    clients = []

    def make():
        c = TestClient(app)
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.close()


def register(client, email="ana@correo.cl", password=PASSWORD):
    r = client.post("/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture(scope="module")
def shop():
    with serve() as url:
        yield url
