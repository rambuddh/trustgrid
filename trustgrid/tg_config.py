
import os
import pathlib
from dataclasses import dataclass

# ── YAML config loader ─────────────────────────────────────────────────────
# Priority: env var > config.yaml value > built-in default.
# This lets Databricks Apps inject values via resource bindings (env vars)
# while local/container deployments fall back to config.yaml.
def _load_yaml_config() -> dict:
    """Load config.yaml from the project root (two levels up from this file)."""
    try:
        import yaml  # PyYAML — optional dep; silently skipped if absent
        root = pathlib.Path(__file__).resolve().parent.parent
        cfg_path = root / "config.yaml"
        if cfg_path.exists():
            with open(cfg_path, "r") as f:
                data = yaml.safe_load(f) or {}
            # Legacy config files use a `bga:` section (pre-rename name).
            if "trustgrid" not in data and "bga" in data:
                data["trustgrid"] = data["bga"]
            return data
    except Exception:
        pass
    return {}


def _yaml_str(cfg: dict, *keys: str, default: str = "") -> str:
    """Navigate nested keys and return a string, or default if missing/falsy."""
    val = cfg
    for k in keys:
        if not isinstance(val, dict):
            return default
        val = val.get(k, "")
    return str(val or "").strip() or default


def _yaml_bool(cfg: dict, *keys: str, default: bool = False) -> bool:
    val = cfg
    for k in keys:
        if not isinstance(val, dict):
            return default
        val = val.get(k, None)
    if val is None:
        return default
    return str(val).strip().lower() in ("true", "1", "yes")


def _yaml_int(cfg: dict, *keys: str, default: int = 0) -> int:
    val = cfg
    for k in keys:
        if not isinstance(val, dict):
            return default
        val = val.get(k, None)
    try:
        return int(val) if val is not None else default
    except (ValueError, TypeError):
        return default


def resolve_secret(value: str) -> str:
    """
    Resolve a Databricks secret scope reference at startup.

    Format:  scope:SCOPE_NAME/KEY_NAME
    Example: scope:trustgrid/databricks-token

    The app first checks for an environment variable named
    SECRET_<SCOPE>_<KEY> (with hyphens replaced by underscores, uppercased).
    This lets Databricks Apps secret resource bindings work without code changes:
      Databricks Apps injects secrets as env vars using the pattern
      <RESOURCE_KEY> — map those to SECRET_<SCOPE>_<KEY> in your app config.

    Returns the raw value unchanged if it does not start with "scope:".
    """
    if not value or not str(value).startswith("scope:"):
        return value
    rest = value[6:]  # strip "scope:"
    if "/" not in rest:
        return value
    scope, key = rest.split("/", 1)
    env_name = f"SECRET_{scope.upper().replace('-', '_')}_{key.upper().replace('-', '_')}"
    resolved = os.environ.get(env_name, "").strip()
    if resolved:
        return resolved
    # Databricks Apps also sometimes injects as the resource key directly
    direct = os.environ.get(key.upper().replace("-", "_"), "").strip()
    return direct or value  # return original reference if nothing found


def _env_or_yaml(env_key: str, cfg: dict, *yaml_keys: str, default: str = "") -> str:
    """Return env var if set, else yaml value, else default. Resolves scope: references."""
    env_val = os.environ.get(env_key, "").strip()
    raw = env_val if env_val else _yaml_str(cfg, *yaml_keys, default=default)
    return resolve_secret(raw)


_YAML = _load_yaml_config()

ALLOW_SECRET_YAML = os.environ.get("TG_ALLOW_SECRET_YAML", "false").strip().lower() == "true"


def _env_secret(env_key: str, cfg: dict, *yaml_keys: str, default: str = "") -> str:
    env_val = os.environ.get(env_key, "").strip()
    if env_val:
        return resolve_secret(env_val)
    if ALLOW_SECRET_YAML:
        return resolve_secret(_yaml_str(cfg, *yaml_keys, default=default))
    return default

