import pytest

from miru.urls import InvalidUrlError, parse_product_url, store_name_from_domain


def test_basic_url():
    clean, norm, domain = parse_product_url("https://www.falabella.com/falabella-cl/product/123/Poleron")
    assert clean == "https://www.falabella.com/falabella-cl/product/123/Poleron"
    assert norm == "falabella.com/falabella-cl/product/123/Poleron"
    assert domain == "falabella.com"


def test_adds_https_when_missing():
    clean, _, domain = parse_product_url("paris.cl/poleron-123.html")
    assert clean == "https://paris.cl/poleron-123.html"
    assert domain == "paris.cl"


def test_same_page_variants_share_normalized_key():
    variants = [
        "https://www.paris.cl/poleron-123.html?utm_source=ig&color=gris",
        "https://paris.cl/poleron-123.html?color=gris#reviews",
        "HTTPS://WWW.PARIS.CL/poleron-123.html?color=gris&gclid=abc",
        "http://paris.cl/poleron-123.html/?color=gris&fbclid=x",
    ]
    keys = {parse_product_url(v)[1] for v in variants}
    assert keys == {"paris.cl/poleron-123.html?color=gris"}


def test_meaningful_params_are_kept_and_sorted():
    _, norm, _ = parse_product_url("https://tienda.cl/p?talla=M&color=gris&utm_medium=x")
    assert norm == "tienda.cl/p?color=gris&talla=M"


def test_clean_url_drops_tracking_and_fragment():
    clean, _, _ = parse_product_url("https://tienda.cl/p?id=7&utm_campaign=bf#top")
    assert clean == "https://tienda.cl/p?id=7"


def test_path_case_is_preserved():
    # Muchas tiendas distinguen mayúsculas en la ruta
    _, norm, _ = parse_product_url("https://tienda.cl/Producto/ABC")
    assert norm == "tienda.cl/Producto/ABC"


@pytest.mark.parametrize(
    "bad",
    ["", "   ", "ftp://tienda.cl/x", "javascript:alert(1)", "http://localhost/x",
     "http://127.0.0.1/x", "http://192.168.1.10/x", "http://10.0.0.1/x", "https://sin-punto/x"],
)
def test_invalid_urls(bad):
    with pytest.raises(InvalidUrlError):
        parse_product_url(bad)


def test_private_allowed_for_tests():
    clean, norm, domain = parse_product_url("http://127.0.0.1:8123/p/1", allow_private=True)
    assert clean == "http://127.0.0.1:8123/p/1"
    assert norm == "127.0.0.1:8123/p/1"
    assert domain == "127.0.0.1"


def test_store_name():
    assert store_name_from_domain("falabella.com") == "Falabella"
    assert store_name_from_domain("la-polar.cl") == "La Polar"
