"""
trustgrid/services/rule_pack_service.py
Rule pack management — versioning, comparison, activation.

A "rule pack" is a named, versioned bundle of rule templates (and optional
instance bindings) that can be applied wholesale to a table or domain.
Packs live in their own Delta table so they can be:

  - versioned (each save = new version; prior versions preserved)
  - diffed (compare two versions)
  - activated / deactivated as a set

This module is pure logic + DDL.  Callers (callbacks, REST endpoints) pass in
token + warehouse_id; no Dash state leakage.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from trustgrid.tg_db import qry, qry_exec
from trustgrid.tg_config import DynamicTableRef
RULE_PACKS_TABLE = DynamicTableRef("qa_rule_packs")


@dataclass
class RulePack:
    pack_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    pack_name: str = ""
    version: int = 1
    description: str = ""
    domain: str = ""
    layer: str = ""                       # bronze | silver | gold
    templates: list[dict[str, Any]] = field(default_factory=list)
    is_active: bool = True
    created_by: str = "system"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def _sanitize(v: str) -> str:
    return (v or "").replace("'", "''")


def ensure_rule_packs_table(token: str, warehouse_id: str = "") -> bool:
    ddl = f"""
    CREATE TABLE IF NOT EXISTS {RULE_PACKS_TABLE} (
        pack_id STRING NOT NULL,
        pack_name STRING NOT NULL,
        version INT NOT NULL,
        description STRING,
        domain STRING,
        layer STRING,
        templates STRING,
        is_active BOOLEAN,
        created_by STRING,
        created_at STRING
    ) USING DELTA
    """
    return bool(qry_exec(ddl, token, warehouse_id, context="ensure_rule_packs"))


def _next_version(pack_name: str, token: str, warehouse_id: str) -> int:
    sql = f"""
    SELECT MAX(version) AS v FROM {RULE_PACKS_TABLE}
    WHERE pack_name = '{_sanitize(pack_name)}'
    """
    try:
        df = qry(sql, token, warehouse_id, context="rule_pack_max_version")
    except Exception:
        return 1
    if df is None or df.empty:
        return 1
    v = df.iloc[0].get("v")
    try:
        return int(v) + 1 if v is not None and int(v) > 0 else 1
    except Exception:
        return 1


def save_pack(pack: RulePack | dict, *, token: str, warehouse_id: str = "") -> RulePack:
    """Insert a new version of a pack.  Never updates in place — each save
    creates a new row with ``version = max(prior) + 1``."""
    if isinstance(pack, dict):
        pack = RulePack(**{k: v for k, v in pack.items() if k in RulePack.__dataclass_fields__})
    if not pack.pack_name.strip():
        raise ValueError("pack_name is required")

    ensure_rule_packs_table(token, warehouse_id)
    pack.version = _next_version(pack.pack_name, token, warehouse_id)
    pack.pack_id = pack.pack_id or str(uuid.uuid4())
    templates_json = json.dumps(pack.templates or [], default=str)
    sql = f"""
    INSERT INTO {RULE_PACKS_TABLE}
      (pack_id, pack_name, version, description, domain, layer, templates,
       is_active, created_by, created_at)
    VALUES
      ('{_sanitize(pack.pack_id)}', '{_sanitize(pack.pack_name)}',
       {int(pack.version)}, '{_sanitize(pack.description)}',
       '{_sanitize(pack.domain)}', '{_sanitize(pack.layer)}',
       '{_sanitize(templates_json)}', {str(bool(pack.is_active)).lower()},
       '{_sanitize(pack.created_by)}', '{_sanitize(pack.created_at)}')
    """
    qry_exec(sql, token, warehouse_id, context="save_rule_pack")
    return pack


def list_packs(*, token: str, warehouse_id: str = "", active_only: bool = False,
               limit: int = 200) -> list[dict[str, Any]]:
    where = "WHERE is_active = true" if active_only else ""
    sql = f"""
    SELECT pack_id, pack_name, version, description, domain, layer,
           templates, is_active, created_by, created_at
    FROM {RULE_PACKS_TABLE}
    {where}
    ORDER BY pack_name ASC, version DESC
    LIMIT {int(limit)}
    """
    df = qry(sql, token, warehouse_id, context="list_rule_packs")
    if df is None or df.empty:
        return []
    out: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        item = row.to_dict()
        raw = item.get("templates") or "[]"
        try:
            item["templates"] = json.loads(raw) if isinstance(raw, str) else (raw or [])
        except Exception:
            item["templates"] = []
        out.append(item)
    return out


def get_latest_pack(pack_name: str, *, token: str, warehouse_id: str = "") -> dict[str, Any] | None:
    sql = f"""
    SELECT pack_id, pack_name, version, description, domain, layer,
           templates, is_active, created_by, created_at
    FROM {RULE_PACKS_TABLE}
    WHERE pack_name = '{_sanitize(pack_name)}'
    ORDER BY version DESC
    LIMIT 1
    """
    df = qry(sql, token, warehouse_id, context="get_latest_rule_pack")
    if df is None or df.empty:
        return None
    item = df.iloc[0].to_dict()
    raw = item.get("templates") or "[]"
    try:
        item["templates"] = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except Exception:
        item["templates"] = []
    return item


def diff_packs(pack_a: dict[str, Any], pack_b: dict[str, Any]) -> dict[str, Any]:
    """Pure-function template-level diff between two pack versions.

    Templates are keyed by ``template_name``.  Returns added / removed / changed
    template lists so UI can render a side-by-side comparison.
    """
    def _by_name(templates) -> dict[str, dict]:
        return {str(t.get("template_name") or t.get("name") or ""): t
                for t in (templates or []) if isinstance(t, dict)}

    a = _by_name(pack_a.get("templates", []))
    b = _by_name(pack_b.get("templates", []))

    added = [b[n] for n in b if n and n not in a]
    removed = [a[n] for n in a if n and n not in b]
    changed: list[dict[str, Any]] = []
    for n in a:
        if n in b and a[n] != b[n]:
            changed.append({"template_name": n, "from": a[n], "to": b[n]})

    return {
        "pack_name": pack_a.get("pack_name") or pack_b.get("pack_name"),
        "from_version": pack_a.get("version"),
        "to_version": pack_b.get("version"),
        "added": added,
        "removed": removed,
        "changed": changed,
        "is_identical": not (added or removed or changed),
    }


def set_pack_active(pack_name: str, version: int, *, active: bool, token: str, warehouse_id: str = "") -> bool:
    sql = f"""
    UPDATE {RULE_PACKS_TABLE}
    SET is_active = {str(bool(active)).lower()}
    WHERE pack_name = '{_sanitize(pack_name)}' AND version = {int(version)}
    """
    return bool(qry_exec(sql, token, warehouse_id, context="set_rule_pack_active"))


__all__ = [
    "RULE_PACKS_TABLE",
    "RulePack",
    "ensure_rule_packs_table",
    "save_pack",
    "list_packs",
    "get_latest_pack",
    "diff_packs",
    "set_pack_active",
]
