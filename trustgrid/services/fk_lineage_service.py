"""
trustgrid/services/fk_lineage_service.py
Discovers foreign-key relationships and builds a joinable graph for a set of tables.

Combines:
  1. Unity Catalog constraint metadata
  2. User-declared overrides stored in qa_fk_declarations
  3. Entity relationships stored in Phase 1 relationship registry
  4. Column-name + sampled-data inference when no constraints exist
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
import uuid

import pandas as pd

from trustgrid.tg_config import FK_DECLARATIONS_TABLE
from trustgrid.tg_db import qry, qry_exec, sql_bool, sql_float, sql_quote, uc_fk_relationships, uc_columns
from trustgrid.services.framework_registry_service import get_entity_relationship_edges, upsert_entity_relationship

_log = logging.getLogger("trustgrid.fk_lineage")


def _sanitize(v: str) -> str:
    return (v or "").replace("'", "''")


def _table_exists(table_fqn: str, token: str, warehouse_id: str = "") -> bool:
    parts = (table_fqn or '').split('.')
    if len(parts) != 3:
        return False
    catalog, schema, table = parts
    df = qry(f"SHOW TABLES IN {catalog}.{schema}", token, warehouse_id, context='fk_table_exists')
    if df is None or df.empty:
        return False
    cols = {c.lower(): c for c in df.columns}
    name_col = cols.get('tableName'.lower()) or cols.get('tablename') or cols.get('table_name') or list(df.columns)[-1]
    return table in set(df[name_col].astype(str).tolist())


def _ensure_fk_declarations_table(token: str, warehouse_id: str = "") -> bool:
    ddl = f"""
    CREATE TABLE IF NOT EXISTS {FK_DECLARATIONS_TABLE} (
      fk_id STRING,
      source_table STRING,
      source_column STRING,
      ref_table STRING,
      ref_column STRING,
      constraint_name STRING,
      is_user_declared BOOLEAN,
      created_by STRING,
      created_at TIMESTAMP
    ) USING DELTA
    """
    return qry_exec(ddl, token, warehouse_id, context='ensure_fk_declarations')


def _load_declared_fk_edges(table_fqns: list[str], token: str, warehouse_id: str = "") -> list[dict[str, Any]]:
    if not _table_exists(FK_DECLARATIONS_TABLE, token, warehouse_id):
        return []
    placeholders = ", ".join(sql_quote(t) for t in table_fqns)
    df_decl = qry(
        f"""SELECT source_table, source_column, ref_table, ref_column, constraint_name, is_user_declared
            FROM {FK_DECLARATIONS_TABLE}
            WHERE source_table IN ({placeholders}) OR ref_table IN ({placeholders})""",
        token, warehouse_id, context='fk_declarations'
    )
    if df_decl is None or df_decl.empty:
        return []
    edges = []
    for _, row in df_decl.iterrows():
        edges.append({
            'source_table': str(row.get('source_table', '')),
            'source_column': str(row.get('source_column', '')),
            'ref_table': str(row.get('ref_table', '')),
            'ref_column': str(row.get('ref_column', '')),
            'constraint_name': str(row.get('constraint_name', '')),
            'is_user_declared': 'true',
            'source': 'declared',
            'confidence': 1.0,
            'evidence': 'Stored approved FK declaration',
        })
    return edges


def _sample_overlap(source_table: str, source_column: str, ref_table: str, ref_column: str, token: str, warehouse_id: str = "") -> tuple[float, int, int]:
    sql_src = f"SELECT DISTINCT CAST({source_column} AS STRING) AS v FROM {source_table} WHERE {source_column} IS NOT NULL LIMIT 200"
    sql_ref = f"SELECT DISTINCT CAST({ref_column} AS STRING) AS v FROM {ref_table} WHERE {ref_column} IS NOT NULL LIMIT 500"
    src_df = qry(sql_src, token, warehouse_id, context='fk_sample_src')
    ref_df = qry(sql_ref, token, warehouse_id, context='fk_sample_ref')
    if src_df is None or ref_df is None or src_df.empty or ref_df.empty:
        return 0.0, 0, 0
    src_vals = {str(v) for v in src_df.iloc[:, 0].dropna().tolist() if str(v).strip()}
    ref_vals = {str(v) for v in ref_df.iloc[:, 0].dropna().tolist() if str(v).strip()}
    if not src_vals or not ref_vals:
        return 0.0, len(src_vals), len(ref_vals)
    overlap = len(src_vals & ref_vals)
    ratio = overlap / max(1, len(src_vals))
    return ratio, len(src_vals), len(ref_vals)


def _normalize_col(name: str) -> str:
    n = (name or '').lower().strip()
    for suffix in ('_id', 'id'):
        if n.endswith(suffix):
            n = n[:-len(suffix)]
            break
    return n.strip('_')


def discover_fk_candidates(table_fqns: list[str], token: str, warehouse_id: str = "") -> list[dict[str, Any]]:
    table_set = set(table_fqns)
    candidates: list[dict[str, Any]] = []
    seen = set()

    # Explicit UC constraints
    for fqn in table_fqns:
        try:
            df = uc_fk_relationships(fqn, token, warehouse_id)
        except Exception as exc:
            _log.debug('uc_fk_relationships failed for %s: %s', fqn, exc)
            df = pd.DataFrame()
        if df is None or df.empty:
            continue
        for _, row in df.iterrows():
            src = str(row.get('source_table', ''))
            ref = str(row.get('ref_table', ''))
            if src not in table_set or ref not in table_set:
                continue
            key = (src, str(row.get('source_column', '')), ref, str(row.get('ref_column', '')))
            if key in seen:
                continue
            seen.add(key)
            candidates.append({
                'source_table': src,
                'source_column': str(row.get('source_column', '')),
                'ref_table': ref,
                'ref_column': str(row.get('ref_column', '')),
                'constraint_name': str(row.get('constraint_name', '')),
                'is_user_declared': 'false',
                'source': 'unity_catalog',
                'confidence': 1.0,
                'evidence': 'Unity Catalog FK constraint',
            })

    # Approved stored declarations
    for row in _load_declared_fk_edges(table_fqns, token, warehouse_id):
        key = (row['source_table'], row['source_column'], row['ref_table'], row['ref_column'])
        if key in seen:
            continue
        seen.add(key)
        candidates.append(row)

    # Phase 1 relationship registry
    for row in get_entity_relationship_edges(table_fqns, token, warehouse_id):
        key = (row['source_table'], row['source_column'], row['ref_table'], row['ref_column'])
        if key in seen:
            continue
        seen.add(key)
        candidates.append(row)

    # AI/heuristic inference from columns + data
    columns_by_table: dict[str, list[dict[str, Any]]] = {}
    for fqn in table_fqns:
        try:
            cols = uc_columns(fqn, token)
        except Exception:
            cols = []
        normalized = []
        for c in cols:
            name = str(c.get('name') or c.get('column_name') or '')
            dtype = str(c.get('type') or c.get('type_text') or c.get('data_type') or '').lower()
            if not name:
                continue
            normalized.append({'name': name, 'norm': _normalize_col(name), 'dtype': dtype})
        columns_by_table[fqn] = normalized

    for src_table, src_cols in columns_by_table.items():
        for ref_table, ref_cols in columns_by_table.items():
            if src_table == ref_table:
                continue
            for src in src_cols:
                src_name = src['name']
                if not (src_name.lower().endswith('_id') or src_name.lower() == 'id'):
                    continue
                for ref in ref_cols:
                    ref_name = ref['name']
                    names_match = src_name.lower() == ref_name.lower() or (src['norm'] and src['norm'] == ref['norm'])
                    if not names_match:
                        continue
                    key = (src_table, src_name, ref_table, ref_name)
                    if key in seen:
                        continue
                    ratio, src_count, ref_count = _sample_overlap(src_table, src_name, ref_table, ref_name, token, warehouse_id)
                    if ratio < 0.5:
                        continue
                    seen.add(key)
                    confidence = round(min(0.99, 0.55 + ratio * 0.35 + (0.05 if src_name.lower() == ref_name.lower() else 0.0)), 2)
                    candidates.append({
                        'source_table': src_table,
                        'source_column': src_name,
                        'ref_table': ref_table,
                        'ref_column': ref_name,
                        'constraint_name': f"ai_{src_table.split('.')[-1]}_{src_name}_{ref_table.split('.')[-1]}",
                        'is_user_declared': 'false',
                        'source': 'inferred',
                        'confidence': confidence,
                        'evidence': f"name match + sampled overlap {ratio:.0%} ({src_count} source / {ref_count} ref distinct values)",
                    })
    candidates.sort(key=lambda x: (-float(x.get('confidence') or 0), x.get('source_table', ''), x.get('ref_table', '')))
    return candidates


def get_fk_graph(table_fqns: list[str], token: str, warehouse_id: str = "") -> dict[str, list[dict[str, str]]]:
    graph: dict[str, list[dict[str, str]]] = {t: [] for t in table_fqns}
    table_set = set(table_fqns)
    for row in discover_fk_candidates(table_fqns, token, warehouse_id):
        src = row.get('source_table', '')
        ref = row.get('ref_table', '')
        if src not in table_set or ref not in table_set:
            continue
        edge = {
            'source_column': row.get('source_column', ''),
            'ref_table': ref,
            'ref_column': row.get('ref_column', ''),
            'constraint_name': row.get('constraint_name', ''),
            'is_user_declared': 'true' if row.get('source') in {'declared', 'relationship_registry'} else 'false',
        }
        if edge not in graph[src]:
            graph[src].append(edge)
    return graph


def save_fk_declaration(source_table: str, source_column: str, ref_table: str, ref_column: str, token: str, warehouse_id: str = "", constraint_name: str = "", created_by: str = "app_user") -> bool:
    _ensure_fk_declarations_table(token, warehouse_id)
    now = datetime.now(timezone.utc).isoformat()
    fk_id = str(uuid.uuid4())
    cname = constraint_name or f"user_{source_table.split('.')[-1]}_{source_column}"
    sql = f"""
    INSERT INTO {FK_DECLARATIONS_TABLE}
      (fk_id, source_table, source_column, ref_table, ref_column, constraint_name,
       is_user_declared, created_by, created_at)
    VALUES
      ({sql_quote(fk_id)}, {sql_quote(source_table)}, {sql_quote(source_column)},
       {sql_quote(ref_table)}, {sql_quote(ref_column)}, {sql_quote(cname)},
       {sql_bool(True)}, {sql_quote(created_by)}, CAST({sql_quote(now)} AS TIMESTAMP))
    """
    ok = qry_exec(sql, token, warehouse_id, context='save_fk_declaration')
    if ok:
        try:
            upsert_entity_relationship(
                left_table=source_table,
                left_column=source_column,
                right_table=ref_table,
                right_column=ref_column,
                join_condition=f"{source_table}.{source_column} = {ref_table}.{ref_column}",
                relationship_type='fk',
                confidence_score=1.0,
                evidence='Approved FK declaration from cross-table rules UI',
                status='approved',
                source='declared',
                created_by=created_by,
                token=token,
                warehouse_id=warehouse_id,
            )
        except Exception as exc:
            _log.debug('relationship registry upsert skipped: %s', exc)
    return ok


def fk_graph_to_join_hints(graph: dict[str, list[dict]]) -> list[str]:
    hints = []
    for src_table, edges in graph.items():
        src_short = src_table.split('.')[-1]
        for e in edges:
            ref_short = e['ref_table'].split('.')[-1]
            declared = ' [user-declared]' if e.get('is_user_declared') == 'true' else ''
            hints.append(f"{src_short}.{e['source_column']} → {ref_short}.{e['ref_column']}{declared}")
    return hints
