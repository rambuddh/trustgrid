"""
trustgrid/services/ai_cross_table_service.py
AI-driven cross-table rule generation.

Given a bundle of tables (e.g. grandparent → parent → product), the service:
  1. Builds a profile of each table (columns, stats, sample values)
  2. Discovers FK relationships between them
  3. Assembles a rich multi-table schema prompt
  4. Calls AI to generate SQL rules that JOIN across the tables
  5. Validates the returned SQL before returning it to the caller

The AI receives enough context to generate rules like:
  - Referential integrity: every product.parent_id must exist in parents.parent_id
  - Temporal ordering: product.launch_date >= parent.launch_date >= grandparent.launch_date
  - Single-parent: each product maps to exactly one parent
  - Cardinality guards: a parent with no products may be an orphan
"""
from __future__ import annotations

import json
import logging
from typing import Any

from trustgrid.tg_ai import call_ai, _parse_ai_json
from trustgrid.services.ai_qa_service import build_table_profile
from trustgrid.services.fk_lineage_service import get_fk_graph, fk_graph_to_join_hints
from trustgrid.services.cross_table_rule_service import validate_cross_table_sql, extract_involved_tables

_log = logging.getLogger("trustgrid.ai_cross_table")


def _profile_summary(profile: dict) -> str:
    """Condense a table profile into a compact prompt-friendly string."""
    cols = profile.get("columns", [])
    col_lines = []
    for c in cols[:30]:  # cap at 30 cols to keep prompt tight
        name = c.get("column_name") or c.get("name", "")
        dtype = c.get("dtype", "unknown")
        null_rate = c.get("null_rate", 0.0)
        samples = c.get("sample_values", [])[:3]
        col_lines.append(
            f"  {name} ({dtype}, null_rate={null_rate:.0%}, samples={samples})"
        )
    pk_hint = ", ".join(profile.get("primary_key_columns") or []) or "unknown"
    return (
        f"Table: {profile.get('table_fqn', '?')}\n"
        f"Rows (sample): {profile.get('sample_rows', '?')}\n"
        f"Primary key hint: {pk_hint}\n"
        f"Columns:\n" + "\n".join(col_lines)
    )


_SCHEMA_HINT = """{
  "rules": [
    {
      "rule_name": "snake_case_name",
      "rule_description": "plain-English description",
      "severity": "critical|warning|info",
      "involved_tables": ["catalog.schema.table1", "catalog.schema.table2"],
      "full_sql": "SELECT ... FROM ... JOIN ... WHERE ...",
      "rule_category": "referential_integrity|hierarchy_consistency|temporal_ordering|cardinality|custom",
      "confidence": 0.85,
      "explanation": "why this rule matters"
    }
  ]
}"""


def generate_cross_table_rules(
    table_fqns: list[str],
    token: str,
    warehouse_id: str = "",
    business_context: str = "",
    extra_hints: str = "",
    provider: str = "databricks",
    model: str = "",
    api_key: str = "",
    endpoint: str = "",
    databricks_mode: str = "",
    gateway_url: str = "",
    max_rules: int = 8,
) -> list[dict[str, Any]]:
    """
    Given a list of tables, ask AI to generate cross-table SQL QA rules.

    Returns a list of validated rule dicts:
    [{"rule_name", "rule_description", "severity", "full_sql",
      "involved_tables", "rule_category", "confidence", "explanation",
      "validation_errors": []}]
    """
    if not table_fqns:
        return []

    # 1. Build profiles for all tables
    profiles: list[dict] = []
    for fqn in table_fqns:
        try:
            p = build_table_profile(fqn, token, warehouse_id, sample_rows=2000)
            profiles.append(p)
        except Exception as exc:
            _log.warning("Could not profile %s: %s", fqn, exc)
            profiles.append({"table_fqn": fqn, "columns": [], "sample_rows": 0,
                             "primary_key_columns": []})

    # 2. Discover FK graph
    fk_graph = {}
    try:
        fk_graph = get_fk_graph(table_fqns, token, warehouse_id)
    except Exception as exc:
        _log.warning("FK graph discovery failed: %s", exc)

    join_hints = fk_graph_to_join_hints(fk_graph)

    # 3. Build prompt
    schema_blocks = "\n\n".join(_profile_summary(p) for p in profiles)
    fk_block = "\n".join(join_hints) if join_hints else "No FK constraints detected — infer from column names."

    prompt = f"""You are a senior data quality architect designing cross-table SQL QA rules.

You have been given {len(table_fqns)} related tables. Your task is to generate up to {max_rules}
high-value QA rules that JOIN across these tables to detect data integrity violations.

Return ONLY valid JSON matching this exact schema:
{_SCHEMA_HINT}

IMPORTANT RULES:
- full_sql must be a complete SELECT statement (not a predicate)
- The SELECT must return rows that are VIOLATIONS (the failure condition)
- Use LEFT JOIN ... WHERE ref.pk IS NULL for referential integrity checks
- Use JOIN and compare date columns for temporal ordering checks
- Use COUNT + GROUP BY for cardinality checks
- Do NOT use INSERT, UPDATE, DELETE, DROP
- Reference tables by their exact full three-part names shown below
- Return 0 rules if you cannot generate a valid SQL rule

TABLE SCHEMAS:
{schema_blocks}

FOREIGN KEY RELATIONSHIPS:
{fk_block}

BUSINESS CONTEXT:
{business_context or "Not provided. Infer from schema and column names."}

ADDITIONAL HINTS:
{extra_hints or "None."}

Generate rules covering at least these patterns if the data supports them:
1. Referential integrity (FK validation via LEFT JOIN ... WHERE IS NULL)
2. Temporal ordering (child launch/created dates must be >= parent dates)
3. Single-parent consistency (each child maps to exactly one parent)
4. Orphan detection (parents with no children, if unexpected)
5. Aggregate consistency (count of children per parent within expected bounds)
"""

    raw = call_ai(
        prompt,
        system="You are a precise data quality architect. Return only valid JSON, no prose.",
        provider=provider,
        model=model,
        api_key=api_key,
        endpoint=endpoint,
        databricks_mode=databricks_mode,
        gateway_url=gateway_url,
    )

    parsed = _parse_ai_json(raw)
    raw_rules = parsed.get("rules", []) if isinstance(parsed, dict) else []
    if not isinstance(raw_rules, list):
        raw_rules = []

    # 4. Validate each generated rule
    results: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for r in raw_rules:
        name = str(r.get("rule_name") or "cross_table_rule").strip()
        if name in seen_names:
            name = f"{name}_{len(seen_names)}"
        seen_names.add(name)

        sql = str(r.get("full_sql") or "").strip()
        errors = validate_cross_table_sql(sql)

        results.append({
            "rule_name": name,
            "rule_description": str(r.get("rule_description") or ""),
            "severity": _norm_severity(str(r.get("severity") or "warning")),
            "involved_tables": r.get("involved_tables") or extract_involved_tables(sql),
            "full_sql": sql,
            "rule_category": str(r.get("rule_category") or "custom"),
            "confidence": float(r.get("confidence") or 0.7),
            "explanation": str(r.get("explanation") or ""),
            "validation_errors": errors,
        })

    return results


