from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from trustgrid.tg_config import AI_RECOMMENDATIONS_TABLE, RECOMMENDATIONS_TABLE
from trustgrid.tg_db import json_sql, qry, qry_exec, sql_float, sql_int, sql_quote
from trustgrid.domain.models import RecommendationModel


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fingerprint(rec: RecommendationModel) -> str:
    payload = "||".join([
        rec.recommendation_type,
        rec.entity_type,
        rec.entity_key,
        rec.title,
        json.dumps(rec.proposed_payload, sort_keys=True, default=str),
    ])
    return hashlib.sha1(payload.encode('utf-8')).hexdigest()


def ensure_recommendation_tables(token: str, warehouse_id: str = "") -> None:
    qry_exec(
        f"""
        CREATE TABLE IF NOT EXISTS {RECOMMENDATIONS_TABLE} (
            recommendation_id STRING NOT NULL,
            recommendation_key STRING,
            recommendation_type STRING,
            entity_type STRING,
            entity_key STRING,
            title STRING,
            summary STRING,
            priority STRING,
            confidence_score DOUBLE,
            status STRING,
            evidence_json STRING,
            proposed_payload_json STRING,
            source STRING,
            created_at STRING,
            updated_at STRING,
            acted_at STRING
        ) USING DELTA
        """,
        token,
        warehouse_id,
        context="ensure_recommendations_table",
        raise_on_error=False,
    )


def create_recommendation(
    recommendation: RecommendationModel | dict[str, Any],
    *,
    token: str,
    warehouse_id: str = "",
) -> str:
    ensure_recommendation_tables(token, warehouse_id)
    rec = recommendation if isinstance(recommendation, RecommendationModel) else RecommendationModel(**recommendation)
    key = _fingerprint(rec)
    existing = qry(
        f"SELECT recommendation_id FROM {RECOMMENDATIONS_TABLE} WHERE recommendation_key = {sql_quote(key)} AND status IN ('open','approved','in_progress') ORDER BY updated_at DESC LIMIT 1",
        token,
        warehouse_id,
        context="find_recommendation",
        raise_on_error=False,
    )
    now = _now()
    if existing is not None and not existing.empty:
        rec_id = str(existing.iloc[0].get('recommendation_id') or '')
        qry_exec(
            f"""
            UPDATE {RECOMMENDATIONS_TABLE}
            SET summary = {sql_quote(rec.summary)},
                priority = {sql_quote(rec.priority)},
                confidence_score = {sql_float(rec.confidence_score)},
                evidence_json = {json_sql(rec.evidence)},
                proposed_payload_json = {json_sql(rec.proposed_payload)},
                source = {sql_quote(rec.source)},
                updated_at = {sql_quote(now)}
            WHERE recommendation_id = {sql_quote(rec_id)}
            """,
            token,
            warehouse_id,
            context="update_recommendation",
            raise_on_error=False,
        )
        return rec_id
    rec_id = str(uuid.uuid4())
    qry_exec(
        f"""
        INSERT INTO {RECOMMENDATIONS_TABLE}
          (recommendation_id, recommendation_key, recommendation_type, entity_type, entity_key, title, summary,
           priority, confidence_score, status, evidence_json, proposed_payload_json, source, created_at, updated_at, acted_at)
        VALUES
          ({sql_quote(rec_id)}, {sql_quote(key)}, {sql_quote(rec.recommendation_type)}, {sql_quote(rec.entity_type)},
           {sql_quote(rec.entity_key)}, {sql_quote(rec.title)}, {sql_quote(rec.summary)}, {sql_quote(rec.priority)},
           {sql_float(rec.confidence_score)}, {sql_quote(rec.status)}, {json_sql(rec.evidence)}, {json_sql(rec.proposed_payload)},
           {sql_quote(rec.source)}, {sql_quote(now)}, {sql_quote(now)}, '')
        """,
        token,
        warehouse_id,
        context="insert_recommendation",
        raise_on_error=False,
    )
    return rec_id


def list_recommendations(token: str, warehouse_id: str = "", status: str = "open", limit: int = 50) -> list[dict[str, Any]]:
    ensure_recommendation_tables(token, warehouse_id)
    where = f"WHERE status = {sql_quote(status)}" if status else ""
    df = qry(
        f"SELECT * FROM {RECOMMENDATIONS_TABLE} {where} ORDER BY confidence_score DESC, updated_at DESC LIMIT {sql_int(limit)}",
        token,
        warehouse_id,
        context="list_recommendations",
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    return df.fillna("").to_dict(orient="records")


def summarize_recommendation_queue(token: str, warehouse_id: str = "") -> dict[str, Any]:
    rows = list_recommendations(token, warehouse_id, status="open", limit=250)
    summary = {"open": len(rows), "critical": 0, "high": 0, "medium": 0, "low": 0}
    for row in rows:
        priority = str(row.get("priority") or "medium").lower()
        if priority in summary:
            summary[priority] += 1
    return summary


def promote_ai_recommendations(table_fqn: str, *, token: str, warehouse_id: str = "") -> list[str]:
    ensure_recommendation_tables(token, warehouse_id)
    df = qry(
        f"SELECT rule_name, rule_type, column_name, rule_expression, explanation, confidence_score FROM {AI_RECOMMENDATIONS_TABLE} WHERE table_fqn = {sql_quote(table_fqn)}",
        token,
        warehouse_id,
        context="promote_ai_recommendations",
        raise_on_error=False,
    )
    if df is None or df.empty:
        return []
    created: list[str] = []
    for _, row in df.iterrows():
        model = RecommendationModel(
            recommendation_type="promote_rule",
            entity_type="table",
            entity_key=table_fqn,
            title=str(row.get("rule_name") or row.get("rule_type") or "AI recommendation"),
            summary=str(row.get("explanation") or "Promote AI recommendation into reusable framework assets"),
            priority="medium",
            confidence_score=float(row.get("confidence_score") or 0.0),
            evidence={"column_name": str(row.get("column_name") or "")},
            proposed_payload={
                "rule_type": str(row.get("rule_type") or ""),
                "column_name": str(row.get("column_name") or ""),
                "rule_expression": str(row.get("rule_expression") or ""),
            },
            source="ai_recommendations",
        )
        created.append(create_recommendation(model, token=token, warehouse_id=warehouse_id))
    return created