# ── Local development mode ─────────────────────────────────────────────────
# When TG_LOCAL_MODE=true the app uses DuckDB instead of Databricks SQL
# Warehouse and returns mock Unity Catalog data.  Set in .env.local or
# docker-compose.yml.  Never set this in production.
_local_mode_raw = os.environ.get("TG_LOCAL_MODE", "").strip()
if not _local_mode_raw:
    _local_mode_raw = "true" if _yaml_bool(_YAML, "local", "mode") else "false"
LOCAL_MODE: bool = _local_mode_raw.lower() == "true"

_seed_raw = os.environ.get("TG_SEED_ON_START", "").strip()
if not _seed_raw:
    _seed_raw = "true" if _yaml_bool(_YAML, "local", "seed_on_start") else "false"
SEED_ON_START: bool = _seed_raw.lower() == "true"

RUNTIME_OVERRIDES = {}

def get_tg_catalog(explicit_catalog: str = "") -> str:
    if str(explicit_catalog or "").strip():
        return str(explicit_catalog).strip()
    return RUNTIME_OVERRIDES.get("catalog", TG_CATALOG)

def get_tg_schema(explicit_schema: str = "") -> str:
    if str(explicit_schema or "").strip():
        return str(explicit_schema).strip()
    return RUNTIME_OVERRIDES.get("schema", TG_SCHEMA)

class DynamicTableRef:
    def __init__(self, suffix):
        self.suffix = suffix
    def __str__(self):
        cat = get_tg_catalog()
        sch = get_tg_schema()
        return f"{cat}.{sch}.{self.suffix}"
    def __format__(self, format_spec):
        return str(self).__format__(format_spec)
    def __repr__(self):
        return f"'{self}'"
    def __add__(self, other):
        return str(self) + str(other)
    def __radd__(self, other):
        return str(other) + str(self)
    def __eq__(self, other):
        return str(self) == str(other)
    def __hash__(self):
        return hash(str(self))

TG_CATALOG = _env_or_yaml("TG_CATALOG", _YAML, "trustgrid", "catalog", default="trustgrid")
TG_SCHEMA = _env_or_yaml("TG_SCHEMA", _YAML, "trustgrid", "schema", default="qa_engine")
# Opt-in table bootstrap on boot.  When true AND startup token + warehouse are
# resolvable, app.py calls trustgrid.tg_rules.bootstrap_tables() so missing Delta
# tables are created automatically.  When false, app runs read-only against
# the configured TG catalog/schema and surfaces TABLE_NOT_FOUND errors.
TG_AUTO_CREATE_TABLES = (
    _yaml_bool(_YAML, "trustgrid", "auto_create_tables", default=False)
    or os.environ.get("TG_AUTO_CREATE_TABLES", "false").strip().lower() in ("1", "true", "yes", "on")
)
# Engineer mode = autonomous AI operations are gated on. When true:
#   * autonomy scheduler may auto-promote high-confidence rules
#   * threshold breaches auto-route to Slack/Jira via threshold_router
#   * auto-discovery cycles may create incidents without operator click
ENGINEER_MODE = (
    _yaml_bool(_YAML, "trustgrid", "engineer_mode", default=False)
    or os.environ.get("TG_ENGINEER_MODE", "false").strip().lower() in ("1", "true", "yes", "on")
)

