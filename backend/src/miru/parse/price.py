"""Interpretación de textos de precio, en formatos de distintos países."""

import re
from decimal import Decimal, InvalidOperation

_NUMBER = re.compile(r"\d[\d.,]*")


def parse_price(value: object) -> Decimal | None:
    """Convierte un precio a Decimal.

        "$12.990"   → 12990      (CLP: punto como separador de miles)
        "1.299,99"  → 1299.99    (formato europeo)
        "1,299.99"  → 1299.99    (formato EE. UU.)
        "67990.0"   → 67990.0
        29990       → 29990
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            d = Decimal(str(value))
        except InvalidOperation:
            return None
        return d if d.is_finite() and d > 0 else None

    compact = re.sub(r"\s", "", str(value))
    match = _NUMBER.search(compact)
    if not match:
        return None
    s = match.group(0).rstrip(".,")

    last_dot, last_comma = s.rfind("."), s.rfind(",")
    if last_dot >= 0 and last_comma >= 0:
        dec = "." if last_dot > last_comma else ","
        thou = "," if dec == "." else "."
        normalized = s.replace(thou, "").replace(dec, ".")
    elif last_dot >= 0 or last_comma >= 0:
        sep = "." if last_dot >= 0 else ","
        parts = s.split(sep)
        # Varios separadores, o exactamente 3 dígitos al final → separador de miles
        normalized = "".join(parts) if len(parts) > 2 or len(parts[-1]) == 3 else ".".join(parts)
    else:
        normalized = s

    try:
        d = Decimal(normalized)
    except InvalidOperation:
        return None
    return d if d > 0 else None
