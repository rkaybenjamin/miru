"""Lógica de decisión del matching, sin base de datos (repositorio en memoria)."""

import pytest

from miru.match import matcher
from miru.match.repository import ProductRow, UnmatchedListing


class MemoryRepo:
    def __init__(self):
        self.products: dict[int, ProductRow] = {}
        self.gtins: dict[str, int] = {}
        self.links: dict[int, int] = {}            # listing → product
        self.store_of: dict[int, int] = {}          # listing → store
        self.candidates: list[tuple] = []

    def install(self, monkeypatch):
        r = matcher.repo
        monkeypatch.setattr(r, "product_by_gtin", lambda conn, g: self.gtins.get(g))
        monkeypatch.setattr(r, "candidate_products", self.candidate_products)
        monkeypatch.setattr(r, "create_product", self.create_product)
        monkeypatch.setattr(r, "add_gtin", lambda conn, pid, g: self.gtins.setdefault(g, pid))
        monkeypatch.setattr(r, "link_listing", lambda conn, lid, pid: self.links.__setitem__(lid, pid))
        monkeypatch.setattr(r, "upsert_candidate", self.upsert_candidate)

    def candidate_products(self, conn, *, store_id, brand, title):
        taken = {pid for lid, pid in self.links.items() if self.store_of.get(lid) == store_id}
        return [p for pid, p in self.products.items() if pid not in taken]

    def create_product(self, conn, *, name, brand, image_url):
        pid = len(self.products) + 1
        self.products[pid] = ProductRow(pid, name, brand)
        return pid

    def upsert_candidate(self, conn, *, listing_id, product_id, score, method, status):
        self.candidates.append((listing_id, product_id, method, status))
        return len(self.candidates)

    def match(self, lid, store, title, brand, gtin=None):
        self.store_of[lid] = store
        return matcher.match_listing(None, UnmatchedListing(lid, store, title, brand, gtin, None))


@pytest.fixture
def mem(monkeypatch):
    m = MemoryRepo()
    m.install(monkeypatch)
    return m


def test_airpods_flow(mem):
    assert mem.match(1, 1, "AUDIFONOS INALAMBRICOS APPLE AIRPODS 4 - BLANCO", "APPLE") == "new"
    assert mem.match(2, 2, "AUDÍFONOS INALÁMBRICOS APPLE AIRPODS 4 COLOR BLANCO NUEVOS", "APPLE") == "auto"
    assert mem.match(3, 3, "Apple AirPods 4", "Apple") == "review"
    assert mem.links == {1: 1, 2: 1}
    assert mem.products[1].canonical_name == "Audifonos Inalambricos Apple Airpods 4 - Blanco"
    assert (3, 1, "fuzzy", "pending") in mem.candidates


def test_same_store_never_matches_itself(mem):
    mem.match(1, 1, "Apple AirPods 4 blanco", "Apple")
    # Otra publicación de la MISMA tienda con el mismo nombre → producto aparte
    assert mem.match(2, 1, "Apple AirPods 4 blanco", "Apple") == "new"


def test_gtin_first(mem):
    mem.match(1, 1, "Perfume Rayhaan Aquatica", "Rayhaan", gtin="6297001571330")
    assert mem.match(2, 2, "RYH AQUATICA EDP", "Rayhaan", gtin="6297001571330") == "gtin"
    assert mem.links[2] == mem.links[1]


def test_auto_match_inherits_gtin(mem):
    mem.match(1, 1, "Polerón Club Fleece gris", "Nike")
    assert mem.match(2, 2, "POLERÓN CLUB FLEECE GRIS", "NIKE", gtin="7801234567894") == "auto"
    assert mem.gtins["7801234567894"] == 1   # el producto aprende el código de barras


def test_brand_mismatch(mem):
    mem.match(1, 1, "Polerón Club Fleece gris", "Nike")
    assert mem.match(2, 2, "Polerón Club Fleece gris", "Adidas") == "new"


def test_unrelated_product_is_new(mem):
    mem.match(1, 1, "Apple AirPods 4", "Apple")
    assert mem.match(2, 2, "Apple iPhone 16 128GB negro", "Apple") == "new"
