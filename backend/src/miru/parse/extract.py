"""Lector genérico de productos.

Busca los datos en el orden de confiabilidad:
    1. JSON-LD (schema.org Product): lo publican las tiendas para Google.
    2. Metaetiquetas (product:price:amount, og:price:amount, itemprop="price").

Devuelve lo que encuentre, aunque falten datos: decidir si alcanza para cargar
es trabajo de las validaciones de calidad, no del lector.
"""

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import urljoin

from miru.parse.gtin import normalize_gtin
from miru.parse.html_doc import HtmlDoc, parse_html
from miru.parse.price import parse_price

PARSER_VERSION = "generic-2"

# Valores que algunas tiendas publican en vez de dejar el campo vacío
_NULLISH = {"null", "none", "undefined", "n/a", "na", "-", "nan", "false", "0"}

_PRODUCT_TYPES = {"product", "productgroup", "individualproduct", "productmodel"}
_GTIN_KEYS = ("gtin13", "gtin", "gtin12", "gtin14", "gtin8", "isbn")
_LIST_PRICE_TYPES = ("listprice", "strikethroughprice", "msrp", "srp")
_IN_STOCK = {"instock", "in stock", "limitedavailability", "onlineonly", "instoreonly", "preorder", "presale"}
_OUT_OF_STOCK = {"outofstock", "out of stock", "soldout", "discontinued", "oos"}


@dataclass(frozen=True)
class Extracted:
    title: str | None
    price: Decimal | None
    list_price: Decimal | None
    currency: str | None
    in_stock: bool | None
    brand: str | None
    sku: str | None
    gtin: str | None
    image_url: str | None
    method: str | None            # "jsonld" | "meta" | None si no encontró precio
    card_price: Decimal | None = None   # precio exclusivo con tarjeta de la tienda
    adapter: str | None = None          # adaptador de tienda que completó los datos

    @property
    def has_product_data(self) -> bool:
        return self.price is not None or self.method is not None


# ── JSON-LD ────────────────────────────────────────────────────────────

def _as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _types(node: dict) -> set[str]:
    return {str(t).lower().rsplit("/", 1)[-1] for t in _as_list(node.get("@type"))}


def _collect_products(node: Any, out: list[dict]) -> None:
    if isinstance(node, list):
        for item in node:
            _collect_products(item, out)
        return
    if not isinstance(node, dict):
        return
    if _types(node) & _PRODUCT_TYPES:
        out.append(node)
    for key in ("@graph", "mainEntity", "mainEntityOfPage", "itemListElement", "item"):
        if key in node:
            _collect_products(node[key], out)


