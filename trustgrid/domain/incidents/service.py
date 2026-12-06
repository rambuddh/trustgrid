from __future__ import annotations

from typing import Any

from trustgrid.services.incident_service import incident_stats, list_open_incidents


def get_incident_queue_snapshot(token: str, warehouse_id: str = "", limit: int = 25) -> dict[str, Any]:
    rows = list_open_incidents(token, warehouse_id, limit=limit)
    stats = incident_stats(token, warehouse_id)
    return {
        "stats": stats,
        "rows": rows,
        "open": len(rows),
        "has_critical": any(str(r.get("severity") or "").lower() == "critical" for r in rows),
    }


def group_incidents_by_table(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = str(row.get("table_fqn") or "unknown")
        item = grouped.setdefault(key, {"table_fqn": key, "incident_count": 0, "critical_count": 0, "owners": set()})
        item["incident_count"] += 1
        if str(row.get("severity") or "").lower() == "critical":
            item["critical_count"] += 1
        owner = str(row.get("owner") or "").strip()
        if owner:
            item["owners"].add(owner)
    results = []
    for item in grouped.values():
        results.append({
            **item,
            "owners": sorted(item["owners"]),
        })
    results.sort(key=lambda r: (-int(r["critical_count"]), -int(r["incident_count"]), r["table_fqn"]))
    return results