RULES_TABLE = DynamicTableRef("rules_registry")
RUNS_TABLE = DynamicTableRef("qa_run_history")
METRICS_TABLE = DynamicTableRef("metrics_store")
MONITOR_TABLE = DynamicTableRef("monitored_tables")
BASE_RULES_TABLE = DynamicTableRef("base_rules")
MAPPINGS_TABLE = DynamicTableRef("rule_column_mapping")
SUGGESTIONS_TABLE = DynamicTableRef("ai_rule_suggestions")
FEEDBACK_TABLE = DynamicTableRef("ai_feedback_memory")
RUN_RESULTS_TABLE = DynamicTableRef("qa_run_results")
RULE_METRICS_TABLE = DynamicTableRef("qa_rule_metrics_daily")
TABLE_REGISTRY_TABLE = DynamicTableRef("table_registry")
RULE_DESIGN_HISTORY_TABLE = DynamicTableRef("qa_rule_design_history")
FAILED_RECORDS_TABLE = DynamicTableRef("qa_failed_records")
TRIGGER_EVENTS_TABLE = DynamicTableRef("qa_trigger_events")
AI_TABLE_PROFILE_TABLE = DynamicTableRef("qa_ai_table_profiles")
AI_RECOMMENDATIONS_TABLE = DynamicTableRef("qa_ai_rule_recommendations")
KNOWN_ISSUES_TABLE = DynamicTableRef("qa_known_issues")
JIRA_LINKS_TABLE = DynamicTableRef("qa_jira_links")
FK_DECLARATIONS_TABLE = DynamicTableRef("qa_fk_declarations")
CROSS_TABLE_RULES_TABLE = DynamicTableRef("qa_cross_table_rules")
RULE_TEMPLATES_TABLE = DynamicTableRef("qa_rule_templates")
RULE_INSTANCES_TABLE = DynamicTableRef("qa_rule_instances")
RULE_RUNS_TABLE = DynamicTableRef("qa_rule_runs")
RULE_FAILURES_TABLE = DynamicTableRef("qa_rule_failures")
RULE_LEARNING_STATE_TABLE = DynamicTableRef("qa_rule_learning_state")
ENTITY_RELATIONSHIPS_TABLE = DynamicTableRef("qa_entity_relationships")
INCIDENTS_TABLE = DynamicTableRef("qa_incidents")
ALERT_EVENTS_TABLE = DynamicTableRef("qa_alert_events")
AUTONOMOUS_DECISIONS_TABLE = DynamicTableRef("qa_autonomous_decisions")
RECOMMENDATIONS_TABLE = DynamicTableRef("qa_recommendations")
EVENT_LOG_TABLE = DynamicTableRef("qa_event_log")
SUBSYSTEM_HEALTH_TABLE = DynamicTableRef("qa_subsystem_health")

# ── External integrations — env var > yaml > default ─────────────────────────
JIRA_URL = _env_or_yaml("JIRA_URL", _YAML, "jira", "url").rstrip("/")
JIRA_TOKEN = _env_secret("JIRA_TOKEN", _YAML, "jira", "token")
JIRA_PROJECT_KEY = _env_or_yaml("JIRA_PROJECT_KEY", _YAML, "jira", "project_key", default="DQ")
CONFLUENCE_URL = _env_or_yaml("CONFLUENCE_URL", _YAML, "confluence", "url").rstrip("/")
CONFLUENCE_TOKEN = _env_secret("CONFLUENCE_TOKEN", _YAML, "confluence", "token")
DEFAULT_SLACK_WEBHOOK = _env_secret("TG_DEFAULT_SLACK_WEBHOOK", _YAML, "slack", "webhook")
AUTONOMY_DEFAULT_OWNER = _env_or_yaml("TG_AUTONOMY_DEFAULT_OWNER", _YAML, "ai", "autonomy_default_owner", default="data-quality")
AUTONOMY_AUTO_JIRA = _yaml_bool(_YAML, "ai", "autonomy_auto_jira", default=False) or os.environ.get("TG_AUTONOMY_AUTO_JIRA", "false").strip().lower() == "true"
AUTONOMY_AUTO_SLACK = _yaml_bool(_YAML, "ai", "autonomy_auto_slack", default=False) or os.environ.get("TG_AUTONOMY_AUTO_SLACK", "false").strip().lower() == "true"

