"""Lectura liviana de HTML con la librería estándar.

No arma un árbol completo: recorre la página una vez y guarda solo lo que el
lector de precios necesita (bloques JSON-LD, metaetiquetas, título y un poco
de texto visible para detectar páginas de bloqueo).
"""

from dataclasses import dataclass, field
from html.parser import HTMLParser

MAX_VISIBLE_TEXT = 4000


@dataclass
class HtmlDoc:
    title: str | None = None
    jsonld_blocks: list[str] = field(default_factory=list)
    # Clave en minúsculas: property / name / itemprop → primer valor encontrado
    meta: dict[str, str] = field(default_factory=dict)
    # itemprop de cualquier elemento (no solo <meta>): itemprop → content
    itemprops: dict[str, str] = field(default_factory=dict)
    canonical: str | None = None
    visible_text: str = ""
    has_password_input: bool = False


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.doc = HtmlDoc()
        self._in_jsonld = False
        self._jsonld_buf: list[str] = []
        self._in_title = False
        self._title_buf: list[str] = []
        self._skip_depth = 0          # dentro de <script>/<style> no-JSON-LD
        self._text: list[str] = []
        self._text_len = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "script":
            if a.get("type", "").lower().strip() == "application/ld+json":
                self._in_jsonld, self._jsonld_buf = True, []
            else:
                self._skip_depth += 1
        elif tag in ("style", "noscript", "template"):
            self._skip_depth += 1
        elif tag == "title" and self.doc.title is None:
            self._in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower().strip()
            if key and "content" in a and key not in self.doc.meta:
                self.doc.meta[key] = a["content"].strip()
        elif tag == "link" and "canonical" in a.get("rel", "").lower() and self.doc.canonical is None:
            self.doc.canonical = a.get("href") or None
        elif tag == "input" and a.get("type", "").lower() == "password":
            self.doc.has_password_input = True

        prop = a.get("itemprop", "").strip()
        if prop and prop not in self.doc.itemprops:
            value = a.get("content") or a.get("href") or a.get("src")
            if value:
                self.doc.itemprops[prop] = value.strip()

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            if self._in_jsonld:
                self.doc.jsonld_blocks.append("".join(self._jsonld_buf))
                self._in_jsonld = False
            elif self._skip_depth:
                self._skip_depth -= 1
        elif tag in ("style", "noscript", "template") and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "title" and self._in_title:
            self._in_title = False
            self.doc.title = " ".join("".join(self._title_buf).split()) or None

    def handle_data(self, data: str) -> None:
        if self._in_jsonld:
            self._jsonld_buf.append(data)
        elif self._in_title:
            self._title_buf.append(data)
        elif not self._skip_depth and self._text_len < MAX_VISIBLE_TEXT:
            chunk = " ".join(data.split())
            if chunk:
                self._text.append(chunk)
                self._text_len += len(chunk) + 1


def parse_html(html: str) -> HtmlDoc:
    collector = _Collector()
    try:
        collector.feed(html)
        collector.close()
    except Exception:  # noqa: BLE001 — HTML roto: nos quedamos con lo que alcanzó a leer
        pass
    doc = collector.doc
    doc.visible_text = " ".join(collector._text)[:MAX_VISIBLE_TEXT]
    return doc
