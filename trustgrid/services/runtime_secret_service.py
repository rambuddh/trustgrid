from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()
_REGISTRY: dict[str, dict[str, Any]] = {}

# Multi-worker (gunicorn) deployments such as Databricks Apps spawn N worker
# processes — each gets its OWN copy of this module's globals.  Without
# cross-worker persistence, "Save AI settings" stores the secret in worker A
# and "Validate / Call AI" runs in worker B → registry empty → looks like the
# settings never saved.  Persist registry to a shared file so every worker
# sees the same data.
_PERSIST_PATH = Path(os.environ.get(
    "TG_RUNTIME_REGISTRY_PATH",
    "/tmp/tg_runtime_registry.json",
))


def _load_from_disk() -> None:
    try:
        if _PERSIST_PATH.exists():
            with _PERSIST_PATH.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                _REGISTRY.update(data)
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[runtime_secret_service] load failed: {type(exc).__name__}: {exc}",
              file=sys.stderr, flush=True)


def _flush_to_disk() -> None:
    try:
        _PERSIST_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PERSIST_PATH.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(_REGISTRY, fh)
        tmp.replace(_PERSIST_PATH)
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[runtime_secret_service] flush failed: {type(exc).__name__}: {exc}",
              file=sys.stderr, flush=True)


_load_from_disk()

DEFAULT_ALIASES = {
    "databricks_token": {"secret_type": "token", "description": "Databricks PAT or OAuth access token"},
    "sql_warehouse_id": {"secret_type": "warehouse", "description": "Databricks SQL warehouse id"},
    "ai_gateway_url": {"secret_type": "endpoint", "description": "Databricks AI gateway url"},
    "ai_gateway_model": {"secret_type": "model", "description": "Databricks AI gateway model"},
    "serving_endpoint": {"secret_type": "endpoint", "description": "Databricks model serving endpoint"},
    "slack_webhook": {"secret_type": "webhook", "description": "Slack incoming webhook"},
    "teams_webhook": {"secret_type": "webhook", "description": "Microsoft Teams webhook"},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def alias_ref(name: str) -> str:
    return f"alias:{str(name or '').strip()}"


def is_alias_ref(value: str) -> bool:
    return str(value or "").strip().startswith("alias:")


def resolve_runtime_value(value: str, fallback: str = "") -> str:
    raw = str(value or "").strip()
    # Strip alias-prefixed fallbacks — fallbacks must be concrete values, never
    # another alias reference (otherwise a missing secret leaks "alias:foo"
    # literally into AI URL/model fields and crashes the request).
    safe_fallback = "" if str(fallback or "").strip().startswith("alias:") \
        else str(fallback or "").strip()
    if not raw:
        return safe_fallback
    if not raw.startswith("alias:"):
        return raw
    alias = raw.split(":", 1)[1].strip()
    meta = get_secret(alias)
    return str(meta.get("value") or safe_fallback or "")


def register_secret(alias: str, value: str, *, secret_type: str = "secret", source: str = "session", description: str = "", temporary: bool = True) -> dict[str, Any]:
    clean_alias = str(alias or "").strip()
    if not clean_alias:
        raise ValueError("Alias is required")
    with _LOCK:
        payload = {
            "alias": clean_alias,
            "value": str(value or "").strip(),
            "secret_type": str(secret_type or "secret").strip(),
            "source": str(source or "session").strip(),
            "description": str(description or "").strip(),
            "temporary": bool(temporary),
            "set_at": _now(),
            "is_loaded": bool(str(value or "").strip()),
            "masked_value": _mask(str(value or "").strip()),
        }
        _REGISTRY[clean_alias] = payload
        _flush_to_disk()
        return {k: v for k, v in payload.items() if k != "value"}


def preload_defaults() -> None:
    with _LOCK:
        for alias, meta in DEFAULT_ALIASES.items():
            _REGISTRY.setdefault(alias, {
                "alias": alias,
                "value": "",
                "secret_type": meta.get("secret_type", "secret"),
                "source": "startup",
                "description": meta.get("description", ""),
                "temporary": True,
                "set_at": "",
                "is_loaded": False,
                "masked_value": "",
            })


def get_secret(alias: str) -> dict[str, Any]:
    # Reload from disk so this worker sees writes made by sibling workers.
    with _LOCK:
        _load_from_disk()
        preload_defaults()
        meta = dict(_REGISTRY.get(str(alias or "").strip(), {}))
    return meta


def list_secret_metadata() -> list[dict[str, Any]]:
    preload_defaults()
    with _LOCK:
        items = []
        for alias in sorted(_REGISTRY):
            meta = dict(_REGISTRY[alias])
            meta.pop("value", None)
            items.append(meta)
        return items


def describe_aliases() -> dict[str, Any]:
    items = list_secret_metadata()
    loaded = [x for x in items if x.get("is_loaded")]
    return {
        "count": len(items),
        "loaded_count": len(loaded),
        "aliases": items,
    }


def _mask(value: str) -> str:
    raw = str(value or "")
    if not raw:
        return ""
    if len(raw) <= 6:
        return "*" * len(raw)
    return raw[:2] + ("*" * max(2, len(raw) - 4)) + raw[-2:]