# How many consecutive failing days before an issue is flagged as persistent
KNOWN_ISSUE_PERSIST_DAYS = (
    int(os.environ.get("TG_KNOWN_ISSUE_PERSIST_DAYS", "").strip())
    if os.environ.get("TG_KNOWN_ISSUE_PERSIST_DAYS", "").strip()
    else _yaml_int(_YAML, "trustgrid", "known_issue_persist_days", default=3)
)

DEFAULT_NOTEBOOK_JOB_ID = os.environ.get('TG_DEFAULT_NOTEBOOK_JOB_ID', '')
DEFAULT_NOTEBOOK_PATH = os.environ.get('TG_DEFAULT_NOTEBOOK_PATH', '')
DEFAULT_DEDICATED_CLUSTER_ID = os.environ.get('TG_DEFAULT_DEDICATED_CLUSTER_ID', '')
DEFAULT_JOB_BASE_PARAMETERS = os.environ.get('TG_DEFAULT_JOB_BASE_PARAMETERS', '{}')

_DB_HOST_RAW = _env_or_yaml("DATABRICKS_HOST", _YAML, "databricks", "host").rstrip("/")
DB_HOST = (_DB_HOST_RAW if _DB_HOST_RAW.startswith(('http://', 'https://'))
           else (f"https://{_DB_HOST_RAW}" if _DB_HOST_RAW else ''))
DB_TOKEN_ENV = _env_secret("DATABRICKS_TOKEN", _YAML, "databricks", "token")

WAREHOUSE_ID = _env_or_yaml("DATABRICKS_WAREHOUSE_ID", _YAML, "databricks", "warehouse_id")
SQL_HTTP_PATH = (
    f"/sql/1.0/warehouses/{WAREHOUSE_ID}"
    if WAREHOUSE_ID
    else _env_or_yaml("DATABRICKS_SQL_HTTP_PATH", _YAML, "databricks", "sql_http_path")
)
OPENAI_API_KEY = _env_secret("OPENAI_API_KEY", _YAML, "ai", "openai_api_key")
ANTHROPIC_API_KEY = _env_secret("ANTHROPIC_API_KEY", _YAML, "ai", "anthropic_api_key")
DATABRICKS_MODEL_ENDPOINT = _env_or_yaml("DATABRICKS_MODEL_ENDPOINT", _YAML, "ai", "serving_endpoint")
DATABRICKS_AI_MODE = _env_or_yaml("DATABRICKS_AI_MODE", _YAML, "ai", "databricks_mode", default="serving_endpoint")
DATABRICKS_AI_GATEWAY_URL = _env_or_yaml("DATABRICKS_AI_GATEWAY_URL", _YAML, "ai", "gateway_url").rstrip("/")
DATABRICKS_AI_GATEWAY_MODEL = _env_or_yaml("DATABRICKS_AI_GATEWAY_MODEL", _YAML, "ai", "gateway_model")

C = {
    'bg0': '#F6F8FC',
    'bg1': '#FFFFFF',
    'bg2': '#EEF2FF',
    'bg3': '#E9EEF7',
    'bg4': '#F8FAFC',
    'border': '#E2E8F0',
    'border2': '#CBD5E1',
    'primary': '#4F46E5',
    'primary2': '#4338CA',
    'secondary': '#0EA5E9',
    'success': '#16A34A',
    'warning': '#D97706',
    'danger': '#DC2626',
    'purple': '#7C3AED',
    'text0': '#0F172A',
    'text1': '#334155',
    'text2': '#64748B',
    'text3': '#94A3B8',
}
C['cyan'] = C['primary']
C['cyan2'] = C['secondary']
C['green'] = C['success']
C['yellow'] = C['warning']
C['red'] = C['danger']

