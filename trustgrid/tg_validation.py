from __future__ import annotations

try:
    from .tg_models import RuleSpec, TableProfile
except ImportError:
    from tg_models import RuleSpec, TableProfile

ALLOWED_OPERATORS = {"=", "!=", ">", ">=", "<", "<="}
NUMERIC_TYPES = {"int", "bigint", "float", "double", "decimal", "long", "short"}
STRING_TYPES = {"string", "varchar", "char"}
DATETIME_TYPES = {"timestamp", "date"}


def _normalize_severity(value: str) -> str:
    v = str(value or "").strip().lower()
    if v in {"critical", "high"}:
        return "critical"
    if v in {"warning", "warn", "medium", "moderate"}:
        return "warning"
    if v in {"info", "low"}:
        return "info"
    return "warning"


def normalize_rule_params(rule_type: str, payload: dict | None, rule_expression: str | None = None):
    p = dict(payload or {})
    rt = str(rule_type or "").strip().lower()
    if rule_expression and not p.get('rule_expression'):
        p['rule_expression'] = rule_expression
    if rt == "custom_sql":
        if not p.get("predicate_sql") and p.get("rule_expression"):
            p["predicate_sql"] = p["rule_expression"]
    if rt == "custom_pyspark":
        if not p.get("predicate_pyspark") and p.get("rule_expression"):
            p["predicate_pyspark"] = p["rule_expression"]
    if rt == "comparison":
        p.setdefault("operator", p.get("comparison_operator", "=="))
    return p


def _type_bucket(dtype: str) -> str:
    d = (dtype or "").lower()
    if any(t in d for t in NUMERIC_TYPES):
        return "numeric"
    if any(t in d for t in DATETIME_TYPES):
        return "datetime"
    if any(t in d for t in STRING_TYPES):
        return "string"
    return "other"


def _has_custom_payload(rule: RuleSpec, key: str) -> bool:
    params = rule.params or {}
    return bool(params.get(key) or params.get('rule_expression'))


def validate_rule_spec(rule: RuleSpec, profile: TableProfile) -> list[str]:
    errors: list[str] = []
    columns = {c.name: c for c in profile.columns}
    if rule.column_name and rule.column_name not in columns:
        errors.append(f"Column '{rule.column_name}' does not exist in {profile.table_fqn}.")
        return errors
    col_type = _type_bucket(columns[rule.column_name].data_type) if rule.column_name else "other"
    rt = rule.rule_type
    params = normalize_rule_params(rt, rule.params)
    if rt in {"not_null", "regex", "accepted_values", "range", "length", "comparison", "freshness"} and not rule.column_name:
        errors.append(f"Rule type '{rt}' requires column_name.")
    if rt == "regex" and col_type not in {"string", "other"}:
        errors.append("Regex rules should target string-like columns.")
    if rt == "range" and col_type != "numeric":
        errors.append("Range rules should target numeric columns.")
    if rt == "freshness" and col_type != "datetime":
        errors.append("Freshness rules should target timestamp/date columns.")
    if rt == "accepted_values":
        values = params.get("values")
        if not isinstance(values, list) or not values:
            errors.append("accepted_values rule requires non-empty params['values'] list.")
    if rt == "comparison":
        op = params.get("operator")
        if op not in ALLOWED_OPERATORS:
            errors.append(f"comparison.operator must be one of {sorted(ALLOWED_OPERATORS)}")
    if rt == "custom_sql" and not _has_custom_payload(RuleSpec(**{**rule.__dict__, 'params': params}), 'predicate_sql'):
        errors.append("custom_sql requires params['predicate_sql'] or a legacy rule_expression.")
    if rt == "custom_pyspark" and not _has_custom_payload(RuleSpec(**{**rule.__dict__, 'params': params}), 'predicate_pyspark'):
        errors.append("custom_pyspark requires params['predicate_pyspark'] or a legacy rule_expression.")
    return errors


def _suggestion_key(suggestion: dict) -> tuple[str, str, str]:
    import json
    return (str(suggestion.get("rule_type", "")).strip().lower(), str(suggestion.get("column_name", "")).strip().lower(), json.dumps(suggestion.get("params", {}) or {}, sort_keys=True))


