"""
trustgrid/local/seed_data.py
Bootstrap realistic sample data into the local DuckDB database.

Creates all TrustGrid tables (using the EXACT same column names as the
production schema that tg_rules.py / tg_execution.py query) and populates
them with:

  - 8 base rules across different families
  - Mapped to 3 demo source tables
  - Source tables with realistic data INCLUDING intentional violations so that
    checks actually find failures
  - 10 run history records, failed records, AI suggestions, daily metrics

Column-name contract (must match what map_list / br_list / execute_manual_run
expect):
  base_rules        : rule_id, rule_name, rule_type, category, rule_expression,
                      parameters, rule_description, severity, rule_source,
                      version, tags, confidence_score, is_active, is_deleted,
                      created_at, created_by, updated_at
  rule_column_mapping: mapping_id, rule_id, catalog_name, schema_name,
                       table_name, column_name, mapping_status, is_deleted,
                       assigned_at, assigned_by, notes, override_severity,
                       override_expression, created_at, updated_at
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta

from trustgrid.local.duckdb_adapter import get_conn, _lock

_log = logging.getLogger("trustgrid.local.seed")

# ─────────────────────────────────────────────────────────────────────────────
# DDL — MUST match the column names queried by tg_rules.py and tg_execution.py
# ─────────────────────────────────────────────────────────────────────────────

_DDL = """
-- TrustGrid system tables
CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__base_rules (
    rule_id           VARCHAR PRIMARY KEY,
    rule_name         VARCHAR,
    rule_type         VARCHAR,
    category          VARCHAR,
    rule_expression   VARCHAR,
    parameters        VARCHAR,
    rule_description  VARCHAR,
    severity          VARCHAR,
    rule_source       VARCHAR DEFAULT 'manual',
    version           INT DEFAULT 1,
    tags              VARCHAR,
    confidence_score  DOUBLE DEFAULT 1.0,
    is_active         BOOLEAN DEFAULT TRUE,
    is_deleted        BOOLEAN DEFAULT FALSE,
    status            VARCHAR DEFAULT 'published',
    pyspark_logic     VARCHAR,
    created_at        VARCHAR,
    created_by        VARCHAR DEFAULT 'local_user',
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__rule_column_mapping (
    mapping_id         VARCHAR PRIMARY KEY,
    rule_id            VARCHAR,
    catalog_name       VARCHAR,
    schema_name        VARCHAR,
    table_name         VARCHAR,
    column_name        VARCHAR,
    mapping_status     VARCHAR DEFAULT 'active',
    is_deleted         BOOLEAN DEFAULT FALSE,
    assigned_at        VARCHAR,
    assigned_by        VARCHAR DEFAULT 'local_user',
    notes              VARCHAR,
    override_severity  VARCHAR,
    override_expression VARCHAR,
    activation_mode    VARCHAR DEFAULT 'selective',
    created_at         VARCHAR,
    updated_at         VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__monitored_tables (
    table_fqn              VARCHAR PRIMARY KEY,
    table_name             VARCHAR,
    display_name           VARCHAR,
    is_monitored           BOOLEAN DEFAULT TRUE,
    criticality            VARCHAR DEFAULT 'medium',
    check_frequency        VARCHAR DEFAULT 'daily',
    trigger_mode           VARCHAR DEFAULT 'schedule',
    activation_mode        VARCHAR DEFAULT 'selective',
    active_rule_count      INT DEFAULT 0,
    run_strategy           VARCHAR DEFAULT 'full',
    cdf_enabled            BOOLEAN DEFAULT FALSE,
    priority               INT DEFAULT 5,
    last_seen_version      BIGINT DEFAULT 0,
    last_processed_version BIGINT DEFAULT 0,
    last_operation         VARCHAR,
    last_event_ts          VARCHAR,
    last_run_at            VARCHAR,
    notify_on_failure      BOOLEAN DEFAULT FALSE,
    slack_webhook_url      VARCHAR,
    added_at               VARCHAR,
    updated_at             VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_run_history (
    run_id            VARCHAR PRIMARY KEY,
    run_mode          VARCHAR,
    scope_json        VARCHAR,
    requested_at      VARCHAR,
    requested_by      VARCHAR DEFAULT 'local_user',
    status            VARCHAR,
    total_checks      INT DEFAULT 0,
    passed_checks     INT DEFAULT 0,
    failed_checks     INT DEFAULT 0,
    details_json      VARCHAR,
    compute_mode      VARCHAR DEFAULT 'sql_warehouse',
    change_status     VARCHAR,
    scope_key         VARCHAR,
    external_run_id   VARCHAR,
    status_message    VARCHAR,
    progress_percent  INT DEFAULT 0,
    current_rule_name VARCHAR,
    trigger_source    VARCHAR DEFAULT 'manual',
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_run_results (
    result_id         VARCHAR PRIMARY KEY,
    run_id            VARCHAR,
    rule_id           VARCHAR,
    mapping_id        VARCHAR,
    table_fqn         VARCHAR,
    column_name       VARCHAR,
    rule_name         VARCHAR,
    status            VARCHAR,
    total_rows        BIGINT DEFAULT 0,
    passed_rows       BIGINT DEFAULT 0,
    failed_rows       BIGINT DEFAULT 0,
    failure_count     BIGINT DEFAULT 0,
    pass_rate         DOUBLE,
    error_message     VARCHAR,
    query_text        VARCHAR,
    metric_date       VARCHAR,
    compute_mode      VARCHAR DEFAULT 'sql_warehouse',
    execution_ms      INT,
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_failed_records (
    failure_id        VARCHAR PRIMARY KEY,
    run_id            VARCHAR,
    result_id         VARCHAR,
    rule_id           VARCHAR,
    mapping_id        VARCHAR,
    table_fqn         VARCHAR,
    column_name       VARCHAR,
    failed_at         VARCHAR,
    business_key      VARCHAR,
    failed_row_json   VARCHAR,
    failure_reason    VARCHAR,
    query_text        VARCHAR,
    severity          VARCHAR DEFAULT 'warning',
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__ai_rule_suggestions (
    suggestion_id     VARCHAR PRIMARY KEY,
    table_fqn         VARCHAR,
    rule_name         VARCHAR,
    rule_type         VARCHAR,
    rule_family       VARCHAR,
    column_name       VARCHAR,
    description       VARCHAR,
    logic_sql         VARCHAR,
    compiled_sql      VARCHAR,
    template_sql      VARCHAR,
    params_json       VARCHAR,
    severity          VARCHAR DEFAULT 'warning',
    confidence_score  DOUBLE DEFAULT 0.75,
    validity_status   VARCHAR DEFAULT 'valid',
    lineage_context   VARCHAR,
    source            VARCHAR DEFAULT 'ai',
    generated_by      VARCHAR DEFAULT 'anthropic',
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__ai_feedback_memory (
    feedback_id       VARCHAR PRIMARY KEY,
    table_fqn         VARCHAR,
    rule_id           VARCHAR,
    feedback_type     VARCHAR,
    feedback_text     VARCHAR,
    created_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_rule_design_history (
    session_id        VARCHAR PRIMARY KEY,
    table_fqn         VARCHAR,
    original_context  VARCHAR,
    reviewed_context  VARCHAR,
    generated_rules   VARCHAR,
    selected_rules    VARCHAR,
    rejected_rules    VARCHAR,
    feedback_list     VARCHAR,
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_failed_records_temp (
    failure_id        VARCHAR,
    table_fqn         VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_rule_metrics_daily (
    metric_id         VARCHAR PRIMARY KEY,
    metric_date       VARCHAR,
    run_id            VARCHAR,
    rule_id           VARCHAR,
    mapping_id        VARCHAR,
    rule_name         VARCHAR,
    table_fqn         VARCHAR,
    column_name       VARCHAR,
    total_checks      INT DEFAULT 0,
    passed_checks     INT DEFAULT 0,
    failed_checks     INT DEFAULT 0,
    checked_count     INT DEFAULT 0,
    failed_count      INT DEFAULT 0,
    pass_rate         DOUBLE,
    status            VARCHAR,
    compute_mode      VARCHAR DEFAULT 'sql_warehouse',
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_trigger_events (
    trigger_event_id           VARCHAR PRIMARY KEY,
    table_fqn                  VARCHAR,
    detected_version           BIGINT,
    previous_processed_version BIGINT,
    operation_type             VARCHAR,
    trigger_mode               VARCHAR,
    trigger_status             VARCHAR,
    run_id                     VARCHAR,
    error_message              VARCHAR,
    created_at                 VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_ai_table_profiles (
    profile_id        VARCHAR PRIMARY KEY,
    table_fqn         VARCHAR,
    profile_json      VARCHAR,
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_rule_versions (
    version_id        VARCHAR PRIMARY KEY,
    rule_id           VARCHAR,
    version_num       INT,
    change_type       VARCHAR,
    changed_by        VARCHAR DEFAULT 'local_user',
    payload_before    VARCHAR,
    payload_after     VARCHAR,
    changed_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__table_registry (
    table_fqn         VARCHAR PRIMARY KEY,
    display_name      VARCHAR,
    description       VARCHAR,
    owner             VARCHAR,
    created_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_ai_rule_recommendations (
    rec_id            VARCHAR PRIMARY KEY,
    table_fqn         VARCHAR,
    rule_name         VARCHAR,
    description       VARCHAR,
    confidence_score  DOUBLE,
    created_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__metrics_store (
    metric_id         VARCHAR PRIMARY KEY,
    metric_name       VARCHAR,
    metric_value      DOUBLE,
    metric_date       VARCHAR,
    created_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_known_issues (
    known_issue_id    VARCHAR PRIMARY KEY,
    rule_id           VARCHAR,
    mapping_id        VARCHAR,
    table_fqn         VARCHAR,
    column_name       VARCHAR,
    acknowledged_by   VARCHAR DEFAULT 'app_user',
    acknowledged_at   VARCHAR,
    notes             VARCHAR,
    expires_at        VARCHAR,
    jira_key          VARCHAR,
    confluence_page_id VARCHAR,
    is_active         BOOLEAN DEFAULT TRUE,
    first_seen_date   VARCHAR,
    last_seen_date    VARCHAR,
    consecutive_days  INT DEFAULT 0,
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_jira_links (
    link_id           VARCHAR PRIMARY KEY,
    table_fqn         VARCHAR,
    rule_id           VARCHAR,
    mapping_id        VARCHAR,
    jira_key          VARCHAR,
    jira_summary      VARCHAR,
    jira_status       VARCHAR,
    jira_url          VARCHAR,
    link_type         VARCHAR DEFAULT 'bug',
    created_at        VARCHAR,
    updated_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_fk_declarations (
    fk_id             VARCHAR PRIMARY KEY,
    source_table      VARCHAR,
    source_column     VARCHAR,
    ref_table         VARCHAR,
    ref_column        VARCHAR,
    constraint_name   VARCHAR,
    is_user_declared  BOOLEAN DEFAULT TRUE,
    created_by        VARCHAR DEFAULT 'app_user',
    created_at        VARCHAR
);

CREATE TABLE IF NOT EXISTS trustgrid__qa_engine__qa_cross_table_rules (
    cross_rule_id     VARCHAR PRIMARY KEY,
    rule_id           VARCHAR,
    rule_name         VARCHAR,
    rule_description  VARCHAR,
    involved_tables   VARCHAR,
    full_sql          VARCHAR,
    severity          VARCHAR DEFAULT 'warning',
    category          VARCHAR DEFAULT 'cross_table',
    is_active         BOOLEAN DEFAULT TRUE,
    created_by        VARCHAR DEFAULT 'app_user',
    created_at        VARCHAR,
    updated_at        VARCHAR
);

-- ── Demo source tables (simulated Databricks Delta tables) ──────────────────
-- These are the actual tables that QA rules run AGAINST.
-- Intentional violations are embedded so checks surface real failures.

CREATE TABLE IF NOT EXISTS demo_catalog__sales__orders (
    order_id      BIGINT,
    customer_id   BIGINT,
    order_date    DATE,
    ship_date     DATE,
    status        VARCHAR,
    total_amount  DOUBLE,
    region        VARCHAR,
    created_at    TIMESTAMP,
    updated_at    TIMESTAMP
);

CREATE TABLE IF NOT EXISTS demo_catalog__sales__customers (
    customer_id   BIGINT,
    email         VARCHAR,
    first_name    VARCHAR,
    last_name     VARCHAR,
    signup_date   DATE,
    country_code  VARCHAR,
    is_active     BOOLEAN,
    created_at    TIMESTAMP
);

CREATE TABLE IF NOT EXISTS demo_catalog__sales__products (
    product_id    VARCHAR,
    product_name  VARCHAR,
    category      VARCHAR,
    unit_price    DOUBLE,
    stock_qty     INT,
    supplier_id   VARCHAR,
    is_active     BOOLEAN
);
"""


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.utcnow().isoformat()


def _days_ago(n: int) -> str:
    return (datetime.utcnow() - timedelta(days=n)).isoformat()


def _run_ddl(conn) -> None:
    for stmt in _DDL.strip().split(";"):
        s = stmt.strip()
        if s:
            conn.execute(s)


# ─────────────────────────────────────────────────────────────────────────────
# Source data — REAL rows that rules run against (including violations)
# ─────────────────────────────────────────────────────────────────────────────

def _seed_source_orders(conn) -> None:
    """
    20 orders. Intentional violations:
      • order_id IS NULL          → violates not_null (critical)
      • status = 'pending'        → violates accepted_values [open,closed,cancelled]
      • total_amount = -5.00      → violates range (must be > 0)
    """
    # Idempotent: skip if rows already present (DuckDB has no INSERT OR IGNORE without PK)
    n = conn.execute("SELECT COUNT(*) FROM demo_catalog__sales__orders").fetchone()[0]
    if n > 0:
        _log.info("[seed] orders already seeded (%d rows), skipping", n)
        return
    ts = datetime.utcnow()
    rows = [
        # (order_id, customer_id, order_date, ship_date, status, total_amount, region)
        (1001, 1, "2024-01-10", "2024-01-15", "open",      250.00, "US"),
        (1002, 2, "2024-01-11", "2024-01-16", "closed",    185.50, "EU"),
        (1003, 3, "2024-01-12", "2024-01-17", "cancelled",  90.00, "AP"),
        (1004, 1, "2024-01-13", "2024-01-18", "open",      310.75, "US"),
        (1005, 4, "2024-01-14", "2024-01-19", "closed",    420.00, "EU"),
        (1006, 5, "2024-01-15", "2024-01-20", "open",       65.00, "US"),
        (1007, 2, "2024-01-16", "2024-01-21", "closed",    112.00, "AP"),
        (1008, 3, "2024-01-17", "2024-01-22", "open",      799.99, "US"),
        (1009, 6, "2024-01-18", "2024-01-23", "closed",    240.00, "EU"),
        (1010, 7, "2024-01-19", "2024-01-24", "cancelled",  30.00, "US"),
        (1011, 1, "2024-01-20", "2024-01-25", "open",      500.00, "AP"),
        (1012, 8, "2024-01-21", "2024-01-26", "closed",    175.00, "US"),
        (1013, 2, "2024-01-22", "2024-01-27", "open",      340.50, "EU"),
        (1014, 9, "2024-01-23", "2024-01-28", "cancelled", 210.00, "AP"),
        (1015, 3, "2024-01-24", "2024-01-29", "open",       88.00, "US"),
        # ── Intentional violations ──────────────────────────────────────────
        (None, 10, "2024-01-25", "2024-01-30", "open",     150.00, "US"),   # NULL order_id
        (9920, 11, "2024-01-26", "2024-01-31", "pending",  142.50, "EU"),   # bad status
        (8843, 12, "2024-01-27", "2024-02-01", "open",      -5.00, "US"),   # negative amount
        (7771, 13, "2024-01-28", "2024-02-02", "OPEN",     200.00, "AP"),   # wrong case (invalid)
        (6660, 14, "2024-01-29", "2024-02-03", "open",       0.00, "EU"),   # zero amount (≤ 0)
    ]
    for r in rows:
        conn.execute(
            "INSERT INTO demo_catalog__sales__orders "
            "(order_id, customer_id, order_date, ship_date, status, total_amount, region, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [r[0], r[1], r[2], r[3], r[4], r[5], r[6], ts, ts],
        )
    _log.info("[seed] Inserted %d orders (3 violations)", len(rows))


def _seed_source_customers(conn) -> None:
    """
    10 customers. Intentional violations:
      • email IS NULL             → violates not_null (critical)
      • email = 'not-an-email'    → violates regex
      • country_code = 'USA'      → violates length (must be exactly 2)
    """
    n = conn.execute("SELECT COUNT(*) FROM demo_catalog__sales__customers").fetchone()[0]
    if n > 0:
        _log.info("[seed] customers already seeded (%d rows), skipping", n)
        return
    ts = datetime.utcnow()
    rows = [
        # (customer_id, email, first_name, last_name, signup_date, country_code, is_active)
        (1, "alice@example.com",   "Alice",   "Smith",   "2023-01-01", "US", True),
        (2, "bob@acme.org",        "Bob",     "Jones",   "2023-02-15", "GB", True),
        (3, "carol@demo.co",       "Carol",   "White",   "2023-03-10", "AU", True),
        (4, "dave@shop.net",       "Dave",    "Brown",   "2023-04-05", "CA", False),
        (5, "eve@payments.io",     "Eve",     "Taylor",  "2023-05-20", "DE", True),
        (6, "frank@store.com",     "Frank",   "Martin",  "2023-06-18", "FR", True),
        (7, "grace@retail.io",     "Grace",   "Lee",     "2023-07-12", "SG", True),
        # ── Intentional violations ──────────────────────────────────────────
        (8,  None,                 "Henry",   "Clark",   "2023-08-01", "US", True),   # NULL email
        (9,  "not-an-email",       "Iris",    "Adams",   "2023-09-10", "JP", True),   # bad email
        (10, "judy@goods.com",     "Judy",    "Baker",   "2023-10-05", "USA", True),  # 3-char code
    ]
    for r in rows:
        conn.execute(
            "INSERT INTO demo_catalog__sales__customers "
            "(customer_id, email, first_name, last_name, signup_date, country_code, is_active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [r[0], r[1], r[2], r[3], r[4], r[5], r[6], ts],
        )
    _log.info("[seed] Inserted %d customers (3 violations)", len(rows))


def _seed_source_products(conn) -> None:
    n = conn.execute("SELECT COUNT(*) FROM demo_catalog__sales__products").fetchone()[0]
    if n > 0:
        _log.info("[seed] products already seeded (%d rows), skipping", n)
        return
    rows = [
        ("P001", "Widget A",    "hardware",    9.99,  100, "SUP-1", True),
        ("P002", "Gadget B",    "electronics", 49.99,  50, "SUP-2", True),
        ("P003", "Thingamajig", "misc",        14.99,  25, "SUP-1", True),
        ("P004", "Doohickey",   "hardware",     4.99, 200, "SUP-3", True),
        ("P005", "Whatsit",     "electronics", 99.99,  10, "SUP-2", False),
    ]
    for r in rows:
        conn.execute(
            "INSERT INTO demo_catalog__sales__products "
            "(product_id, product_name, category, unit_price, stock_qty, supplier_id, is_active) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            list(r),
        )
    _log.info("[seed] Inserted %d products", len(rows))


# ─────────────────────────────────────────────────────────────────────────────
# TG system-table seed data
# ─────────────────────────────────────────────────────────────────────────────

def _seed_base_rules(conn) -> list[str]:
    """
    8 rules using PRODUCTION column names:
      category        (= rule family, e.g. 'completeness')
      rule_expression (= the failure SQL predicate or SELECT)
      parameters      (= JSON params)
      rule_description
      rule_source
      confidence_score
      created_by
    """
    rules = [
        {
            "rule_name":        "orders_order_id_not_null",
            "rule_type":        "not_null",
            "category":         "completeness",
            "rule_description": "Order ID must never be null",
            "severity":         "critical",
            # render_failure_sql handles not_null from rule_type; rule_expression is the predicate
            "rule_expression":  "SELECT * FROM demo_catalog.sales.orders WHERE `order_id` IS NULL",
            "parameters":       json.dumps({"column": "order_id", "target_column": "order_id"}),
            "tags":             "pk,not-null",
        },
        {
            "rule_name":        "orders_order_id_unique",
            "rule_type":        "custom_sql",
            "category":         "uniqueness",
            "rule_description": "Order ID must be unique across all records",
            "severity":         "critical",
            # Full SELECT for unique — render_failure_sql passes it through
            "rule_expression":  "SELECT order_id, COUNT(*) AS dupes FROM demo_catalog.sales.orders GROUP BY order_id HAVING COUNT(*) > 1",
            "parameters":       json.dumps({"column": "order_id", "predicate_sql": "SELECT order_id, COUNT(*) AS dupes FROM demo_catalog.sales.orders GROUP BY order_id HAVING COUNT(*) > 1"}),
            "tags":             "pk,unique",
        },
        {
            "rule_name":        "orders_status_accepted_values",
            "rule_type":        "accepted_values",
            "category":         "validity",
            "rule_description": "Order status must be one of: open, closed, cancelled",
            "severity":         "warning",
            "rule_expression":  "SELECT * FROM demo_catalog.sales.orders WHERE `status` IS NULL OR `status` NOT IN ('open','closed','cancelled')",
            "parameters":       json.dumps({"column": "status", "target_column": "status", "values": ["open", "closed", "cancelled"]}),
            "tags":             "enum,status",
        },
        {
            "rule_name":        "orders_total_amount_positive",
            "rule_type":        "range",
            "category":         "validity",
            "rule_description": "Order total must be > 0",
            "severity":         "warning",
            "rule_expression":  "SELECT * FROM demo_catalog.sales.orders WHERE `total_amount` < 0.01",
            "parameters":       json.dumps({"column": "total_amount", "target_column": "total_amount", "min": 0.01}),
            "tags":             "range,numeric",
        },
        {
            "rule_name":        "customers_email_not_null",
            "rule_type":        "not_null",
            "category":         "completeness",
            "rule_description": "Customer email must be present",
            "severity":         "critical",
            "rule_expression":  "SELECT * FROM demo_catalog.sales.customers WHERE `email` IS NULL",
            "parameters":       json.dumps({"column": "email", "target_column": "email"}),
            "tags":             "pii,not-null",
        },
        {
            "rule_name":        "customers_email_regex",
            "rule_type":        "regex",
            "category":         "validity",
            "rule_description": "Email must be valid format",
            "severity":         "warning",
            "rule_expression":  "SELECT * FROM demo_catalog.sales.customers WHERE `email` IS NULL OR NOT REGEXP_LIKE(`email`, '^[^@]+@[^@]+\\.[^@]+$')",
            "parameters":       json.dumps({"column": "email", "target_column": "email", "pattern": "^[^@]+@[^@]+\\.[^@]+$"}),
            "tags":             "pii,email,regex",
        },
        {
            "rule_name":        "customers_country_code_length",
            "rule_type":        "length",
            "category":         "validity",
            "rule_description": "Country code must be exactly 2 characters",
            "severity":         "warning",
            "rule_expression":  "SELECT * FROM demo_catalog.sales.customers WHERE LENGTH(`country_code`) != 2",
            "parameters":       json.dumps({"column": "country_code", "target_column": "country_code", "min": 2, "max": 2}),
            "tags":             "length,iso",
        },
        {
            "rule_name":        "orders_freshness_check",
            "rule_type":        "freshness",
            "category":         "timeliness",
            "rule_description": "Orders table should receive data within 24 hours",
            "severity":         "warning",
            "rule_expression":  "SELECT * FROM demo_catalog.sales.orders WHERE `created_at` < current_timestamp() - INTERVAL 24 HOURS",
            "parameters":       json.dumps({"column": "created_at", "target_column": "created_at", "max_age_hours": 24}),
            "tags":             "freshness,sla",
        },
    ]

    rule_ids = []
    for r in rules:
        rid = str(uuid.uuid4())
        conn.execute(
            """
            INSERT OR REPLACE INTO trustgrid__qa_engine__base_rules
            (rule_id, rule_name, rule_type, category, rule_expression, parameters,
             rule_description, severity, rule_source, version, tags,
             confidence_score, is_active, is_deleted, status,
             created_at, created_by, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,1,?,1.0,true,false,'published',?,?,?)
            """,
            [
                rid, r["rule_name"], r["rule_type"], r["category"],
                r["rule_expression"], r["parameters"], r["rule_description"],
                r["severity"], "manual", r["tags"],
                _days_ago(30), "local_user", _days_ago(10),
            ],
        )
        rule_ids.append(rid)

    _log.info("[seed] Inserted %d base rules", len(rules))
    return rule_ids


def _seed_monitored_tables(conn) -> None:
    tables = [
        ("demo_catalog.sales.orders",    "orders",    "critical", "delta_version"),
        ("demo_catalog.sales.customers", "customers", "high",     "schedule"),
        ("demo_catalog.sales.products",  "products",  "medium",   "schedule"),
    ]
    for fqn, name, criticality, trigger_mode in tables:
        conn.execute(
            """
            INSERT OR REPLACE INTO trustgrid__qa_engine__monitored_tables
            (table_fqn, table_name, display_name, is_monitored, criticality,
             check_frequency, trigger_mode, activation_mode, active_rule_count,
             run_strategy, last_seen_version, last_processed_version,
             added_at, updated_at)
            VALUES (?,?,?,true,?,'daily',?,'selective',3,'full',5,4,?,?)
            """,
            [fqn, name, name.title(), criticality, trigger_mode, _days_ago(60), _now()],
        )
    _log.info("[seed] Inserted %d monitored tables", len(tables))


def _seed_mappings(conn, rule_ids: list[str]) -> list[str]:
    """
    Map rules to columns using catalog_name / schema_name / table_name (separate).
    mapping_status = 'active' is what map_list checks for effective_status = 'active'.
    """
    # rule_ids order: not_null_orders, unique_orders, status, amount, email_nn, email_rx, cc_len, freshness
    mappings = [
        (rule_ids[0], "demo_catalog", "sales", "orders",    "order_id"),
        (rule_ids[1], "demo_catalog", "sales", "orders",    "order_id"),
        (rule_ids[2], "demo_catalog", "sales", "orders",    "status"),
        (rule_ids[3], "demo_catalog", "sales", "orders",    "total_amount"),
        (rule_ids[4], "demo_catalog", "sales", "customers", "email"),
        (rule_ids[5], "demo_catalog", "sales", "customers", "email"),
        (rule_ids[6], "demo_catalog", "sales", "customers", "country_code"),
        (rule_ids[7], "demo_catalog", "sales", "orders",    "created_at"),
    ]
    mapping_ids = []
    for rule_id, cat, schema, tbl, col in mappings:
        mid = str(uuid.uuid4())
        conn.execute(
            """
            INSERT OR REPLACE INTO trustgrid__qa_engine__rule_column_mapping
            (mapping_id, rule_id, catalog_name, schema_name, table_name,
             column_name, mapping_status, is_deleted, activation_mode,
             assigned_at, assigned_by, created_at, updated_at)
            VALUES (?,?,?,?,?,?,'active',false,'selective',?,?,?,?)
            """,
            [mid, rule_id, cat, schema, tbl, col, _days_ago(20), "local_user", _days_ago(20), _now()],
        )
        mapping_ids.append(mid)
    _log.info("[seed] Inserted %d mappings", len(mappings))
    return mapping_ids


def _seed_run_history(conn, _mapping_ids: list[str]) -> list[str]:
    run_ids = []
    for i in range(10):
        run_id = str(uuid.uuid4())
        days_back = 10 - i
        total = 6  # matches the 6 rules for orders
        failed = 2 if i % 3 == 0 else 0
        passed = total - failed
        conn.execute(
            """
            INSERT OR REPLACE INTO trustgrid__qa_engine__qa_run_history
            (run_id, run_mode, scope_json, requested_at, requested_by,
             status, total_checks, passed_checks, failed_checks,
             compute_mode, progress_percent, trigger_source, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,100,?,?,?)
            """,
            [
                run_id, "table",
                json.dumps({"tables": ["demo_catalog.sales.orders"]}),
                _days_ago(days_back), "local_user",
                "completed", total, passed, failed,
                "sql_warehouse",
                "delta_version" if i < 3 else "manual",
                _days_ago(days_back), _days_ago(days_back),
            ],
        )
        run_ids.append(run_id)
    _log.info("[seed] Inserted 10 run history records")
    return run_ids


def _seed_failed_records(conn, run_ids: list[str], mapping_ids: list[str]) -> None:
    samples = [
        {
            "run_id":        run_ids[0],
            "mapping_id":    mapping_ids[2],  # status rule
            "table_fqn":     "demo_catalog.sales.orders",
            "column_name":   "status",
            "business_key":  "order_id=9920",
            "failed_row_json": json.dumps({"order_id": 9920, "status": "pending", "total_amount": 142.50}),
            "failure_reason": "status='pending' not in accepted values [open, closed, cancelled]",
            "severity":      "warning",
        },
        {
            "run_id":        run_ids[3],
            "mapping_id":    mapping_ids[3],  # range rule
            "table_fqn":     "demo_catalog.sales.orders",
            "column_name":   "total_amount",
            "business_key":  "order_id=8843",
            "failed_row_json": json.dumps({"order_id": 8843, "status": "open", "total_amount": -5.00}),
            "failure_reason": "total_amount=-5.00 violates range rule (must be > 0)",
            "severity":      "warning",
        },
        {
            "run_id":        run_ids[6],
            "mapping_id":    mapping_ids[5],  # email regex rule
            "table_fqn":     "demo_catalog.sales.customers",
            "column_name":   "email",
            "business_key":  "customer_id=9",
            "failed_row_json": json.dumps({"customer_id": 9, "email": "not-an-email", "country_code": "JP"}),
            "failure_reason": "email='not-an-email' does not match regex ^[^@]+@[^@]+\\.[^@]+$",
            "severity":      "warning",
        },
    ]
    for s in samples:
        fid = str(uuid.uuid4())
        conn.execute(
            """
            INSERT OR REPLACE INTO trustgrid__qa_engine__qa_failed_records
            (failure_id, run_id, mapping_id, table_fqn, column_name,
             failed_at, business_key, failed_row_json, failure_reason,
             severity, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [fid, s["run_id"], s["mapping_id"], s["table_fqn"], s["column_name"],
             _now(), s["business_key"], s["failed_row_json"], s["failure_reason"],
             s["severity"], _now(), _now()],
        )
    _log.info("[seed] Inserted %d failed records", len(samples))


def _seed_suggestions(conn) -> None:
    suggestions = [
        {
            "table_fqn":      "demo_catalog.sales.orders",
            "rule_name":      "orders_ship_date_after_order_date",
            "rule_type":      "comparison",
            "rule_family":    "business_logic",
            "column_name":    "ship_date",
            "description":    "Ship date must not be before order date",
            "logic_sql":      "SELECT * FROM demo_catalog.sales.orders WHERE ship_date < order_date",
            "confidence_score": 0.92,
            "severity":       "critical",
        },
        {
            "table_fqn":      "demo_catalog.sales.customers",
            "rule_name":      "customers_id_unique",
            "rule_type":      "custom_sql",
            "rule_family":    "uniqueness",
            "column_name":    "customer_id",
            "description":    "Customer ID should be unique",
            "logic_sql":      "SELECT customer_id, COUNT(*) AS dupes FROM demo_catalog.sales.customers GROUP BY customer_id HAVING COUNT(*) > 1",
            "confidence_score": 0.99,
            "severity":       "critical",
        },
        {
            "table_fqn":      "demo_catalog.sales.products",
            "rule_name":      "products_unit_price_positive",
            "rule_type":      "range",
            "rule_family":    "validity",
            "column_name":    "unit_price",
            "description":    "Unit price must be greater than 0",
            "logic_sql":      "SELECT * FROM demo_catalog.sales.products WHERE unit_price <= 0",
            "confidence_score": 0.88,
            "severity":       "warning",
        },
    ]
    for s in suggestions:
        sid = str(uuid.uuid4())
        conn.execute(
            """
            INSERT OR REPLACE INTO trustgrid__qa_engine__ai_rule_suggestions
            (suggestion_id, table_fqn, rule_name, rule_type, rule_family,
             column_name, description, logic_sql, severity, confidence_score,
             validity_status, source, generated_by, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,'valid','ai','anthropic',?,?)
            """,
            [sid, s["table_fqn"], s["rule_name"], s["rule_type"], s["rule_family"],
             s["column_name"], s["description"], s["logic_sql"],
             s["severity"], s["confidence_score"], _days_ago(5), _now()],
        )
    _log.info("[seed] Inserted %d AI suggestions", len(suggestions))


def _seed_daily_metrics(conn) -> None:
    rule_table_pairs = [
        ("orders_not_null_rule_id",  "demo_catalog.sales.orders"),
        ("orders_unique_rule_id",    "demo_catalog.sales.orders"),
        ("customers_email_rule_id",  "demo_catalog.sales.customers"),
    ]
    for i in range(14):
        d = (datetime.utcnow() - timedelta(days=13 - i)).strftime("%Y-%m-%d")
        for rule_id, table_fqn in rule_table_pairs:
            total = 100
            failed = max(0, (3 - i // 5))  # Improving trend
            passed = total - failed
            conn.execute(
                """
                INSERT OR REPLACE INTO trustgrid__qa_engine__qa_rule_metrics_daily
                (metric_id, rule_id, table_fqn, metric_date, total_checks,
                 passed_checks, failed_checks, pass_rate, created_at)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                [str(uuid.uuid4()), rule_id, table_fqn, d,
                 total, passed, failed, round(passed / total, 4), _now()],
            )
    _log.info("[seed] Inserted 14-day metrics")


def _seed_trigger_events(conn) -> None:
    for i in range(5):
        conn.execute(
            """
            INSERT OR REPLACE INTO trustgrid__qa_engine__qa_trigger_events
            (trigger_event_id, table_fqn, detected_version, previous_processed_version,
             operation_type, trigger_mode, trigger_status, run_id, created_at)
            VALUES (?,?,?,?,'WRITE','delta_version','triggered',?,?)
            """,
            [str(uuid.uuid4()), "demo_catalog.sales.orders",
             5 + i, 4 + i, str(uuid.uuid4()), _days_ago(i)],
        )
    _log.info("[seed] Inserted 5 trigger events")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def maybe_seed(force: bool = False) -> None:
    """
    Seed the database if it hasn't been seeded yet.
    Idempotent — safe to call on every startup.
    """
    conn = get_conn()

    # Check if already seeded
    try:
        with _lock:
            result = conn.execute(
                "SELECT COUNT(*) FROM trustgrid__qa_engine__base_rules"
            ).fetchone()
            if result and result[0] > 0 and not force:
                _log.info("[seed] Database already seeded (%d rules), skipping.", result[0])
                return
    except Exception:
        pass  # Table doesn't exist yet — proceed

    _log.info("[seed] Seeding local DuckDB database…")

    with _lock:
        _run_ddl(conn)
        rule_ids = _seed_base_rules(conn)
        _seed_monitored_tables(conn)
        mapping_ids = _seed_mappings(conn, rule_ids)
        run_ids = _seed_run_history(conn, mapping_ids)
        _seed_failed_records(conn, run_ids, mapping_ids)
        _seed_suggestions(conn)
        _seed_daily_metrics(conn)
        _seed_trigger_events(conn)
        # Seed source tables LAST (after schema tables exist)
        _seed_source_orders(conn)
        _seed_source_customers(conn)
        _seed_source_products(conn)

    _log.info("[seed] Local database seeded successfully.")
