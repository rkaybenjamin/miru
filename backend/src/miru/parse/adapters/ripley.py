"""Ripley (simple.ripley.cl).

El JSON-LD trae solo el precio internet. Los tres precios están en los datos
de Next.js (__NEXT_DATA__) del producto principal:

    product.parentpricestock.price = {
        "master": {"valueNumber": 189990},   ← normal
        "sale":   {"valueNumber": 129990},   ← internet
        "ripley": {"valueNumber": 119990},   ← con Tarjeta Ripley (0 si no hay)
    }
"""

from dataclasses import replace

from miru.parse.adapters.common import dig, money, next_data
from miru.parse.extract import Extracted


def _price_block(product: dict) -> dict | None:
    block = dig(product, "parentpricestock", "price")
    if isinstance(block, dict):
        return block
    for variant in product.get("variants") or []:
        if isinstance(variant, dict) and isinstance(variant.get("price"), dict):
            return variant["price"]
    return None


def _value(block: dict, key: str):
    item = block.get(key)
    if not isinstance(item, dict):
        return None
    return money(item.get("valueNumber", item.get("value_number")))


def adapt(html: str, base: Extracted) -> Extracted:
    data = next_data(html)
    product = dig(data, "props", "pageProps", "detailProps", "data", "product")
    if not isinstance(product, dict):
        return base
    block = _price_block(product)
    if block is None:
        return base

    internet = _value(block, "sale") or base.price
    return replace(
        base,
        price=internet,
        list_price=_value(block, "master"),
        card_price=_value(block, "ripley"),
    )