def validate_suggestion_payload(suggestion: dict, profile: TableProfile, existing_pairs: set[tuple[str, str, str]] | None = None) -> dict:
    params = normalize_rule_params(suggestion.get("rule_type", "not_null"), suggestion.get("params", {}) or {}, suggestion.get("rule_expression"))
    rule = RuleSpec(
        name=suggestion.get("rule_name", "unnamed_rule"),
        description=suggestion.get("rule_description", ""),
        rule_type=suggestion.get("rule_type", "not_null"),
        table_fqn=profile.table_fqn,
        column_name=suggestion.get("column_name"),
        severity=_normalize_severity(suggestion.get("severity", "warning")),
        tags=suggestion.get("tags", []),
        params=params,
        generated_by=suggestion.get("source", "ai"),
    )
    errors = validate_rule_spec(rule, profile)
    key = _suggestion_key({**suggestion, "params": params})
    duplicate = key in (existing_pairs or set())
    if duplicate:
        errors.append("Duplicate of an existing rule-column mapping suggestion.")
    validity = "valid"
    if errors:
        validity = "invalid" if any("does not exist" in e or "requires" in e or "should target" in e for e in errors) else "review"
    elif float(suggestion.get("confidence_score", 0.0) or 0.0) < 0.65:
        validity = "review"
        errors.append("Confidence is below direct-approval threshold.")
    logic_sql = str(suggestion.get('logic_sql') or '')
    if logic_sql:
        sql_errors = validate_sql_logic(logic_sql)
        if sql_errors:
            errors.extend(sql_errors)
            validity = 'invalid'
    return {**suggestion, "params": params, "validity_status": validity, "validation_message": "; ".join(errors) if errors else "Deterministic validation passed.", "duplicate_with_existing": duplicate, "dedupe_key": "|".join(key), "change_status": suggestion.get("change_status", "pending_create"), "updated_at": suggestion.get("updated_at", suggestion.get("created_at", ""))}


def validate_rule_lifecycle_transition(current_status: str, new_status: str) -> tuple[bool, str]:
    allowed = {"draft": {"validated", "retired"}, "validated": {"published", "retired"}, "published": {"retired"}, "retired": set()}
    cur = str(current_status or "draft")
    nxt = str(new_status or "")
    if nxt in allowed.get(cur, set()):
        return True, ""
    return False, f"Invalid lifecycle transition: {cur} -> {nxt}"


def validate_sql_logic(sql: str, token: str = '', warehouse_id: str = '') -> list[str]:
    from .tg_db import qry
    errors: list[str] = []
    query = str(sql or '').strip().rstrip(';')
    if not query:
        return ['SQL logic is required.']
    upper = query.upper().strip()

    # Reject sentinel/placeholder expressions that are not real SQL
    _SENTINEL_PATTERNS = {'TRUE = FALSE', 'TRUE=FALSE', '1=0', '1 = 0', 'FALSE'}
    if upper in _SENTINEL_PATTERNS:
        return ['SQL logic contains a placeholder expression (TRUE = FALSE). Provide real executable SQL.']

    if not upper.startswith('SELECT'):
        errors.append('SQL logic must be a SELECT statement returning failed rows.')

    # Check for unresolved template placeholders
    import re
    if re.search(r'<\w+>', query) or re.search(r'\{(table|column|pk|pk_columns)\}', query):
        errors.append('SQL placeholders are still unresolved. Bind the table, columns, and PK before validating.')

    # Blocked dangerous tokens
    blocked = [';', '--', '/*', '*/', ' DROP ', ' DELETE ', ' INSERT ', ' UPDATE ', ' MERGE ', ' ALTER ', ' TRUNCATE ', ' GRANT ', ' REVOKE ', ' CREATE ']
    padded = f' {upper} '
    if any(tok in padded for tok in blocked):
        errors.append('Only a single safe SELECT statement is allowed.')

    # Reject trivially empty SELECT
    if upper.startswith('SELECT') and len(upper) < 10:
        errors.append('SQL statement is too short to be valid.')

    if errors:
        return errors

    # Server-side EXPLAIN validation when credentials available
    if token:
        try:
            qry(
                f"EXPLAIN {query}",
                token,
                warehouse_id,
                context='validate_sql_logic',
                raise_on_error=True,
            )
        except Exception as exc:
            errors.append(f'SQL validation failed: {exc}')
    return errors
