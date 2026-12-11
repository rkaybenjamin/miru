"""Normalización de nombres y puntaje de similitud entre productos.

Cada tienda nombra distinto el mismo producto:
    Ripley     "AUDIFONOS INALAMBRICOS APPLE AIRPODS 4 - BLANCO"
    Falabella  "AUDÍFONOS INALÁMBRICOS APPLE AIRPODS 4 COLOR BLANCO NUEVOS"
    Paris      "Apple AirPods 4"

Se reducen a las palabras que identifican al producto ({airpods, 4, blanco}):
sin tildes, sin mayúsculas, sin la marca y sin palabras de relleno.
"""

import re
import unicodedata

# Palabras que no ayudan a distinguir un producto de otro
STOPWORDS = {
    # conectores
    "de", "del", "la", "el", "los", "las", "y", "e", "con", "para", "en", "por", "a", "un", "una", "sin",
    # relleno comercial
    "color", "nuevo", "nuevos", "nueva", "nuevas", "original", "originales", "oferta", "producto",
    "oficial", "modelo", "version", "unidad", "unidades",
    # tipo de producto (lo dice la categoría, no el modelo)
    "audifonos", "audifono", "auriculares", "auricular", "inalambricos", "inalambrico", "inalambricas",
    "inalambrica",
}

_TOKEN = re.compile(r"[a-z0-9]+")


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def tokens(text: str | None) -> list[str]:
    if not text:
        return []
    return _TOKEN.findall(strip_accents(text).lower())


def brand_key(brand: str | None) -> str | None:
    parts = tokens(brand)
    return " ".join(parts) or None


def name_tokens(title: str | None, brand: str | None = None) -> set[str]:
    """Palabras que identifican al producto (sin marca ni relleno)."""
    brand_words = set(tokens(brand))
    return {t for t in tokens(title) if t not in STOPWORDS and t not in brand_words}


def _numbers(words: set[str]) -> set[str]:
    return {w for w in words if any(c.isdigit() for c in w)}


def similarity(a: set[str], b: set[str]) -> float:
    """Puntaje entre 0 y 1.

    Promedio de:
      · Jaccard     |A ∩ B| / |A ∪ B|        → penaliza palabras de más
      · contención  |A ∩ B| / min(|A|, |B|)  → tolera nombres cortos ("Apple AirPods 4")
    Si ambos nombres traen números (modelo, capacidad, talla) y no comparten
    ninguno, el puntaje se reduce a la mitad: "AirPods 4" no es "AirPods Pro 2".
    """
    if not a or not b:
        return 0.0
    common = len(a & b)
    score = (common / len(a | b) + common / min(len(a), len(b))) / 2
    na, nb = _numbers(a), _numbers(b)
    if na and nb and not (na & nb):
        score /= 2
    return round(score, 4)


def display_name(title: str) -> str:
    """Nombre legible para el producto canónico: sin sufijos de tienda ni espacios de más."""
    name = " ".join(re.sub(r"\s*\|\s*[^|]{2,40}$", "", title).split())
    if name.isupper():  # "AUDIFONOS APPLE AIRPODS 4" → "Audifonos Apple Airpods 4"
        name = name.title()
    return name[:200]
