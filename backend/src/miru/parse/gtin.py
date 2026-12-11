"""Validación de códigos de barras (GTIN-8, 12, 13 y 14 / EAN / UPC).

Un GTIN mal leído es peor que no tener GTIN: haría que dos productos distintos
se consideren el mismo. Por eso solo se acepta si el dígito verificador cuadra.
"""

import re

_VALID_LENGTHS = {8, 12, 13, 14}


def _check_digit_ok(digits: str) -> bool:
    # Pesos 3,1,3,1… desde el dígito anterior al verificador, de derecha a izquierda
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def normalize_gtin(value: object) -> str | None:
    """Devuelve el GTIN como 13/14 dígitos, o None si no es válido.

    GTIN-12 (UPC) se completa con un 0 a la izquierda para que el mismo
    producto tenga el mismo código venga como UPC o como EAN-13.
    """
    if value is None:
        return None
    digits = re.sub(r"[\s-]", "", str(value))
    if not digits.isdigit() or len(digits) not in _VALID_LENGTHS:
        return None
    if set(digits) == {"0"} or not _check_digit_ok(digits):
        return None
    return digits.zfill(13) if len(digits) == 12 else digits
