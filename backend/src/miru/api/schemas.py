"""Modelos de entrada y salida de la API (validación automática con Pydantic)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from miru.api.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH

_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

Rule = Literal["any_change", "drop", "below_target"]
Interval = Literal[1, 3, 6, 12, 24]


# ── Cuentas ────────────────────────────────────────────────────────────

class Credentials(BaseModel):
    email: str = Field(pattern=_EMAIL, max_length=254)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)

    @field_validator("email", mode="before")
    @classmethod
    def lower_email(cls, v):
        # "before": se normaliza antes de validar el formato
        return v.strip().lower() if isinstance(v, str) else v


class LoginInput(BaseModel):
    # En el login no se valida largo mínimo: un error de formato daría pistas
    email: str = Field(max_length=254)
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)

    @field_validator("email", mode="before")
    @classmethod
    def lower_email(cls, v):
        # "before": se normaliza antes de validar el formato
        return v.strip().lower() if isinstance(v, str) else v


class UserOut(BaseModel):
    id: int
    email: str
    created_at: datetime
    links_count: int
    links_limit: int


# ── Productos seguidos ─────────────────────────────────────────────────

class NewItem(BaseModel):
    url: str = Field(min_length=4, max_length=2000)
    interval_hours: Interval = 6
    rule: Rule = "any_change"
    target_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)

    @model_validator(mode="after")
    def target_needed(self):
        # A nivel de modelo: también corre cuando target_price no viene en la solicitud
        if self.rule == "below_target" and self.target_price is None:
            raise ValueError("La regla 'below_target' necesita un precio objetivo")
        return self


class ItemUpdate(BaseModel):
    rule: Rule | None = None
    target_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    is_active: bool | None = None


class PriceNow(BaseModel):
    price: Decimal | None
    list_price: Decimal | None
    card_price: Decimal | None
    currency: str | None
    in_stock: bool | None
    observed_at: datetime | None


class PriceStats(BaseModel):
    min_price: Decimal | None
    max_price: Decimal | None
    avg_price: Decimal | None
    days_observed: int


class LastChange(BaseModel):
    previous_price: Decimal
    change_pct: Decimal
    changed_at: datetime


class ProductRef(BaseModel):
    id: int
    name: str
    stores: int
    best_price: Decimal | None
    is_best_here: bool


class Item(BaseModel):
    id: int                        # id de la alerta (lo que sigue el usuario)
    listing_id: int
    url: str
    title: str | None
    store: str
    image_url: str | None
    brand: str | None
    status: str                    # pending | active | error | blocked | not_found | paused
    check_interval_hours: int
    last_checked_at: datetime | None
    rule: Rule
    target_price: Decimal | None
    is_active: bool
    created_at: datetime
    now: PriceNow
    stats: PriceStats
    last_change: LastChange | None
    product: ProductRef | None


# ── Productos y comparación ────────────────────────────────────────────

class StoreOffer(BaseModel):
    listing_id: int
    store: str
    url: str
    title: str | None
    status: str
    position: int
    now: PriceNow
    stats: PriceStats
    following: bool


class ProductOut(BaseModel):
    id: int
    name: str
    brand: str | None
    image_url: str | None
    best_price: Decimal | None
    worst_price: Decimal | None
    offers: list[StoreOffer]


class HistoryPoint(BaseModel):
    day: date
    price: Decimal
    card_price: Decimal | None
    list_price: Decimal | None


class HistorySeries(BaseModel):
    listing_id: int
    store: str
    points: list[HistoryPoint]
