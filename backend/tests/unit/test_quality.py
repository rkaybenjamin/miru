from decimal import Decimal

from miru.parse.extract import Extracted, PageAnalysis
from miru.quality.checks import run_checks


def analysis(price="19990", list_price=None, currency="CLP", block=None, method="jsonld"):
    product = Extracted(
        title="Polerón", price=Decimal(price) if price else None,
        list_price=Decimal(list_price) if list_price else None, currency=currency,
        in_stock=True, brand=None, sku=None, gtin=None, image_url=None,
        method=method if price else None,
    )
    return PageAnalysis(product, block)


def names(report, *, failed_only=True):
    return {r.name for r in report.results if not (failed_only and r.passed)}


def test_good_price_is_accepted():
    r = run_checks(analysis(), previous_price=Decimal("21990"))
    assert r.accepted and not r.blocked and not r.is_suspicious
    assert (r.price, r.currency) == (Decimal("19990"), "CLP")
    assert names(r) == set()
    assert {"not_blocked_page", "price_present", "price_in_range", "price_change_plausible"} <= names(
        r, failed_only=False
    )


def test_blocked_page_is_rejected_and_flagged():
    r = run_checks(analysis(price=None, block="La página pide verificación"), previous_price=None)
    assert not r.accepted and r.blocked
    assert [e.name for e in r.errors] == ["not_blocked_page"]


def test_missing_price_is_rejected():
    r = run_checks(analysis(price=None), previous_price=None)
    assert not r.accepted and not r.blocked
    assert [e.name for e in r.errors] == ["price_present"]


def test_missing_currency_assumes_listing_currency():
    r = run_checks(analysis(currency=None), previous_price=None)
    assert r.accepted
    assert r.currency == "CLP"
    assert "currency_present" in names(r)


def test_invalid_currency_is_rejected():
    r = run_checks(analysis(currency="$$"), previous_price=None)
    assert not r.accepted
    assert [e.name for e in r.errors] == ["currency_valid"]


def test_other_currency_is_a_warning():
    r = run_checks(analysis(price="49.90", currency="USD"), previous_price=None)
    assert r.accepted
    assert "currency_expected" in names(r)


def test_big_jump_is_loaded_but_suspicious():
    r = run_checks(analysis(price="1990"), previous_price=Decimal("19990"))   # -90 %
    assert r.accepted and r.is_suspicious
    assert "price_change_plausible" in names(r)
    detail = next(x for x in r.results if x.name == "price_change_plausible").details
    assert detail["change_pct"] == -90.0


def test_normal_change_is_not_suspicious():
    r = run_checks(analysis(price="14990"), previous_price=Decimal("19990"))  # -25 %
    assert not r.is_suspicious


def test_absurd_list_price_is_dropped():
    r = run_checks(analysis(list_price="999999"), previous_price=None)
    assert r.accepted and r.list_price is None
    assert "list_price_plausible" in names(r)


def test_clp_with_decimals_is_a_warning():
    r = run_checks(analysis(price="19990.50"), previous_price=None)
    assert r.accepted
    assert "clp_without_decimals" in names(r)


def test_details_are_json_serializable():
    import json

    r = run_checks(analysis(price="1990"), previous_price=Decimal("19990"))
    for result in r.results:
        json.dumps(result.details)
