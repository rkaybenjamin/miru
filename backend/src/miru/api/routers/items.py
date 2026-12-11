"""Productos que sigue cada usuario."""

import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy import Connection, Engine

from miru.api import queries as q
from miru.api.deps import CurrentUser, current_user, get_conn, get_settings
from miru.api.schemas import (
    HistorySeries,
    Item,
    ItemUpdate,
    LastChange,
    NewItem,
    PriceNow,
    PriceStats,
    ProductRef,
)
from miru.api.series import to_series
from miru.config import Settings
from miru.ingest import repository as ingest_repo
from miru.ingest.fetcher import Fetcher
from miru.ingest.runner import run_ingestion
from miru.urls import InvalidUrlError, parse_product_url, store_name_from_domain

log = logging.getLogger("miru.api")

router = APIRouter(prefix="/me/items", tags=["mis productos"])


def to_item(r) -> Item:
    product = None
    if r.product_id is not None:
        product = ProductRef(
            id=r.product_id, name=r.product_name, stores=r.product_stores or 1,
            best_price=r.product_best_price,
            is_best_here=r.price is not None and r.product_best_price is not None
            and r.price <= r.product_best_price,
        )
    return Item(
        id=r.id, listing_id=r.listing_id, url=r.url, title=r.title, store=r.store,
        image_url=r.image_url, brand=r.brand, status=r.status,
        check_interval_hours=r.check_interval_hours, last_checked_at=r.last_checked_at,
        rule=r.rule, target_price=r.target_price, is_active=r.is_active, created_at=r.created_at,
        now=PriceNow(price=r.price, list_price=r.list_price, card_price=r.card_price,
                     currency=r.currency, in_stock=r.in_stock, observed_at=r.observed_at),
        stats=PriceStats(min_price=r.min_price, max_price=r.max_price, avg_price=r.avg_price,
                         days_observed=r.days_observed),
        last_change=LastChange(previous_price=r.previous_price, change_pct=r.change_pct,
                               changed_at=r.changed_at) if r.previous_price is not None else None,
        product=product,
    )


def _get_item(conn: Connection, user_id: int, item_id: int) -> Item:
    row = conn.execute(q.USER_ITEM, {"user_id": user_id, "item_id": item_id}).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No sigues ese producto")
    return to_item(row)


def check_now(engine: Engine, settings: Settings, listing_id: int) -> None:
    """Tarea en segundo plano: descarga, procesa y cruza una publicación puntual."""
    fetcher = Fetcher(
        user_agent=settings.fetch_user_agent,
        timeout_seconds=settings.fetch_timeout_seconds,
        max_bytes=settings.fetch_max_bytes,
        per_domain_delay_seconds=0,
    )
    try:
        run_ingestion(
            engine, fetcher, trigger="api", listing_ids=[listing_id],
            lease_minutes=settings.run_lease_minutes, max_failures=settings.max_consecutive_failures,
            blocked_after=settings.blocked_after_failures, workers=1,
        )
    except Exception:  # noqa: BLE001 — queda registrado en ops.ingestion_runs y en el log
        log.exception("Falló la revisión inmediata de la publicación %d", listing_id)


@router.get("", response_model=list[Item], summary="Productos que sigo")
def list_items(user: CurrentUser = Depends(current_user), conn: Connection = Depends(get_conn)) -> list[Item]:
    return [to_item(r) for r in conn.execute(q.USER_ITEMS, {"user_id": user.id})]


@router.post("", response_model=Item, status_code=status.HTTP_201_CREATED,
             summary="Seguir un producto a partir de su link")
