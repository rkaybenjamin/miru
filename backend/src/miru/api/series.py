"""Filas de precio diario → series por tienda, listas para un gráfico."""

from collections.abc import Iterable

from miru.api.schemas import HistoryPoint, HistorySeries


def to_series(rows: Iterable) -> list[HistorySeries]:
    series: dict[int, HistorySeries] = {}
    for r in rows:
        s = series.setdefault(r.listing_id, HistorySeries(listing_id=r.listing_id, store=r.store, points=[]))
        s.points.append(
            HistoryPoint(day=r.day, price=r.price, card_price=r.card_price, list_price=r.list_price)
        )
    return list(series.values())
