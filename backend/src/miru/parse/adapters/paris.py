"""Paris (paris.cl).

El JSON-LD publica varias ofertas sin decir cuál es cuál, por ejemplo
199.990 / 132.990 / 127.990. El precio internet está marcado en el HTML con
data-cnstrc-item-price; a partir de él:
    · la oferta más alta (si es mayor) es el precio normal
    · la más baja (si es menor) es el precio con Tarjeta Cencosud
"""

import json
import re
from dataclasses import replace

from miru.parse.adapters.common import money
from miru.parse.extract import Extracted

_INTERNET = re.compile(r'data-cnstrc-item-price="([\d.,]+)"')
_JSONLD = re.compile(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)


def _offer_prices(html: str) -> list:
    prices = []
    for block in _JSONLD.findall(html):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and node.get("@type") == "Product":
                offers = node.get("offers")
                for offer in offers if isinstance(offers, list) else [offers]:
                    if isinstance(offer, dict) and (p := money(offer.get("price"))):
                        prices.append(p)
    return prices


def adapt(html: str, base: Extracted) -> Extracted:
    offers = sorted(set(_offer_prices(html)))
    match = _INTERNET.search(html)
    internet = money(match.group(1)) if match else None

    if internet is None:
        if len(offers) < 2:
            return base
        # Sin la marca del HTML: con 3 ofertas, la del medio es internet; con 2, la menor
        internet = offers[1] if len(offers) >= 3 else offers[0]

    highest = offers[-1] if offers else None
    lowest = offers[0] if offers else None
    return replace(
        base,
        price=internet,
        list_price=highest if highest and highest > internet else None,
        card_price=lowest if lowest and lowest < internet else None,
    )