CARD = {
    'backgroundColor': C['bg1'],
    'border': f"1px solid {C['border']}",
    'borderRadius': '16px',
    'padding': '22px',
    'marginBottom': '18px',
    'boxShadow': '0 8px 30px rgba(15,23,42,0.06)',
}
INPUT_STYLE = {
    'backgroundColor': C['bg1'],
    'color': C['text0'],
    'border': f"1px solid {C['border']}",
    'borderRadius': '12px',
}
BTN_PRIMARY = {
    'backgroundColor': C['primary'],
    'color': '#FFFFFF',
    'border': 'none',
    'fontWeight': '700',
    'borderRadius': '12px',
}

RULE_TYPE_COLORS = {
    'schema': C['primary'],
    'statistical': C['purple'],
    'business': C['warning'],
    'referential': C['success'],
    'ml_inferred': C['secondary'],
}
SEV_COLORS = {'critical': C['danger'], 'warning': C['warning'], 'info': C['secondary']}

EXAMPLE_RULES = [
    {'rule_type': 'schema', 'severity': 'critical', 'icon': '🔑', 'natural_language': 'Primary identifier must never be null', 'generated_code': "col('id').isNull()", 'tags': 'pk,not-null'},
    {'rule_type': 'business', 'severity': 'warning', 'icon': '📅', 'natural_language': 'Dates must not be in the future', 'generated_code': "col('event_date') > current_date()", 'tags': 'date,freshness'},
    {'rule_type': 'statistical', 'severity': 'warning', 'icon': '💰', 'natural_language': 'Amounts must be positive', 'generated_code': "col('amount') <= 0", 'tags': 'range,numeric'},
]

NAV_ITEMS = [
    # Setup
    ('/get-started', '🚀', 'Get Started'),
    ('/settings', '⚙️', 'Settings'),
    # Build
    ('/catalog', '📚', 'Catalog'),
    ('/discover', '🤖', 'Discover'),
    ('/cross-table-rules', '🔗', 'Cross-Table Rules'),
    # Operate
    ('/monitor', '🎛️', 'Monitor'),
    ('/trends', '📈', 'Trends'),
    # Govern
    ('/investigate', '🕵️', 'Investigate'),
    ('/failed-records', '🚫', 'Failed Records'),
    # ('/automation-center', '⚡', 'Automation Center'),
]

LEGACY_ROUTE_ALIASES = {}


ACTIVATION_MODES = [
    {'label': 'No active rules', 'value': 'none'},
    {'label': 'Selective active rules', 'value': 'selective'},
    {'label': 'Activate all approved rules', 'value': 'full'},
]

TRIGGER_MODES = [
    {'label': 'Delta version', 'value': 'delta_version'},
    {'label': 'Change Data Feed', 'value': 'cdf'},
    {'label': 'Event driven', 'value': 'event'},
    {'label': 'Scheduled fallback', 'value': 'schedule'},
]

SUGGESTION_STATUS_OPTIONS = [
    {'label': 'Valid', 'value': 'valid'},
    {'label': 'Invalid', 'value': 'invalid'},
    {'label': 'Needs review', 'value': 'review'},
    {'label': 'Approved', 'value': 'approved'},
    {'label': 'Rejected', 'value': 'rejected'},
    {'label': 'Activated', 'value': 'activated'},
]

RUN_MODE_OPTIONS = [
    {'label': 'Single rule', 'value': 'rule'},
    {'label': 'Selected mappings', 'value': 'mapping'},
    {'label': 'Single table', 'value': 'table'},
    {'label': 'Multiple tables', 'value': 'tables'},
]

POLICY_FREQUENCY_OPTIONS = [
    {"label": "Daily", "value": "daily"},
    {"label": "Weekly", "value": "weekly"},
    {"label": "Monthly", "value": "monthly"},
    {"label": "Custom cron", "value": "custom"},
]

EXECUTION_MODE_OPTIONS = [
    {"label": "SQL warehouse", "value": "sql_warehouse"},
    {"label": "PySpark cluster", "value": "pyspark_cluster"},
    {"label": "Workflow job", "value": "workflow_job"},
]

