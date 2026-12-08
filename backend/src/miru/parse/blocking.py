"""Detección de bloqueos "silenciosos".

Algunas tiendas responden HTTP 200 pero en vez del producto muestran un login,
un captcha o una verificación. Solo se evalúa cuando la página NO trae datos
de producto, para no confundir un producto real que menciona "iniciar sesión".
"""

import re

from miru.parse.html_doc import HtmlDoc

_URL_SIGNS = re.compile(
    r"/(account-verification|login|signin|sign-in|captcha|challenge|security-check|verify|blocked)\b",
    re.IGNORECASE,
)

_TEXT_SIGNS = re.compile(
    r"ingresa a tu cuenta|inicia sesi[oó]n para continuar|verifica que eres humano|no eres un robot"
    r"|captcha|are you a robot|verify you are human|access denied|acceso denegado"
    r"|unusual traffic|tr[aá]fico inusual|request blocked|solicitud bloqueada",
    re.IGNORECASE,
)


def detect_block(doc: HtmlDoc, final_url: str | None) -> str | None:
    """Devuelve el motivo si la página parece un bloqueo; None si no."""
    if final_url and _URL_SIGNS.search(final_url.split("?")[0]):
        return f"La tienda redirigió a {final_url.split('?')[0]}"
    haystack = f"{doc.title or ''} {doc.visible_text}"
    match = _TEXT_SIGNS.search(haystack)
    if match:
        return f"La página pide verificación: «{match.group(0)}»"
    if doc.has_password_input and len(doc.visible_text) < 1500:
        return "La página es un formulario de inicio de sesión"
    return None
