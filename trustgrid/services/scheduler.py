"""
trustgrid/services/scheduler.py
Background daemon scheduler for autonomous QA operations.

Drives ``run_autonomy_cycle`` on a fixed cadence inside the Dash Flask
server process.  Opt-in via env var:

    TG_AUTONOMY_INTERVAL_SECONDS   non-zero → enable; default 0 = disabled
    TG_AUTONOMY_DRY_RUN            '0' to actually apply side effects; default dry run
    TG_AUTONOMY_STARTUP_DELAY      seconds before the first tick; default 60

Design:
  * Single daemon thread using ``threading.Event.wait`` — sleeps safely,
    exits cleanly on interpreter shutdown.
  * Startup is idempotent — only one thread per process.
  * All exceptions are logged and swallowed — scheduler never crashes the app.
  * Token + warehouse for the cycle come from startup config (DB_TOKEN_ENV +
    WAREHOUSE_ID) — REST callers use per-request tokens via /autonomy/cycle.
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Any

_log = logging.getLogger("trustgrid.scheduler")
_singleton_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop_event: threading.Event | None = None


def _env_int(name: str, default: int) -> int:
    try:
        return int((os.environ.get(name) or "").strip() or default)
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


def _run_one_cycle(dry_run: bool) -> dict[str, Any] | None:
    try:
        from trustgrid.tg_config import DB_TOKEN_ENV, WAREHOUSE_ID, ENGINEER_MODE
        from trustgrid.services.autonomous_engine import run_autonomy_cycle
    except Exception as exc:
        _log.error("scheduler: failed to import autonomy deps: %s", exc)
        return None
    token = (DB_TOKEN_ENV or "").strip()
    warehouse_id = (WAREHOUSE_ID or "").strip()
    if not token:
        _log.warning("scheduler: no startup token configured — cycle skipped")
        return None
    # Engineer Mode flips dry_run override: when ON, side-effects fire.
    effective_dry_run = dry_run and not ENGINEER_MODE
    summary: dict[str, Any] = {}
    try:
        autonomy = run_autonomy_cycle(
            token, warehouse_id,
            auto_jira=not effective_dry_run,
            auto_slack=not effective_dry_run,
        )
        summary["autonomy"] = autonomy
        _log.info("scheduler: autonomy cycle OK keys=%s",
                  sorted((autonomy or {}).keys()))
    except Exception as exc:
        _log.exception("scheduler: autonomy cycle failed: %s", exc)
    # Auto-discovery — only run in Engineer Mode (heavy AI calls)
    if ENGINEER_MODE:
        try:
            from trustgrid.services.auto_discovery_service import run_auto_discovery_cycle
            disco = run_auto_discovery_cycle(
                token=token,
                warehouse_id=warehouse_id,
                auto_promote=True,
                max_tables=10,
            )
            summary["auto_discovery"] = {
                "tables_scanned": disco.get("tables_scanned"),
                "total_new": disco.get("total_new"),
                "total_promoted": disco.get("total_promoted"),
            }
        except Exception as exc:
            _log.exception("scheduler: auto-discovery failed: %s", exc)
    return summary or None


def _loop(interval: int, startup_delay: int, dry_run: bool) -> None:
    assert _stop_event is not None
    if startup_delay > 0:
        if _stop_event.wait(startup_delay):
            return
    while not _stop_event.is_set():
        _run_one_cycle(dry_run)
        if _stop_event.wait(interval):
            return


def start_background_scheduler(server=None) -> bool:
    """Start the daemon if ``TG_AUTONOMY_INTERVAL_SECONDS`` > 0.  Idempotent
    — repeated calls are no-ops.  ``server`` is accepted for parity with
    ``register_rest_api`` but unused here."""
    global _thread, _stop_event
    with _singleton_lock:
        if _thread and _thread.is_alive():
            return False
        interval = _env_int("TG_AUTONOMY_INTERVAL_SECONDS", 0)
        if interval <= 0:
            _log.info("scheduler: disabled (TG_AUTONOMY_INTERVAL_SECONDS=%s)", interval)
            return False
        dry_run = _env_bool("TG_AUTONOMY_DRY_RUN", True)
        startup_delay = _env_int("TG_AUTONOMY_STARTUP_DELAY", 60)
        _stop_event = threading.Event()
        _thread = threading.Thread(
            target=_loop,
            args=(interval, startup_delay, dry_run),
            name="trustgrid-autonomy-scheduler",
            daemon=True,
        )
        _thread.start()
        _log.info("scheduler: started (interval=%ss, dry_run=%s, startup_delay=%ss)",
                  interval, dry_run, startup_delay)
        return True


def stop_background_scheduler(timeout: float = 5.0) -> bool:
    """Signal stop and wait briefly.  Safe to call when not running."""
    global _thread, _stop_event
    with _singleton_lock:
        if not _thread or not _stop_event:
            return False
        _stop_event.set()
        _thread.join(timeout=timeout)
        alive = _thread.is_alive()
        if not alive:
            _thread = None
            _stop_event = None
        return not alive


def scheduler_status() -> dict[str, Any]:
    running = bool(_thread and _thread.is_alive())
    return {
        "running": running,
        "interval_seconds": _env_int("TG_AUTONOMY_INTERVAL_SECONDS", 0),
        "dry_run": _env_bool("TG_AUTONOMY_DRY_RUN", True),
    }


__all__ = [
    "start_background_scheduler",
    "stop_background_scheduler",
    "scheduler_status",
]