def add_item(
    body: NewItem,
    background: BackgroundTasks,
    request: Request,
    user: CurrentUser = Depends(current_user),
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> Item:
    count = conn.execute(q.COUNT_USER_ITEMS, {"user_id": user.id}).scalar_one()
    if count >= settings.max_links_per_user:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Llegaste al máximo de {settings.max_links_per_user} productos. "
            "Deja de seguir alguno para agregar otro",
        )
    try:
        url, normalized, domain = parse_product_url(body.url, allow_private=settings.allow_private_urls)
    except InvalidUrlError as exc:
        raise HTTPException(422, str(exc)) from exc

    added = ingest_repo.add_link(
        conn, url=url, url_normalized=normalized, domain=domain, store_name=store_name_from_domain(domain),
        email=user.email, interval_hours=body.interval_hours, rule=body.rule, target_price=body.target_price,
    )
    conn.commit()
    item = _get_item(conn, user.id, added.alert_id)
    if item.last_checked_at is None:
        # Primera lectura en segundo plano: la respuesta no espera a la tienda
        background.add_task(check_now, request.app.state.engine, settings, added.listing_id)
    return item


@router.get("/{item_id}", response_model=Item, summary="Detalle de un producto que sigo")
def get_item(item_id: int, user: CurrentUser = Depends(current_user),
             conn: Connection = Depends(get_conn)) -> Item:
    return _get_item(conn, user.id, item_id)


@router.patch("/{item_id}", response_model=Item, summary="Cambiar la alerta de un producto")
def update_item(
    item_id: int,
    body: ItemUpdate,
    user: CurrentUser = Depends(current_user),
    conn: Connection = Depends(get_conn),
) -> Item:
    current = _get_item(conn, user.id, item_id)
    rule = body.rule or current.rule
    target_given = "target_price" in body.model_fields_set
    target = body.target_price if target_given else current.target_price
    if rule == "below_target" and target is None:
        raise HTTPException(422,
                            "La regla 'below_target' necesita un precio objetivo")
    conn.execute(q.UPDATE_ITEM, {
        "item_id": item_id, "user_id": user.id, "rule": body.rule,
        "set_target": target_given, "target_price": body.target_price, "is_active": body.is_active,
    })
    conn.commit()
    return _get_item(conn, user.id, item_id)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Dejar de seguir")
def delete_item(item_id: int, user: CurrentUser = Depends(current_user),
                conn: Connection = Depends(get_conn)) -> None:
    listing_id = conn.execute(q.DELETE_ITEM, {"item_id": item_id, "user_id": user.id}).scalar_one_or_none()
    if listing_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No sigues ese producto")
    conn.execute(q.PAUSE_IF_ORPHAN, {"listing_id": listing_id})
    conn.commit()


@router.post("/{item_id}/check", status_code=status.HTTP_202_ACCEPTED,
             summary="Revisar el precio ahora (en segundo plano)")
def check_item(
    item_id: int,
    background: BackgroundTasks,
    request: Request,
    user: CurrentUser = Depends(current_user),
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> dict:
    row = conn.execute(q.ITEM_LISTING, {"item_id": item_id, "user_id": user.id}).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No sigues ese producto")
    if row.status in ("blocked", "not_found", "paused"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta tienda no permite revisar este producto ahora")
    cooldown = timedelta(minutes=settings.manual_check_cooldown_minutes)
    if row.last_checked_at and datetime.now(UTC) - row.last_checked_at < cooldown:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Ya se revisó hace poco. Intenta de nuevo en unos minutos")
    background.add_task(check_now, request.app.state.engine, settings, row.id)
    return {"detail": "Revisión en curso"}


@router.get("/{item_id}/history", response_model=list[HistorySeries], summary="Historial diario de precios")
def item_history(
    item_id: int,
    days: int = Query(90, ge=1, le=730),
    user: CurrentUser = Depends(current_user),
    conn: Connection = Depends(get_conn),
) -> list[HistorySeries]:
    row = conn.execute(q.ITEM_LISTING, {"item_id": item_id, "user_id": user.id}).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No sigues ese producto")
    return to_series(conn.execute(q.LISTING_HISTORY, {"listing_id": row.id, "days": days}))