def _norm_severity(s: str) -> str:
    s = s.strip().lower()
    return s if s in ("critical", "warning", "info") else "warning"


def generate_hierarchy_rules(
    grandparent_fqn: str,
    parent_fqn: str,
    child_fqn: str,
    token: str,
    warehouse_id: str = "",
    gp_pk: str = "",
    p_pk: str = "",
    c_pk: str = "",
    gp_fk_in_parent: str = "",   # column in parent table pointing to grandparent PK
    p_fk_in_child: str = "",     # column in child table pointing to parent PK
    gp_fk_in_child: str = "",    # column in child table pointing to grandparent PK
    launch_date_col: str = "launch_date",
    provider: str = "databricks",
    **ai_kwargs,
) -> list[dict[str, Any]]:
    """
    Convenience wrapper for 3-level hierarchy QA (grandparent → parent → child).

    Generates rules specific to:
    - Every child must have a valid parent (FK check)
    - Every child must have a valid grandparent (FK check)
    - Every parent must have a valid grandparent (FK check)
    - Each child maps to exactly one parent (cardinality)
    - Each child maps to exactly one grandparent (cardinality)
    - Child launch_date >= parent launch_date >= grandparent launch_date (temporal)
    """
    gp_short = grandparent_fqn.split(".")[-1]
    p_short  = parent_fqn.split(".")[-1]
    c_short  = child_fqn.split(".")[-1]

    # Use user-provided column names or fall back to conventional names
    _gp_pk            = gp_pk or "id"
    _p_pk             = p_pk  or "id"
    _c_pk             = c_pk  or "id"
    _gp_fk_in_parent  = gp_fk_in_parent or f"{gp_short}_id"
    _p_fk_in_child    = p_fk_in_child   or f"{p_short}_id"
    _gp_fk_in_child   = gp_fk_in_child  or f"{gp_short}_id"

    extra_hints = f"""
This is a 3-level hierarchy:
  Level 1 (grandparent): {grandparent_fqn}
    PK: {_gp_pk}
    launch date column: {launch_date_col}

  Level 2 (parent): {parent_fqn}
    PK: {_p_pk}
    FK to grandparent: {_gp_fk_in_parent} → {grandparent_fqn}.{_gp_pk}
    launch date column: {launch_date_col}

  Level 3 (child/product): {child_fqn}
    PK: {_c_pk}
    FK to parent:      {_p_fk_in_child} → {parent_fqn}.{_p_pk}
    FK to grandparent: {_gp_fk_in_child} → {grandparent_fqn}.{_gp_pk}
    launch date column: {launch_date_col}

Business rules to enforce:
1. Every child.{_p_fk_in_child} must exist in parent.{_p_pk}
2. Every child.{_gp_fk_in_child} must exist in grandparent.{_gp_pk}
3. Every parent.{_gp_fk_in_parent} must exist in grandparent.{_gp_pk}
4. Each child row must map to exactly ONE parent (child.{_p_fk_in_child} cardinality = 1)
5. Each child row must map to exactly ONE grandparent (child.{_gp_fk_in_child} cardinality = 1)
6. child.{launch_date_col} >= parent.{launch_date_col} (launched after or same day as parent)
7. parent.{launch_date_col} >= grandparent.{launch_date_col} (launched after or same day as grandparent)
8. The grandparent FK stored in child must match the grandparent FK of the child's parent
   (child.{_gp_fk_in_child} = parent.{_gp_fk_in_parent} when joined on {_p_fk_in_child})
"""

    return generate_cross_table_rules(
        table_fqns=[grandparent_fqn, parent_fqn, child_fqn],
        token=token,
        warehouse_id=warehouse_id,
        business_context=(
            f"3-level product hierarchy QA. "
            f"Grandparent={gp_short}, Parent={p_short}, Child={c_short}."
        ),
        extra_hints=extra_hints,
        provider=provider,
        max_rules=10,
        **ai_kwargs,
    )
