"""Falabella (falabella.com).

Los precios del producto principal están como atributos del bloque de precios:
    data-internet-price="170.990"   ← internet
    data-normal-price="199.990"     ← normal (si hay oferta)
    data-cmr-price="159.990"        ← con tarjeta CMR (si hay)
El primero de cada tipo corresponde al producto principal; los siguientes
suelen ser de productos recomendados.
"""

import re
from dataclasses import replace

from miru.parse.adapters.common import money
from miru.parse.extract import Extracted

_ATTR = re.compile(r'data-(internet|normal|cmr|event)-price="([^"]+)"')


def adapt(html: str, base: Extracted) -> Extracted:
    found: dict[str, object] = {}
    for kind, raw in _ATTR.findall(html):
        if kind not in found:
            found[kind] = money(raw)

    internet = found.get("internet") or found.get("event") or base.price
    if internet is None:
        return base
    return replace(
        base,
        price=internet,
        list_price=found.get("normal") or base.list_price,
        card_price=found.get("cmr"),
        title=_clean_title(base.title),
    )


def _clean_title(title: str | None) -> str | None:
    if not title:
        return title
    return re.sub(r"\s*\|\s*Falabella.*$", "", title).strip() or title
