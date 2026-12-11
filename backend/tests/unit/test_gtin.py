import pytest

from miru.parse.gtin import normalize_gtin


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("6297001571330", "6297001571330"),   # perfume real (Lodoro)
        ("7801234567894", "7801234567894"),
        (" 780-1234-567894 ", "7801234567894"),
        ("012345678905", "0012345678905"),    # UPC-12 → EAN-13 con 0 adelante
        ("96385074", "96385074"),             # GTIN-8
    ],
)
def test_valid(raw, expected):
    assert normalize_gtin(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [None, "", "null", "undefined", "7801234567890", "0000000000000", "12345", "ABC1234567890", 0],
)
def test_invalid(raw):
    assert normalize_gtin(raw) is None
