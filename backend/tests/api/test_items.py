"""Productos seguidos: de punta a punta con la API, PostgreSQL y un servidor HTTP local."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from miru.api.app import create_app
from tests.api.conftest import make_settings, register


def follow(client, url, **extra):
    return client.post("/me/items", json={"url": url, **extra})


def test_requires_login(client):
    assert client.get("/me/items").status_code == 401
    assert client.post("/me/items", json={"url": "https://tienda.cl/p"}).status_code == 401


def test_paste_a_link_and_get_its_price(client, shop):
    register(client)

    r = follow(client, f"{shop}/ok", interval_hours=12)

    assert r.status_code == 201
    created = r.json()
    assert created["status"] == "pending"
    # La primera revisión corrió en segundo plano: el precio ya está
    item = client.get(f"/me/items/{created['id']}").json()
    assert item["status"] == "active"
    assert Decimal(item["now"]["price"]) == Decimal("19990")
    assert item["now"]["currency"] == "CLP"
    assert item["title"] == "Poleron gris"
    assert item["check_interval_hours"] == 12
    assert item["product"]["stores"] == 1
    assert client.get("/auth/me").json()["links_count"] == 1


def test_list_only_shows_my_items(client, new_client, shop):
    register(client)
    follow(client, f"{shop}/ok?a=1")
    other = new_client()
    register(other, email="beto@correo.cl")
    follow(other, f"{shop}/ok?b=2")
    follow(other, f"{shop}/ok?c=3")

    assert len(client.get("/me/items").json()) == 1
    assert len(other.get("/me/items").json()) == 2


def test_cannot_touch_someone_elses_item(client, new_client, shop):
    register(client)
    mine = follow(client, f"{shop}/ok").json()["id"]
    intruder = new_client()
    register(intruder, email="intruso@correo.cl")

    assert intruder.get(f"/me/items/{mine}").status_code == 404
    assert intruder.patch(f"/me/items/{mine}", json={"rule": "drop"}).status_code == 404
    assert intruder.delete(f"/me/items/{mine}").status_code == 404
    assert intruder.post(f"/me/items/{mine}/check").status_code == 404
    assert client.get(f"/me/items/{mine}").status_code == 200


def test_same_link_two_users_is_downloaded_once(client, new_client, shop, db):
    register(client)
    follow(client, f"{shop}/ok?utm_source=ig")
    other = new_client()
    register(other, email="beto@correo.cl")
    follow(other, f"{shop}/ok")
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.listings")).scalar_one() == 1
        assert conn.execute(text("SELECT count(*) FROM core.price_alerts")).scalar_one() == 2


def test_invalid_link(client):
    register(client)
    r = follow(client, "ftp://algo")
    assert r.status_code == 422
    assert "http" in r.json()["detail"]


def test_links_limit(db, shop):
    app = create_app(settings=make_settings(max_links_per_user=2), engine=db)
    with TestClient(app) as c:
        register(c)
        assert follow(c, f"{shop}/ok?n=1").status_code == 201
        assert follow(c, f"{shop}/ok?n=2").status_code == 201
        r = follow(c, f"{shop}/ok?n=3")
    assert r.status_code == 409
    assert "máximo de 2" in r.json()["detail"]


def test_update_alert_rule(client, shop):
    register(client)
    item = follow(client, f"{shop}/ok").json()["id"]

    assert client.patch(f"/me/items/{item}", json={"rule": "below_target"}).status_code == 422
    r = client.patch(f"/me/items/{item}", json={"rule": "below_target", "target_price": 15990})
    assert r.status_code == 200
    assert r.json()["rule"] == "below_target"
    assert Decimal(r.json()["target_price"]) == Decimal("15990")

    r = client.patch(f"/me/items/{item}", json={"is_active": False})
    assert r.json()["is_active"] is False
    assert r.json()["rule"] == "below_target"  # lo que no se envía no cambia


def test_new_item_with_target_requires_price(client, shop):
    register(client)
    assert follow(client, f"{shop}/ok", rule="below_target").status_code == 422
    assert follow(client, f"{shop}/ok", rule="below_target", target_price=9990).status_code == 201


def test_unfollow_pauses_listing_only_when_nobody_follows_it(client, new_client, shop, db):
    register(client)
    mine = follow(client, f"{shop}/ok").json()["id"]
    other = new_client()
    register(other, email="beto@correo.cl")
    theirs = follow(other, f"{shop}/ok").json()["id"]

    def status():
        with db.connect() as conn:
            return conn.execute(text("SELECT status FROM core.listings")).scalar_one()

    assert client.delete(f"/me/items/{mine}").status_code == 204
    assert status() == "active"  # Beto la sigue
    assert other.delete(f"/me/items/{theirs}").status_code == 204
    assert status() == "paused"  # nadie: se deja de revisar
    follow(client, f"{shop}/ok")
    assert status() in ("pending", "active")  # al volver a seguirla, se reactiva


def test_check_now_cooldown(db, shop):
    app = create_app(settings=make_settings(manual_check_cooldown_minutes=10), engine=db)
    with TestClient(app) as c:
        register(c)
        item = follow(c, f"{shop}/ok").json()["id"]  # recién revisado al seguirlo
        r = c.post(f"/me/items/{item}/check")
    assert r.status_code == 429


def test_check_now(client, shop):
    register(client)
    item = follow(client, f"{shop}/ok").json()["id"]
    assert client.post(f"/me/items/{item}/check").status_code == 202


def test_blocked_store_cannot_be_checked(client, shop, db):
    register(client)
    item = follow(client, f"{shop}/403").json()["id"]
    client.post(f"/me/items/{item}/check")  # segundo 403 seguido → bloqueada
    got = client.get(f"/me/items/{item}").json()
    assert got["status"] == "blocked"
    assert got["now"]["price"] is None
    assert client.post(f"/me/items/{item}/check").status_code == 409


@pytest.mark.parametrize("days", [0, 1000])
def test_history_days_validation(client, shop, days):
    register(client)
    item = follow(client, f"{shop}/ok").json()["id"]
    assert client.get(f"/me/items/{item}/history?days={days}").status_code == 422


def test_item_history(client, shop):
    register(client)
    item = follow(client, f"{shop}/ok").json()["id"]
    [series] = client.get(f"/me/items/{item}/history").json()
    assert series["store"] == "127.0.0.1"
    assert [Decimal(p["price"]) for p in series["points"]] == [Decimal("19990")]
