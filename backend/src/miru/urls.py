"""Validación y normalización de URLs de productos.

La URL normalizada es la "llave" de una publicación: dos links que apuntan a
la misma página (con distinto ?utm=..., mayúsculas en el dominio, # al final,
etc.) deben producir el mismo valor.
"""

import ipaddress
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Parámetros que solo sirven para medir campañas: no cambian el producto
TRACKING_PARAMS = {
    "gclid", "gbraid", "wbraid", "fbclid", "msclkid", "yclid", "dclid",
    "mc_cid", "mc_eid", "_ga", "_gl", "igshid", "ref", "ref_src", "spm",
}
TRACKING_PREFIXES = ("utm_",)


class InvalidUrlError(ValueError):
    """El texto no es una URL de producto aceptable."""


def _is_tracking(key: str) -> bool:
    k = key.lower()
    return k in TRACKING_PARAMS or k.startswith(TRACKING_PREFIXES)


def _is_private_host(host: str) -> bool:
    if host in {"localhost"} or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved


def parse_product_url(raw: str, *, allow_private: bool = False) -> tuple[str, str, str]:
    """Valida un link y devuelve (url_limpia, url_normalizada, dominio).

    - url_limpia: la que se descarga (sin #fragmento ni parámetros de tracking).
    - url_normalizada: la llave única, sin esquema ni "www.", con parámetros ordenados.
    - dominio: identifica a la tienda (sin "www.").
    """
    text = (raw or "").strip()
    if not text:
        raise InvalidUrlError("El link está vacío")
    if "://" not in text:
        text = "https://" + text

    parts = urlsplit(text)
    if parts.scheme.lower() not in {"http", "https"}:
        raise InvalidUrlError("Solo se aceptan links http o https")

    host = (parts.hostname or "").lower().rstrip(".")
    if not host or ("." not in host and not allow_private):
        raise InvalidUrlError("El link no tiene un dominio válido")
    if not allow_private and _is_private_host(host):
        raise InvalidUrlError("No se aceptan direcciones internas")

    domain = host.removeprefix("www.")
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""

    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking(k)]
    path = parts.path or "/"

    clean = urlunsplit((parts.scheme.lower(), f"{host}{port}", path, urlencode(query), ""))

    norm_path = path.rstrip("/") or "/"
    norm_query = urlencode(sorted(query))
    normalized = f"{domain}{port}{norm_path}" + (f"?{norm_query}" if norm_query else "")

    return clean, normalized, domain


def store_name_from_domain(domain: str) -> str:
    """'falabella.com' → 'Falabella'. Nombre provisorio, editable después."""
    label = domain.split(":")[0].split(".")[0]
    return label.replace("-", " ").title()
