"""Lector de precios: páginas reales (tests/fixtures/pages) y casos sintéticos."""

from decimal import Decimal
from pathlib import Path

import pytest

from miru.parse.extract import analyze_page, extract_product
from miru.parse.price import parse_price

PAGES = Path(__file__).resolve().parent.parent / "fixtures" / "pages"


def page(name: str) -> str:
    return (PAGES / name).read_text(encoding="utf-8", errors="replace")


# ── Páginas reales ─────────────────────────────────────────────────────

def test_ripley_real_page():
    a = analyze_page(page("simple.ripley.cl.html"), "https://simple.ripley.cl/airpods")
    p = a.product
    assert a.block_reason is None
    assert p.method == "jsonld"
    assert p.price == Decimal("129990")
    assert p.currency == "CLP"
    assert p.in_stock is True
    assert p.brand == "APPLE"
    assert p.sku == "23453542"
    assert p.title == "AUDIFONOS INALAMBRICOS APPLE AIRPODS 4 - BLANCO"
    assert p.image_url.startswith("https://")


def test_jumpseller_real_page():
    a = analyze_page(page("byadriansanchez.com.html"), "https://www.byadriansanchez.com/night-crease")
    p = a.product
    assert p.method == "jsonld"
    assert p.price == Decimal("67990")
    assert p.currency == "CLP"
    assert p.in_stock is True
    assert p.title == "NIGHT CREASE TAKS"
    assert p.list_price is None  # el "precio original" es igual al actual: no hay oferta


def test_mercadolibre_login_wall_is_detected_as_block():
    a = analyze_page(page("mercadolibre.cl.html"), "https://www.mercadolibre.cl/p/MLC1031455940")
    assert a.product.price is None
    assert a.block_reason is not None
    assert "cuenta" in a.block_reason


# ── Casos sintéticos ───────────────────────────────────────────────────

def html(head: str = "", body: str = "") -> str:
    return f"<html><head><title>Tienda</title>{head}</head><body>{body}</body></html>"


def ld(obj: str) -> str:
    return f'<script type="application/ld+json">{obj}</script>'


def test_graph_and_aggregate_offer_low_price():
    doc = html(ld("""{"@context":"https://schema.org","@graph":[
        {"@type":"WebSite","name":"x"},
        {"@type":"Product","name":"Polerón","brand":{"@type":"Brand","name":"Nike"},
         "gtin13":"7801234567894",
         "offers":{"@type":"AggregateOffer","lowPrice":"24.990","highPrice":"29.990",
                   "priceCurrency":"clp"}}]}"""))
    p = extract_product(doc, "https://t.cl/p")
    assert p.price == Decimal("24990")
    assert p.currency == "CLP"
    assert p.brand == "Nike"
    assert p.gtin == "7801234567894"


def test_lowest_offer_wins_and_list_price_from_price_specification():
    doc = html(ld("""{"@type":"Product","name":"Zapatilla","offers":[
        {"@type":"Offer","price":39990,"priceCurrency":"CLP","availability":"https://schema.org/OutOfStock"},
        {"@type":"Offer","price":34990,"priceCurrency":"CLP","availability":"https://schema.org/InStock",
         "priceSpecification":[{"@type":"UnitPriceSpecification","priceType":"https://schema.org/ListPrice",
                                "price":49990}]}]}"""))
    p = extract_product(doc, "https://t.cl/p")
    assert p.price == Decimal("34990")
    assert p.list_price == Decimal("49990")
    assert p.in_stock is True  # al menos una oferta con stock


def test_product_group_variants():
    doc = html(ld("""{"@type":"ProductGroup","name":"Polera","hasVariant":[
        {"@type":"Product","sku":"P-M","offers":{"@type":"Offer","price":"15990","priceCurrency":"CLP"}},
        {"@type":"Product","sku":"P-L",
         "offers":{"@type":"Offer","price":"14990","priceCurrency":"CLP"}}]}"""))
    p = extract_product(doc, "https://t.cl/p")
    assert p.price == Decimal("14990")
    assert p.title == "Polera"


def test_out_of_stock():
    doc = html(ld('{"@type":"Product","name":"X","offers":{"price":"1000","priceCurrency":"CLP",'
                  '"availability":"http://schema.org/SoldOut"}}'))
    assert extract_product(doc, "https://t.cl/p").in_stock is False


def test_meta_tags_fallback_with_original_price():
    doc = html(
        '<meta property="og:title" content="Chaqueta">'
        '<meta property="product:price:amount" content="59.990">'
        '<meta property="product:original_price:amount" content="89.990">'
        '<meta property="product:price:currency" content="CLP">'
        '<meta property="product:availability" content="in stock">'
        '<meta property="og:image" content="/img/chaqueta.jpg">'
    )
    p = extract_product(doc, "https://t.cl/p/chaqueta")
    assert p.method == "meta"
    assert (p.price, p.list_price) == (Decimal("59990"), Decimal("89990"))
    assert (p.currency, p.in_stock) == ("CLP", True)
    assert p.title == "Chaqueta"
    assert p.image_url == "https://t.cl/img/chaqueta.jpg"


