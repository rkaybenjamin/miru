"""Producto canónico: comparación entre tiendas e historial."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Connection

from miru.api import queries as q
from miru.api.deps import CurrentUser, current_user, get_conn
from miru.api.schemas import HistorySeries, PriceNow, PriceStats, ProductOut, StoreOffer
from miru.api.series import to_series

router = APIRouter(prefix="/products", tags=["productos"])


def _ensure_visible(conn: Connection, user_id: int, product_id: int) -> None:
    # Solo se ven productos en los que el usuario sigue al menos una tienda
    params = {"user_id": user_id, "product_id": product_id}
    visible = conn.execute(q.USER_CAN_SEE_PRODUCT, params).scalar_one()
    if not visible:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Producto no encontrado")


@router.get("/{product_id}", response_model=ProductOut, summary="Comparación entre tiendas")
def get_product(product_id: int, user: CurrentUser = Depends(current_user),
                conn: Connection = Depends(get_conn)) -> ProductOut:
    _ensure_visible(conn, user.id, product_id)
    product = conn.execute(q.PRODUCT, {"id": product_id}).one()
    offers = [
        StoreOffer(
            listing_id=r.listing_id, store=r.store, url=r.url, title=r.title, status=r.status,
            position=r.position, following=r.following,
            now=PriceNow(price=r.price, list_price=r.list_price, card_price=r.card_price,
                         currency=r.currency, in_stock=r.in_stock, observed_at=r.observed_at),
            stats=PriceStats(min_price=r.min_price, max_price=r.max_price, avg_price=r.avg_price,
                             days_observed=r.days_observed),
        )
        for r in conn.execute(q.PRODUCT_OFFERS, {"product_id": product_id, "user_id": user.id})
    ]
    prices = [o.now.price for o in offers if o.now.price is not None and o.status == "active"]
    return ProductOut(
        id=product.id, name=product.canonical_name, brand=product.brand, image_url=product.image_url,
        best_price=min(prices) if prices else None, worst_price=max(prices) if prices else None,
        offers=offers,
    )


@router.get("/{product_id}/history", response_model=list[HistorySeries],
            summary="Historial diario por tienda (para el gráfico)")
def product_history(
    product_id: int,
    days: int = Query(90, ge=1, le=730),
    user: CurrentUser = Depends(current_user),
    conn: Connection = Depends(get_conn),
) -> list[HistorySeries]:
    _ensure_visible(conn, user.id, product_id)
    return to_series(conn.execute(q.PRODUCT_HISTORY, {"product_id": product_id, "days": days}))