def _text(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("name") or value.get("@id")
    if isinstance(value, list):
        value = next((v for v in value if v), None)
        return _text(value)
    if value is None:
        return None
    s = " ".join(str(value).split())
    return None if not s or s.lower() in _NULLISH else s


def _image(value: Any) -> str | None:
    for item in _as_list(value):
        if isinstance(item, str) and item.strip():
            return item.strip()
        if isinstance(item, dict):
            url = item.get("url") or item.get("contentUrl")
            if url:
                return str(url).strip()
    return None


def _availability(value: Any) -> bool | None:
    if value is None:
        return None
    v = str(value).lower().rsplit("/", 1)[-1]
    if v in _IN_STOCK:
        return True
    if v in _OUT_OF_STOCK:
        return False
    return None


@dataclass
class _Offer:
    price: Decimal
    list_price: Decimal | None
    currency: str | None
    in_stock: bool | None


def _collect_offers(value: Any, out: list[_Offer]) -> None:
    for item in _as_list(value):
        if not isinstance(item, dict):
            continue
        specs = [s for s in _as_list(item.get("priceSpecification")) if isinstance(s, dict)]
        list_price = None
        sale_price = None
        for spec in specs:
            kind = str(spec.get("priceType", "")).lower().rsplit("/", 1)[-1]
            p = parse_price(spec.get("price"))
            if p is None:
                continue
            if kind in _LIST_PRICE_TYPES:
                list_price = p
            elif sale_price is None:
                sale_price = p

        price = parse_price(item.get("price")) or parse_price(item.get("lowPrice")) or sale_price
        currency = item.get("priceCurrency") or next(
            (s.get("priceCurrency") for s in specs if s.get("priceCurrency")), None
        )
        if price is not None:
            out.append(_Offer(price, list_price, _text(currency), _availability(item.get("availability"))))
        if "offers" in item:  # AggregateOffer con ofertas anidadas
            _collect_offers(item["offers"], out)


def _from_jsonld(doc: HtmlDoc) -> dict:
    products: list[dict] = []
    for block in doc.jsonld_blocks:
        try:
            _collect_products(json.loads(block.strip()), products)
        except (json.JSONDecodeError, RecursionError):
            continue  # un bloque inválido no debe impedir leer los demás
    if not products:
        return {}

    # Variantes de un ProductGroup
    for p in list(products):
        _collect_products(p.get("hasVariant"), products)

    offers: list[_Offer] = []
    for p in products:
        _collect_offers(p.get("offers"), offers)

    main = products[0]
    best = min(offers, key=lambda o: o.price) if offers else None
    gtin = next(
        (g for p in products for k in _GTIN_KEYS if (g := normalize_gtin(_text(p.get(k))))), None
    )

    stock_flags = [o.in_stock for o in offers if o.in_stock is not None]
    return {
        "title": _text(main.get("name")),
        "price": best.price if best else None,
        "list_price": best.list_price if best else None,
        "currency": best.currency if best else None,
        "in_stock": any(stock_flags) if stock_flags else None,
        "brand": next((_text(p.get("brand")) for p in products if p.get("brand")), None),
        "sku": next((_text(p.get("sku")) for p in products if p.get("sku")), None),
        "gtin": gtin,
        "image_url": next((_image(p.get("image")) for p in products if p.get("image")), None),
    }


# ── Metaetiquetas ──────────────────────────────────────────────────────

def _from_meta(doc: HtmlDoc) -> dict:
    m, ip = doc.meta, doc.itemprops
    price = (
        parse_price(m.get("product:price:amount"))
        or parse_price(m.get("og:price:amount"))
        or parse_price(m.get("price") or ip.get("price"))
    )
    return {
        "title": m.get("og:title") or m.get("twitter:title"),
        "price": price,
        "list_price": parse_price(m.get("product:original_price:amount")),
        "currency": m.get("product:price:currency") or m.get("og:price:currency")
        or m.get("pricecurrency") or ip.get("priceCurrency"),
        "in_stock": _availability(m.get("product:availability") or m.get("og:availability")
                                  or ip.get("availability")),
        "brand": m.get("product:brand") or m.get("og:brand"),
        "sku": m.get("product:retailer_item_id") or ip.get("sku"),
        "gtin": None,
        "image_url": m.get("og:image") or m.get("twitter:image"),
    }


# ── API pública ────────────────────────────────────────────────────────

def extract_product(html: str, page_url: str) -> Extracted:
    doc = parse_html(html)
    ld = _from_jsonld(doc)
    meta = _from_meta(doc)

    if ld.get("price") is not None:
        method = "jsonld"
    elif meta.get("price") is not None:
        method = "meta"
    else:
        method = None

    def pick(key: str):
        primary, secondary = (ld, meta) if method != "meta" else (meta, ld)
        value = primary.get(key)
        return value if value not in (None, "") else secondary.get(key) or None

    price = pick("price")
    list_price = pick("list_price")
    if list_price is not None and (price is None or list_price <= price):
        list_price = None  # solo cuenta como "precio normal" si es mayor al precio actual

    currency = pick("currency")
    image = pick("image_url")

    return Extracted(
        title=pick("title") or doc.title,
        price=price,
        list_price=list_price,
        currency=currency.strip().upper()[:3] if currency else None,
        in_stock=ld.get("in_stock") if ld.get("in_stock") is not None else meta.get("in_stock"),
        brand=_text(pick("brand")),
        sku=_text(pick("sku")),
        gtin=normalize_gtin(pick("gtin")),
        image_url=urljoin(page_url, image) if image else None,
        method=method,
    )


@dataclass(frozen=True)
class PageAnalysis:
    product: Extracted
    block_reason: str | None      # motivo si la página es un login/captcha en vez del producto


def analyze_page(
    html: str, page_url: str, final_url: str | None = None, domain: str | None = None
) -> PageAnalysis:
    """Lee el producto (lector genérico + adaptador de la tienda, si existe) y,
    si no hay datos de producto, revisa si es una página de bloqueo."""
    from miru.parse.adapters import apply_adapter
    from miru.parse.blocking import detect_block

    product = extract_product(html, final_url or page_url)
    if domain:
        product = apply_adapter(domain, html, product)
    reason = None if product.has_product_data else detect_block(parse_html(html), final_url)
    return PageAnalysis(product, reason)