def test_itemprop_microdata():
    doc = html(body='<span itemprop="price" content="12990">$12.990</span>'
                    '<meta itemprop="priceCurrency" content="CLP">')
    p = extract_product(doc, "https://t.cl/p")
    assert p.price == Decimal("12990")
    assert p.currency == "CLP"


def test_invalid_jsonld_block_does_not_hide_valid_one():
    doc = html(ld("{ esto no es json ") + ld('{"@type":"Product","name":"Y","offers":{"price":"5000"}}'))
    assert extract_product(doc, "https://t.cl/p").price == Decimal("5000")


def test_page_without_product():
    a = analyze_page(html(body="<h1>Bienvenido a nuestra tienda</h1>"), "https://t.cl/")
    assert a.product.price is None
    assert a.product.method is None
    assert a.block_reason is None  # no hay producto, pero tampoco es un bloqueo


@pytest.mark.parametrize(
    ("body", "final_url"),
    [
        ("<p>Please verify you are human</p>", None),
        ("<p>Completa el captcha</p>", None),
        ("<p>Hola</p>", "https://tienda.cl/account-verification?go=x"),
        ('<form><input type="password"></form>', None),
    ],
)
def test_block_pages(body, final_url):
    assert analyze_page(html(body=body), "https://tienda.cl/p", final_url).block_reason


def test_product_page_mentioning_login_is_not_a_block():
    doc = html(ld('{"@type":"Product","name":"Z","offers":{"price":"100"}}'),
               "<a href='/login'>Inicia sesión para continuar</a>")
    assert analyze_page(doc, "https://t.cl/p").block_reason is None


# ── Interpretación de precios ──────────────────────────────────────────

@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$12.990", "12990"), ("$ 1.299.990", "1299990"), ("1.299,99", "1299.99"), ("1,299.99", "1299.99"),
        ("US$ 49.90", "49.90"), ("12990.00", "12990.00"), ("67990.0", "67990.0"), (24990, "24990"),
        ("€ 9,95", "9.95"), ("1,500", "1500"), ("CLP 3.490 c/u", "3490"),
    ],
)
def test_parse_price(raw, expected):
    assert parse_price(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "Gratis", "$0", 0, -5, True, float("nan")])
def test_parse_price_invalid(raw):
    assert parse_price(raw) is None


# ── Adaptadores por tienda (páginas reales) ────────────────────────────

@pytest.mark.parametrize(
    ("file", "domain", "price", "list_price", "card_price"),
    [
        ("simple.ripley.cl.html", "simple.ripley.cl", "129990", "189990", "119990"),
        ("paris.cl.html", "paris.cl", "132990", "199990", "127990"),
        ("falabella.com.html", "falabella.com", "170990", None, None),
    ],
)
def test_store_adapters_read_the_three_prices(file, domain, price, list_price, card_price):
    p = analyze_page(page(file), f"https://{domain}/p", None, domain).product
    assert p.adapter is not None
    assert p.price == Decimal(price)
    assert p.list_price == (Decimal(list_price) if list_price else None)
    assert p.card_price == (Decimal(card_price) if card_price else None)


def test_falabella_null_gtin_is_discarded():
    p = analyze_page(page("falabella.com.html"), "https://falabella.com/p", None, "falabella.com").product
    assert p.gtin is None              # la página dice "gtin13": "null"
    assert p.brand == "APPLE"
    assert "Falabella" not in p.title


def test_without_domain_only_generic_reader_is_used():
    p = analyze_page(page("paris.cl.html"), "https://paris.cl/p").product
    assert p.adapter is None
    assert p.card_price is None


def test_falabella_cmr_and_normal_prices():
    doc = html(ld('{"@type":"Product","name":"TV","offers":{"price":"299990","priceCurrency":"CLP"}}'),
               '<li data-cmr-price="249.990"></li><li data-internet-price="279.990"></li>'
               '<li data-normal-price="349.990"></li><li data-internet-price="9.990"></li>')
    p = analyze_page(doc, "https://falabella.com/p", None, "www.falabella.com").product
    assert (p.price, p.list_price, p.card_price) == (Decimal("279990"), Decimal("349990"), Decimal("249990"))


def test_broken_adapter_falls_back_to_generic(monkeypatch):
    from miru.parse import adapters

    def boom(html, base):
        raise ValueError("cambió el HTML de la tienda")

    monkeypatch.setitem(adapters.REGISTRY, "paris.cl", ("paris", boom))
    p = analyze_page(page("paris.cl.html"), "https://paris.cl/p", None, "paris.cl").product
    assert p.price == Decimal("127990")   # resultado genérico
    assert p.adapter is None
