"""Validaciones de calidad antes de cargar un precio.

Cada validación produce un CheckResult que queda en ops.quality_results, pase
o no. Severidad:
    error   → el precio NO se carga (la página queda "rejected")
    warning → el precio se carga, pero queda registrado (y quizá marcado sospechoso)
"""

from dataclasses import dataclass, field
from decimal import Decimal

from miru.parse.extract import PageAnalysis

DEFAULT_CURRENCY = "CLP"
SUSPICIOUS_CHANGE = Decimal("0.70")      # ±70 % respecto del último precio válido
MAX_PRICE = Decimal("999999999.99")       # límite de numeric(12,2)


@dataclass(frozen=True)
class CheckResult:
    name: str
    severity: str        # "error" | "warning"
    passed: bool
    details: dict = field(default_factory=dict)


@dataclass(frozen=True)
class QualityReport:
    accepted: bool
    blocked: bool
    results: list[CheckResult]
    # Valores limpios listos para cargar (solo si accepted)
    price: Decimal | None = None
    list_price: Decimal | None = None
    card_price: Decimal | None = None
    currency: str | None = None
    is_suspicious: bool = False

    @property
    def errors(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed and r.severity == "error"]


def run_checks(
    analysis: PageAnalysis,
    *,
    previous_price: Decimal | None,
    expected_currency: str = DEFAULT_CURRENCY,
) -> QualityReport:
    p = analysis.product
    results: list[CheckResult] = []

    def add(name: str, severity: str, passed: bool, **details) -> bool:
        results.append(CheckResult(name, severity, passed, {k: _jsonable(v) for k, v in details.items()}))
        return passed

    # 1. ¿Es el producto o una página de bloqueo?
    if not add("not_blocked_page", "error", analysis.block_reason is None, reason=analysis.block_reason):
        return QualityReport(accepted=False, blocked=True, results=results)

    # 2. Precio presente y dentro de rango
    if not add("price_present", "error", p.price is not None, method=p.method):
        return QualityReport(accepted=False, blocked=False, results=results)
    assert p.price is not None
    if not add("price_in_range", "error", Decimal("0") < p.price <= MAX_PRICE, price=p.price):
        return QualityReport(accepted=False, blocked=False, results=results)

    # 3. Moneda: si no viene, se asume la de la publicación (warning)
    currency = p.currency
    if currency is None:
        add("currency_present", "warning", False, assumed=expected_currency)
        currency = expected_currency
    elif not add("currency_valid", "error", len(currency) == 3 and currency.isalpha(), currency=currency):
        return QualityReport(accepted=False, blocked=False, results=results)
    add("currency_expected", "warning", currency == expected_currency, currency=currency,
        expected=expected_currency)

    # 4. Precio normal coherente (el lector ya descarta los menores; esto cubre los absurdos)
    list_price = p.list_price
    if list_price is not None and list_price > p.price * 10:
        add("list_price_plausible", "warning", False, price=p.price, list_price=list_price)
        list_price = None

    # 5. Saltos bruscos: se carga, pero marcado como sospechoso
    suspicious = False
    if previous_price is not None and previous_price > 0:
        change = (p.price - previous_price) / previous_price
        suspicious = abs(change) > SUSPICIOUS_CHANGE
        add("price_change_plausible", "warning", not suspicious,
            previous=previous_price, current=p.price, change_pct=round(change * 100, 1))

    # 6. CLP no usa decimales: si vienen, probablemente sea un error de lectura
    if currency == "CLP" and p.price != p.price.to_integral_value():
        add("clp_without_decimals", "warning", False, price=p.price)

    return QualityReport(
        accepted=True,
        blocked=False,
        results=results,
        price=p.price,
        list_price=list_price,
        card_price=p.card_price if p.card_price is not None and p.card_price < p.price else None,
        currency=currency,
        is_suspicious=suspicious,
    )


def _jsonable(value):
    if isinstance(value, Decimal):
        return float(value)
    return value