@dataclass
class ConfigStatus:
    databricks_host: bool
    databricks_sql_http_path: bool
    databricks_token: bool
    openai_api_key: bool
    anthropic_api_key: bool
    databricks_model_endpoint: bool
    sql_ready: bool
    uc_ready: bool
    monitoring_ready: bool
    ai_ready: bool


def get_config_status(token: str = "", warehouse_id: str = "") -> ConfigStatus:
    # In local mode everything data-layer related is always "ready"
    if LOCAL_MODE:
        has_openai = bool(OPENAI_API_KEY)
        has_anthropic = bool(ANTHROPIC_API_KEY)
        has_dbx_model = bool(DATABRICKS_MODEL_ENDPOINT)
        ai_ready = has_openai or has_anthropic or has_dbx_model
        return ConfigStatus(
            databricks_host=True,
            databricks_sql_http_path=True,
            databricks_token=True,
            openai_api_key=has_openai,
            anthropic_api_key=has_anthropic,
            databricks_model_endpoint=has_dbx_model,
            sql_ready=True,
            uc_ready=True,
            monitoring_ready=True,
            ai_ready=ai_ready,
        )

    resolved_host = get_databricks_host()
    resolved_token = get_databricks_token(token)
    resolved_warehouse_id = get_databricks_warehouse_id(warehouse_id)
    resolved_http_path = get_databricks_sql_http_path(explicit_warehouse_id=resolved_warehouse_id)

    has_host = bool(resolved_host)
    has_sql = bool(resolved_http_path or resolved_warehouse_id)
    has_token = bool(resolved_token)
    has_openai = bool(OPENAI_API_KEY)
    has_anthropic = bool(ANTHROPIC_API_KEY)
    has_dbx_model = bool(DATABRICKS_MODEL_ENDPOINT)
    has_dbx_gateway = bool(DATABRICKS_AI_GATEWAY_URL)

    sql_ready = has_host and has_sql and has_token
    uc_ready = has_host and has_token
    monitoring_ready = sql_ready

    # If an endpoint or gateway is configured, Anthropic/OpenAI keys are NOT strictly required
    ai_ready = (
        (has_dbx_model and has_token and has_host)
        or (has_dbx_gateway and has_token)
        or has_openai
        or has_anthropic
    )

    return ConfigStatus(
        databricks_host=has_host,
        databricks_sql_http_path=has_sql,
        databricks_token=has_token,
        openai_api_key=has_openai,
        anthropic_api_key=has_anthropic,
        databricks_model_endpoint=has_dbx_model,
        sql_ready=sql_ready,
        uc_ready=uc_ready,
        monitoring_ready=monitoring_ready,
        ai_ready=ai_ready,
    )

def _normalize_host(value: str) -> str:
    raw = str(value or "").strip().rstrip("/")
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        return raw
    return f"https://{raw}"

# Handled by dynamic functions above
# def get_tg_catalog(explicit_catalog: str = "") -> str:
# ...
# def get_tg_schema(explicit_schema: str = "") -> str:

def get_table_name(table_name: str, catalog: str = "", schema: str = "") -> str:
    resolved_catalog = get_tg_catalog(catalog)
    resolved_schema = get_tg_schema(schema)
    return f"{resolved_catalog}.{resolved_schema}.{table_name}"

def get_databricks_host(explicit_host: str = "") -> str:
    if str(explicit_host or "").strip():
        return _normalize_host(explicit_host)
    # DB_HOST already resolves env var > yaml > default
    return DB_HOST


def get_databricks_token(explicit_token: str = "") -> str:
    from trustgrid.services.runtime_secret_service import resolve_runtime_value
    if str(explicit_token or "").strip():
        return resolve_runtime_value(str(explicit_token).strip(), fallback=str(explicit_token).strip())
    return resolve_runtime_value(DB_TOKEN_ENV, fallback=DB_TOKEN_ENV)


