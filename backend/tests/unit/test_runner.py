"""Prueba la orquestación sin base de datos: el repositorio se reemplaza por uno
en memoria y las páginas se descargan del servidor local."""

from contextlib import nullcontext

import pytest

from miru.ingest import runner
from miru.ingest.fetcher import Fetcher
from miru.ingest.repository import DueListing
from miru.process.processor import ProcessSummary
from tests.support.http_server import serve


class FakeEngine:
    def begin(self):
        return nullcontext(object())


class FakeRepo:
    def __init__(self, due):
        self.due = due
        self.saved = []        # (listing_id, http_status, nuevo estado)
        self.finished = None
        self.fail_on_save = False

    def install(self, monkeypatch):
        monkeypatch.setattr(runner.repo, "create_run", lambda conn, trigger: 99)
        monkeypatch.setattr(
            runner.repo, "claim_due", lambda conn, limit, lease_minutes, listing_ids=None: self.due[:limit]
        )
        monkeypatch.setattr(runner.repo, "set_run_due", lambda conn, run_id, due: None)
        monkeypatch.setattr(runner.repo, "save_fetch", self.save_fetch)
        monkeypatch.setattr(runner.repo, "finish_run", self.finish_run)
        monkeypatch.setattr(runner, "match_pending", lambda engine: None)
        # El procesamiento se prueba aparte: aquí "todo lo descargado se cargó bien"
        monkeypatch.setattr(
            runner, "process_pending",
            lambda engine, run_id, only_this_run: ProcessSummary(
                sum(1 for s in self.saved if s[1] == 200), 0, 0),
        )

    def save_fetch(self, conn, *, run_id, listing_id, result, fetched_at, update):
        if self.fail_on_save:
            raise RuntimeError("se cayó la base")
        self.saved.append((listing_id, result.http_status, update.status))
        return len(self.saved)

    def finish_run(self, conn, run_id, *, status, fetched_ok, fetched_failed, error):
        self.finished = {"status": status, "ok": fetched_ok, "failed": fetched_failed, "error": error}


@pytest.fixture(scope="module")
def base_url():
    with serve() as url:
        yield url


@pytest.fixture
def fetcher():
    return Fetcher(user_agent="miru-tests", timeout_seconds=1.0, per_domain_delay_seconds=0)


def _due(base_url, *specs):
    return [DueListing(i, f"{base_url}{path}", domain, 6, 0) for i, (path, domain) in enumerate(specs, 1)]


def test_mixed_results(monkeypatch, fetcher, base_url):
    fake = FakeRepo(_due(base_url, ("/ok", "a.cl"), ("/404", "a.cl"), ("/500", "b.cl"), ("/gzip", "c.cl")))
    fake.install(monkeypatch)

    summary = runner.run_ingestion(FakeEngine(), fetcher, workers=3)

    assert summary.run_id == 99
    assert summary.status == "partial"
    assert (summary.due, summary.fetched_ok, summary.fetched_failed) == (4, 2, 2)
    assert sorted(fake.saved) == [
        (1, 200, "active"), (2, 404, "not_found"), (3, 500, "error"), (4, 200, "active"),
    ]
    assert fake.finished == {"status": "partial", "ok": 2, "failed": 2, "error": None}


def test_all_failed(monkeypatch, fetcher, base_url):
    fake = FakeRepo(_due(base_url, ("/403", "a.cl"), ("/500", "b.cl")))
    fake.install(monkeypatch)
    assert runner.run_ingestion(FakeEngine(), fetcher).status == "failed"


def test_nothing_due(monkeypatch, fetcher):
    fake = FakeRepo([])
    fake.install(monkeypatch)
    summary = runner.run_ingestion(FakeEngine(), fetcher)
    assert summary.status == "success"
    assert summary.due == 0
    assert fake.saved == []


def test_batch_size_limits_work(monkeypatch, fetcher, base_url):
    fake = FakeRepo(_due(base_url, *[("/ok", f"t{i}.cl") for i in range(5)]))
    fake.install(monkeypatch)
    assert runner.run_ingestion(FakeEngine(), fetcher, batch_size=2).due == 2


def test_unexpected_error_marks_run_failed(monkeypatch, fetcher, base_url):
    fake = FakeRepo(_due(base_url, ("/ok", "a.cl")))
    fake.fail_on_save = True
    fake.install(monkeypatch)
    with pytest.raises(RuntimeError):
        runner.run_ingestion(FakeEngine(), fetcher)
    assert fake.finished["status"] == "failed"
    assert "se cayó la base" in fake.finished["error"]
