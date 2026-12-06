
from __future__ import annotations

from typing import Iterable

from .tg_models import CompiledRule, RuleSpec


def _quote(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def _sql_col(name: str) -> str:
    return f"`{name}`"


def _spark_col(name: str) -> str:
    return f"col('{name}')"


def _normalize_custom_params(rule: RuleSpec) -> dict:
    params = dict(rule.params or {})
    legacy_expr = str(params.get('rule_expression') or '').strip()
    if rule.rule_type == 'custom_sql' and not params.get('predicate_sql') and legacy_expr:
        params['predicate_sql'] = legacy_expr
    if rule.rule_type == 'custom_pyspark' and not params.get('predicate_pyspark') and legacy_expr:
        params['predicate_pyspark'] = legacy_expr
    return params


def compile_rule(rule: RuleSpec) -> CompiledRule:
    rt = rule.rule_type
    col = rule.column_name
    params = _normalize_custom_params(rule)
    sql = None
    spark = None
    if rt == 'not_null':
        sql = f"{_sql_col(col)} IS NULL"
        spark = f"{_spark_col(col)}.isNull()"
    elif rt == 'unique':
        sql = '__AGGREGATE_UNIQUE__'
        spark = '__AGGREGATE_UNIQUE__'
    elif rt == 'accepted_values':
        values = params.get('values', [])
        vals_sql = ', '.join(_quote(v) for v in values)
        vals_spark = ', '.join(_quote(v) for v in values)
        sql = f"{_sql_col(col)} IS NULL OR {_sql_col(col)} NOT IN ({vals_sql})"
        spark = f"{_spark_col(col)}.isNull() | (~{_spark_col(col)}.isin([{vals_spark}]))"
    elif rt == 'regex':
        pattern = params.get('pattern', '.*')
        sql = f"{_sql_col(col)} IS NULL OR NOT REGEXP_LIKE({_sql_col(col)}, {_quote(pattern)})"
        spark = f"{_spark_col(col)}.isNull() | (~{_spark_col(col)}.rlike({_quote(pattern)}))"
    elif rt == 'range':
        minimum = params.get('min')
        maximum = params.get('max')
        clauses_sql = []
        clauses_spark = []
        if minimum is not None:
            clauses_sql.append(f"{_sql_col(col)} < {_quote(minimum)}")
            clauses_spark.append(f"{_spark_col(col)} < {_quote(minimum)}")
        if maximum is not None:
            clauses_sql.append(f"{_sql_col(col)} > {_quote(maximum)}")
            clauses_spark.append(f"{_spark_col(col)} > {_quote(maximum)}")
        sql = ' OR '.join(clauses_sql) if clauses_sql else None
        spark = ' | '.join(clauses_spark) if clauses_spark else None
    elif rt == 'freshness':
        interval_hours = int(params.get('max_age_hours', 24))
        sql = f"{_sql_col(col)} < current_timestamp() - INTERVAL {interval_hours} HOURS"
        spark = f"{_spark_col(col)} < current_timestamp() - INTERVAL {interval_hours} HOURS"
    elif rt == 'length':
        min_len = params.get('min')
        max_len = params.get('max')
        clauses_sql = []
        clauses_spark = []
        if min_len is not None:
            clauses_sql.append(f"LENGTH({_sql_col(col)}) < {int(min_len)}")
            clauses_spark.append(f"length({_spark_col(col)}) < {int(min_len)}")
        if max_len is not None:
            clauses_sql.append(f"LENGTH({_sql_col(col)}) > {int(max_len)}")
            clauses_spark.append(f"length({_spark_col(col)}) > {int(max_len)}")
        sql = ' OR '.join(clauses_sql) if clauses_sql else None
        spark = ' | '.join(clauses_spark) if clauses_spark else None
    elif rt == 'comparison':
        operator = params.get('operator', '=')
        compare_to = params.get('compare_to')
        compare_expr = _sql_col(compare_to) if isinstance(compare_to, str) and compare_to.isidentifier() else _quote(compare_to)
        compare_spark = _spark_col(compare_to) if isinstance(compare_to, str) and compare_to.isidentifier() else _quote(compare_to)
        sql = f"NOT ({_sql_col(col)} {operator} {compare_expr})"
        spark = f"~({_spark_col(col)} {operator} {compare_spark})"
    elif rt == 'custom_sql':
        sql = params.get('predicate_sql')
    elif rt == 'custom_pyspark':
        spark = params.get('predicate_pyspark')
    return CompiledRule(rule_spec=rule, sql_predicate=sql, pyspark_predicate=spark)


def compile_rules(rules: Iterable[RuleSpec]) -> list[CompiledRule]:
    return [compile_rule(r) for r in rules]


def render_failure_sql(rule_type: str, table_fqn: str, column_name: str = '', pk_columns: list[str] | None = None, parameters: dict | None = None, logic_sql: str = '', *, params: dict | None = None, custom_sql: str = '') -> str:
    # Accept both parameter naming conventions for backward compatibility
    params_resolved = dict(parameters or params or {})
    logic_sql_resolved = logic_sql or custom_sql or ''
    pk_cols = [c for c in (pk_columns or []) if str(c).strip()]
    select_pk = ', '.join(_sql_col(c) for c in pk_cols) if pk_cols else '*'
    col_sql = _sql_col(column_name) if column_name else ''
    rt = str(rule_type or '').strip().lower()
    explicit = str(logic_sql_resolved or params_resolved.get('predicate_sql') or params_resolved.get('sql_expression') or '').strip()
    # Reject sentinel values from being returned as real SQL
    if explicit and explicit.upper() in ('TRUE = FALSE', 'TRUE=FALSE', '1=0'):
        explicit = ''
    import re as _re
    _has_unresolved_placeholders = bool(explicit and _re.search(r'<(?:table|column|pk|pk_columns)>', explicit))
    if explicit and 'select ' in explicit.lower() and not _has_unresolved_placeholders:
        return explicit
    if rt == 'not_null' and column_name:
        return f"SELECT {select_pk}\nFROM {table_fqn}\nWHERE {col_sql} IS NULL"
    if rt == 'accepted_values' and column_name:
        values = params_resolved.get('values', []) or []
        vals_sql = ', '.join(_quote(v) for v in values) if values else "''"
        return f"SELECT {select_pk}, {col_sql}\nFROM {table_fqn}\nWHERE {col_sql} IS NULL OR {col_sql} NOT IN ({vals_sql})"
    if rt == 'range' and column_name:
        clauses=[]
        if params_resolved.get('min') is not None:
            clauses.append(f"{col_sql} < {_quote(params_resolved.get('min'))}")
        if params_resolved.get('max') is not None:
            clauses.append(f"{col_sql} > {_quote(params_resolved.get('max'))}")
        where=' OR '.join(clauses) if clauses else '1=0'
        return f"SELECT {select_pk}, {col_sql}\nFROM {table_fqn}\nWHERE {where}"
    if rt == 'regex' and column_name:
        pattern = params_resolved.get('pattern', '.*')
        return f"SELECT {select_pk}, {col_sql}\nFROM {table_fqn}\nWHERE {col_sql} IS NULL OR NOT REGEXP_LIKE({col_sql}, {_quote(pattern)})"
    if rt == 'freshness' and column_name:
        interval_hours = int(params_resolved.get('max_age_hours', 24) or 24)
        return f"SELECT {select_pk}, {col_sql}\nFROM {table_fqn}\nWHERE {col_sql} < current_timestamp() - INTERVAL {interval_hours} HOURS"
    if explicit:
        rendered = (explicit
            .replace('<table>', table_fqn)
            .replace('{table_fqn}', table_fqn)
            .replace('<column>', column_name or '')
            .replace('{column}', column_name or '')
            .replace('<pk>', ', '.join(pk_cols) if pk_cols else '*')
            .replace('{pk}', ', '.join(pk_cols) if pk_cols else '*'))
        if '<' not in rendered and '{table_fqn}' not in rendered and '{column}' not in rendered and '{pk}' not in rendered:
            return rendered
    return ''

def _coerce_json_dict(value):
    import json

    if isinstance(value, dict):
        return value
    raw = str(value or "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def derive_logic_sql(payload: dict | None = None, *, expression: str = "", parameters=None, raw_ai_response=None) -> str:
    payload = dict(payload or {})
    params = _coerce_json_dict(parameters)
    raw = _coerce_json_dict(raw_ai_response)
    raw_params = _coerce_json_dict(raw.get("params"))
    payload_params = _coerce_json_dict(payload.get("params"))

    for source in (payload_params, raw_params, params):
        for key in ("predicate_sql", "sql_expression", "sql_logic", "logic_sql"):
            val = str(source.get(key) or "").strip()
            if val and val.upper() != "TRUE = FALSE":
                return val

    for key in ("logic_sql", "sql_logic", "suggested_expression", "rule_expression"):
        val = str(payload.get(key) or "").strip()
        if val and val.upper() != "TRUE = FALSE":
            return val

    val = str(expression or "").strip()
    return "" if not val or val.upper() == "TRUE = FALSE" else val