def get_databricks_warehouse_id(explicit_warehouse_id: str = "") -> str:
    from trustgrid.services.runtime_secret_service import resolve_runtime_value
    if str(explicit_warehouse_id or "").strip():
        return resolve_runtime_value(str(explicit_warehouse_id).strip(), fallback=str(explicit_warehouse_id).strip())
    return resolve_runtime_value(WAREHOUSE_ID, fallback=WAREHOUSE_ID)


def get_databricks_sql_http_path(explicit_warehouse_id: str = "", explicit_http_path: str = "") -> str:
    wh_id = get_databricks_warehouse_id(explicit_warehouse_id)
    if wh_id:
        return f"/sql/1.0/warehouses/{wh_id}"
    if str(explicit_http_path or "").strip():
        return str(explicit_http_path).strip()
    # SQL_HTTP_PATH already resolves env var > yaml > default
    return SQL_HTTP_PATH

def get_run_compute_defaults():
    return {
        'job_id': DEFAULT_NOTEBOOK_JOB_ID,
        'notebook_path': DEFAULT_NOTEBOOK_PATH,
        'base_parameters': DEFAULT_JOB_BASE_PARAMETERS,
        'cluster_id': DEFAULT_DEDICATED_CLUSTER_ID,
    }

def get_runtime_config_summary(token: str = "", warehouse_id: str = ""):
    resolved_host = get_databricks_host()
    resolved_token = get_databricks_token(token)
    resolved_warehouse_id = get_databricks_warehouse_id(warehouse_id)
    resolved_http_path = get_databricks_sql_http_path(explicit_warehouse_id=resolved_warehouse_id)

    return {
        "databricks_host": bool(resolved_host),
        "databricks_token": bool(resolved_token),
        "databricks_sql_http_path": bool(resolved_http_path),
        "databricks_warehouse_id": bool(resolved_warehouse_id),
        "openai_api_key": bool(OPENAI_API_KEY),
        "anthropic_api_key": bool(ANTHROPIC_API_KEY),
        "databricks_model_endpoint": bool(DATABRICKS_MODEL_ENDPOINT),
        "databricks_ai_mode": DATABRICKS_AI_MODE,
        "databricks_ai_gateway_url": bool(DATABRICKS_AI_GATEWAY_URL),
        "databricks_ai_gateway_model": bool(DATABRICKS_AI_GATEWAY_MODEL),
        "jira_ready": bool(JIRA_URL and JIRA_TOKEN),
        "slack_ready": bool(DEFAULT_SLACK_WEBHOOK or os.environ.get("TG_SLACK_WEBHOOK")),
    }

def get_config_items(token: str = "", warehouse_id: str = ""):
    s = get_runtime_config_summary(token=token, warehouse_id=warehouse_id)
    sql_ready = s["databricks_host"] and s["databricks_token"] and (s["databricks_warehouse_id"] or s["databricks_sql_http_path"])
    uc_ready = s["databricks_host"] and s["databricks_token"]
    ai_ready = (
        s["openai_api_key"]
        or s["anthropic_api_key"]
        or s["databricks_model_endpoint"]
        or s["databricks_ai_gateway_url"]
    )

    items = [
        ("Databricks host", s["databricks_host"]),
        ("Databricks token", s["databricks_token"]),
        ("SQL warehouse / HTTP path", s["databricks_warehouse_id"] or s["databricks_sql_http_path"]),
        ("Jira Integration", s["jira_ready"]),
        ("Slack Integration", s["slack_ready"]),
    ]

    # Only show AI keys as missing if NO other AI method is configured
    if not ai_ready:
        items.extend([
            ("OpenAI API key", s["openai_api_key"]),
            ("Anthropic API key", s["anthropic_api_key"]),
            ("Databricks model endpoint (serving)", s["databricks_model_endpoint"]),
            ("Databricks AI Gateway URL", s["databricks_ai_gateway_url"]),
        ])
    else:
        # If ai_ready is true, at least one is available. We can show them optionally or just the ones that ARE available.
        if s["openai_api_key"]: items.append(("OpenAI API key", True))
        if s["anthropic_api_key"]: items.append(("Anthropic API key", True))
        if s["databricks_model_endpoint"]: items.append(("Databricks model endpoint (serving)", True))
        if s["databricks_ai_gateway_url"]: items.append(("Databricks AI Gateway URL", True))

    items.extend([
        ("Unity Catalog access ready", uc_ready),
        ("SQL execution ready", sql_ready),
        ("AI suggestions ready", ai_ready),
    ])
    return items


