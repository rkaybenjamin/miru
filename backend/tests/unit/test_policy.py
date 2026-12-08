from datetime import UTC, datetime, timedelta

import pytest

from miru.ingest.policy import Outcome, backoff_minutes, classify, next_state

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("status", "error", "expected"),
    [
        (200, None, Outcome.SUCCESS),
        (204, None, Outcome.SUCCESS),
        (404, None, Outcome.NOT_FOUND),
        (410, None, Outcome.NOT_FOUND),
        (403, None, Outcome.BLOCKED),
        (429, None, Outcome.BLOCKED),
        (500, None, Outcome.TRANSIENT),
        (503, None, Outcome.TRANSIENT),
        (None, "timeout", Outcome.TRANSIENT),
        (200, "cuerpo demasiado grande", Outcome.TRANSIENT),
    ],
)
def test_classify(status, error, expected):
    assert classify(status, error) is expected


def test_backoff_grows_and_is_capped_by_interval():
    assert [backoff_minutes(n, 24) for n in (1, 2, 3, 4)] == [15, 30, 60, 120]
    assert backoff_minutes(10, 1) == 60  # nunca más que el intervalo normal


def test_success_resets_failures_and_schedules_normally():
    u = next_state(Outcome.SUCCESS, now=NOW, interval_hours=6, previous_failures=3, max_failures=5)
    assert u.status == "active"
    assert u.consecutive_failures == 0
    assert u.next_check_at == NOW + timedelta(hours=6)
    assert u.succeeded


def test_transient_failure_uses_backoff():
    u = next_state(Outcome.TRANSIENT, now=NOW, interval_hours=6, previous_failures=1, max_failures=5)
    assert u.status == "error"
    assert u.consecutive_failures == 2
    assert u.next_check_at == NOW + timedelta(minutes=30)
    assert not u.succeeded


def test_not_found_stops_checking():
    u = next_state(Outcome.NOT_FOUND, now=NOW, interval_hours=6, previous_failures=0, max_failures=5)
    assert u.status == "not_found"


def test_blocked_after_two_rejections_in_a_row():
    u = next_state(Outcome.BLOCKED, now=NOW, interval_hours=6, previous_failures=0, max_failures=5)
    assert u.status == "error"          # el primero puede ser un tropiezo puntual
    u = next_state(Outcome.BLOCKED, now=NOW, interval_hours=6, previous_failures=1, max_failures=5)
    assert u.status == "blocked"
    assert u.consecutive_failures == 2


def test_many_network_errors_fall_back_to_normal_interval():
    u = next_state(Outcome.TRANSIENT, now=NOW, interval_hours=24, previous_failures=4, max_failures=5)
    assert u.status == "error"
    assert u.next_check_at == NOW + timedelta(hours=24)
