"""Adaptadores por tienda.

El lector genérico (JSON-LD + metaetiquetas) funciona en casi todas las
tiendas, pero no sabe distinguir los tres precios de las multitiendas
chilenas (normal / internet / con tarjeta). Un adaptador toma lo que leyó el
lector genérico y lo corrige o completa con datos propios de esa tienda.

Agregar una tienda = escribir una función adapt(html, base) -> Extracted y
registrarla aquí. El resto del pipeline no cambia.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal

from miru.parse.adapters import falabella, paris, ripley
from miru.parse.extract import Extracted

log = logging.getLogger("miru.parse")

Adapter = Callable[[str, Extracted], Extracted]

# dominio (o sufijo de dominio) → (nombre, función)
REGISTRY: dict[str, tuple[str, Adapter]] = {
    "ripley.cl": ("ripley", ripley.adapt),
    "paris.cl": ("paris", paris.adapt),
    "falabella.com": ("falabella", falabella.adapt),
}


def adapter_name_for(domain: str) -> str | None:
    found = _lookup(domain)
    return found[0] if found else None


def _lookup(domain: str) -> tuple[str, Adapter] | None:
    d = domain.lower()
    for suffix, entry in REGISTRY.items():
        if d == suffix or d.endswith("." + suffix):
            return entry
    return None


def apply_adapter(domain: str, html: str, base: Extracted) -> Extracted:
    """Aplica el adaptador de la tienda. Si falla, se queda con el resultado genérico."""
    found = _lookup(domain)
    if found is None:
        return base
    name, adapt = found
    try:
        result = adapt(html, base)
    except Exception:  # noqa: BLE001 — un adaptador roto no debe botar la lectura genérica
        log.exception("El adaptador %s falló; se usa el lector genérico", name)
        return base
    return sanitize_prices(replace(result, adapter=name))


def sanitize_prices(p: Extracted) -> Extracted:
    """Mantiene la relación normal > internet > tarjeta."""
    list_price, card_price = p.list_price, p.card_price
    if p.price is None:
        return replace(p, list_price=None, card_price=None)
    if list_price is not None and list_price <= p.price:
        list_price = None
    if card_price is not None and not (Decimal("0") < card_price < p.price):
        card_price = None
    return replace(p, list_price=list_price, card_price=card_price)
