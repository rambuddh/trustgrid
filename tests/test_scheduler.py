from __future__ import annotations

import os
import time

from trustgrid.services.scheduler import (
    scheduler_status,
    start_background_scheduler,
    stop_background_scheduler,
)


def test_scheduler_disabled_by_default(monkeypatch):
    monkeypatch.delenv("TG_AUTONOMY_INTERVAL_SECONDS", raising=False)
    started = start_background_scheduler()
    assert started is False
    status = scheduler_status()
    assert status["running"] is False
    assert status["interval_seconds"] == 0


def test_scheduler_starts_and_stops(monkeypatch):
    monkeypatch.setenv("TG_AUTONOMY_INTERVAL_SECONDS", "5")
    monkeypatch.setenv("TG_AUTONOMY_STARTUP_DELAY", "0")
    monkeypatch.setenv("TG_AUTONOMY_DRY_RUN", "1")
    # Force no token so cycle becomes a no-op fast.
    monkeypatch.setattr("trustgrid.tg_config.DB_TOKEN_ENV", "", raising=False)
    try:
        started = start_background_scheduler()
        assert started is True
        # allow thread to register
        time.sleep(0.05)
        status = scheduler_status()
        assert status["running"] is True
        assert status["interval_seconds"] == 5
    finally:
        assert stop_background_scheduler(timeout=3.0) is True
    assert scheduler_status()["running"] is False


def test_scheduler_start_is_idempotent(monkeypatch):
    monkeypatch.setenv("TG_AUTONOMY_INTERVAL_SECONDS", "10")
    monkeypatch.setenv("TG_AUTONOMY_STARTUP_DELAY", "0")
    monkeypatch.setattr("trustgrid.tg_config.DB_TOKEN_ENV", "", raising=False)
    try:
        first = start_background_scheduler()
        second = start_background_scheduler()
        assert first is True
        assert second is False  # already running
    finally:
        stop_background_scheduler(timeout=2.0)


def test_env_int_bad_value_falls_back(monkeypatch):
    from trustgrid.services.scheduler import _env_int
    monkeypatch.setenv("TG_AUTONOMY_INTERVAL_SECONDS", "not-a-number")
    assert _env_int("TG_AUTONOMY_INTERVAL_SECONDS", 42) == 42


def test_env_bool_parsing(monkeypatch):
    from trustgrid.services.scheduler import _env_bool
    monkeypatch.setenv("TG_X", "Yes")
    assert _env_bool("TG_X", False) is True
    monkeypatch.setenv("TG_X", "0")
    assert _env_bool("TG_X", True) is False
    monkeypatch.delenv("TG_X", raising=False)
    assert _env_bool("TG_X", True) is True
