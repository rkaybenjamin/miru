import pytest

from miru.match.normalize import brand_key, display_name, name_tokens, similarity

RIPLEY = name_tokens("AUDIFONOS INALAMBRICOS APPLE AIRPODS 4 - BLANCO", "APPLE")
FALABELLA = name_tokens("AUDÍFONOS INALÁMBRICOS APPLE AIRPODS 4 COLOR BLANCO NUEVOS", "APPLE")
PARIS = name_tokens("Apple AirPods 4", "Apple")

AUTO, REVIEW = 0.85, 0.6


def test_tokens_drop_brand_accents_and_filler():
    assert RIPLEY == {"airpods", "4", "blanco"}
    assert FALABELLA == RIPLEY
    assert PARIS == {"airpods", "4"}


def test_same_product_same_words_is_auto_match():
    assert similarity(RIPLEY, FALABELLA) == 1.0


def test_shorter_name_goes_to_review():
    # Paris no dice el color: probablemente es el mismo, pero conviene confirmarlo
    assert REVIEW <= similarity(PARIS, RIPLEY) < AUTO


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Apple AirPods 4", "Apple AirPods Pro 2"),
        ("Polerón Club Fleece gris talla M", "Zapatillas Air Max 90 negras"),
        ("iPhone 15 128GB negro", "iPhone 16 128GB negro"),
    ],
)
def test_different_products_do_not_auto_match(a, b):
    assert similarity(name_tokens(a), name_tokens(b)) < AUTO


def test_different_model_numbers_are_penalized():
    with_same = similarity(name_tokens("iPhone 15 negro"), name_tokens("iPhone 15 azul"))
    with_diff = similarity(name_tokens("iPhone 15 negro"), name_tokens("iPhone 16 negro"))
    assert with_diff < with_same


def test_variant_with_extra_feature_goes_to_review_not_auto():
    s = similarity(name_tokens("AirPods 4"), name_tokens("AirPods 4 con cancelación activa de ruido"))
    assert s < AUTO


def test_empty():
    assert similarity(set(), {"a"}) == 0.0


def test_brand_key():
    assert brand_key("APPLE") == brand_key(" Apple ") == "apple"
    assert brand_key("L'Oréal Paris") == "l oreal paris"
    assert brand_key(None) is None


def test_display_name():
    assert display_name("Apple AirPods 4 Apple | Paris.cl") == "Apple AirPods 4 Apple"
    assert display_name("  Polerón   gris  ") == "Polerón gris"
    assert display_name("AUDIFONOS APPLE AIRPODS 4 - BLANCO") == "Audifonos Apple Airpods 4 - Blanco"