SECRET_UPDATE_KEYS = {'token', 'openai_api_key', 'anthropic_api_key', 'jira_token', 'confluence_token'}
PERSIST_SECRET_UPDATES = os.environ.get('TG_PERSIST_SECRET_UPDATES', 'false').strip().lower() == 'true'


def save_config_yaml(updates: dict) -> bool:
    """
    Persist user-supplied values back to config.yaml.

    `updates` is a flat dict with any of these keys:
        host, token, warehouse_id, sql_http_path,
        gateway_url, gateway_model, serving_endpoint,
        databricks_mode, openai_api_key, anthropic_api_key,
        jira_url, jira_token, jira_project_key,
        confluence_url, confluence_token

    Env-var values always override at runtime; this file is used only when the
    env var is absent (local containers, dev boxes).

    Returns True on success, False on failure (e.g. PyYAML not installed).
    """
    try:
        import yaml
        root = pathlib.Path(__file__).resolve().parent.parent
        cfg_path = root / "config.yaml"

        # Load existing content to preserve comments-structure where possible,
        # but use round-trip-safe plain load since ruamel is not a dep.
        if cfg_path.exists():
            with open(cfg_path, "r") as f:
                cfg = yaml.safe_load(f) or {}
        else:
            cfg = {}

        # Ensure nested dicts exist
        for section in ("databricks", "ai", "jira", "confluence", "trustgrid"):
            cfg.setdefault(section, {})

        _mapping = {
            "host":              ("databricks", "host"),
            "token":             ("databricks", "token"),
            "warehouse_id":      ("databricks", "warehouse_id"),
            "sql_http_path":     ("databricks", "sql_http_path"),
            "databricks_mode":   ("ai", "databricks_mode"),
            "gateway_url":       ("ai", "gateway_url"),
            "gateway_model":     ("ai", "gateway_model"),
            "serving_endpoint":  ("ai", "serving_endpoint"),
            "openai_api_key":    ("ai", "openai_api_key"),
            "anthropic_api_key": ("ai", "anthropic_api_key"),
            "jira_url":          ("jira", "url"),
            "jira_token":        ("jira", "token"),
            "jira_project_key":  ("jira", "project_key"),
            "confluence_url":    ("confluence", "url"),
            "confluence_token":  ("confluence", "token"),
            "tg_catalog":       ("trustgrid", "catalog"),
            "catalog":           ("trustgrid", "catalog"),
            "tg_schema":        ("trustgrid", "schema"),
            "schema":            ("trustgrid", "schema"),
            "tg_auto_create_tables": ("trustgrid", "auto_create_tables"),
            "engineer_mode":          ("trustgrid", "engineer_mode"),
        }

        _BOOL_KEYS = {"tg_auto_create_tables", "engineer_mode"}
        for key, value in updates.items():
            if key in SECRET_UPDATE_KEYS:
                continue
            if key in _mapping and value is not None:
                section, field = _mapping[key]
                if key in _BOOL_KEYS:
                    cfg[section][field] = bool(value) if not isinstance(value, str) \
                        else value.strip().lower() in ("1", "true", "yes", "on")
                else:
                    cfg[section][field] = str(value).strip()

        with open(cfg_path, "w") as f:
            yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True,
                      sort_keys=False)
        return True
    except Exception:
        return False
