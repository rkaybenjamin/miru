"""Utilidades compartidas por los adaptadores."""

import json
import re
from decimal import Decimal

from miru.parse.price import parse_price

_NEXT_DATA = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def next_data(html: str) -> dict | None:
    """Datos de una página Next.js (<script id="__NEXT_DATA__">)."""
    match = _NEXT_DATA.search(html)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def dig(data, *keys):
    """data["a"]["b"]["c"] sin explotar si falta algo."""
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def money(value) -> Decimal | None:
    """Como parse_price, pero 0 / "" significan "no hay precio"."""
    return parse_price(value)
