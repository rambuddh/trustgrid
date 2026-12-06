"""
trustgrid/local/mock_uc.py
Mock Unity Catalog for local development.

Returns realistic fixture data so the full UI works without a real
Databricks workspace. Data mirrors what uc_catalogs / uc_schemas /
uc_tables / uc_table_details return in production.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd

_FIXTURES_DIR = Path(__file__).parent / "fixtures"

# ── Catalog / Schema / Table tree ────────────────────────────────────────────

MOCK_CATALOG = "demo_catalog"
MOCK_SCHEMA = "sales"

MOCK_TABLES: dict[str, dict] = {
    "demo_catalog.sales.orders": {
        "columns": [
            {"name": "order_id",      "type": "BIGINT",    "comment": "Primary key"},
            {"name": "customer_id",   "type": "BIGINT",    "comment": "FK to customers"},
            {"name": "order_date",    "type": "DATE",      "comment": "Date order placed"},
            {"name": "ship_date",     "type": "DATE",      "comment": "Date shipped"},
            {"name": "status",        "type": "STRING",    "comment": "open|closed|cancelled"},
            {"name": "total_amount",  "type": "DECIMAL",   "comment": "Order total USD"},
            {"name": "region",        "type": "STRING",    "comment": "Fulfillment region"},
            {"name": "created_at",    "type": "TIMESTAMP", "comment": ""},
            {"name": "updated_at",    "type": "TIMESTAMP", "comment": ""},
        ],
        "row_count": 125_430,
    },
    "demo_catalog.sales.customers": {
        "columns": [
            {"name": "customer_id",   "type": "BIGINT",  "comment": "Primary key"},
            {"name": "email",         "type": "STRING",  "comment": "Customer email (PII)"},
            {"name": "first_name",    "type": "STRING",  "comment": ""},
            {"name": "last_name",     "type": "STRING",  "comment": ""},
            {"name": "signup_date",   "type": "DATE",    "comment": ""},
            {"name": "country_code",  "type": "STRING",  "comment": "ISO 2-char"},
            {"name": "is_active",     "type": "BOOLEAN", "comment": ""},
            {"name": "created_at",    "type": "TIMESTAMP","comment": ""},
        ],
        "row_count": 48_210,
    },
    "demo_catalog.sales.products": {
        "columns": [
            {"name": "product_id",    "type": "STRING",  "comment": "SKU"},
            {"name": "product_name",  "type": "STRING",  "comment": ""},
            {"name": "category",      "type": "STRING",  "comment": ""},
            {"name": "unit_price",    "type": "DECIMAL", "comment": ""},
            {"name": "stock_qty",     "type": "INT",     "comment": ""},
            {"name": "supplier_id",   "type": "STRING",  "comment": ""},
            {"name": "is_active",     "type": "BOOLEAN", "comment": ""},
        ],
        "row_count": 3_412,
    },
    "demo_catalog.sales.order_items": {
        "columns": [
            {"name": "item_id",       "type": "BIGINT",  "comment": "PK"},
            {"name": "order_id",      "type": "BIGINT",  "comment": "FK to orders"},
            {"name": "product_id",    "type": "STRING",  "comment": "FK to products"},
            {"name": "quantity",      "type": "INT",     "comment": ""},
            {"name": "unit_price",    "type": "DECIMAL", "comment": "Price at time of order"},
            {"name": "discount_pct",  "type": "DECIMAL", "comment": "0-100"},
        ],
        "row_count": 412_800,
    },
    "demo_catalog.sales.returns": {
        "columns": [
            {"name": "return_id",     "type": "BIGINT",  "comment": "PK"},
            {"name": "order_id",      "type": "BIGINT",  "comment": "FK to orders"},
            {"name": "return_date",   "type": "DATE",    "comment": ""},
            {"name": "reason_code",   "type": "STRING",  "comment": "defect|wrong_item|changed_mind"},
            {"name": "refund_amount", "type": "DECIMAL", "comment": ""},
        ],
        "row_count": 8_932,
    },
}

# ── Lineage edges ─────────────────────────────────────────────────────────────

MOCK_LINEAGE: list[dict] = [
    {"source_table_full_name": "demo_catalog.sales.orders",
     "target_table_full_name": "demo_catalog.sales.order_items",
     "event_time": "2024-01-15T08:00:00"},
    {"source_table_full_name": "demo_catalog.sales.products",
     "target_table_full_name": "demo_catalog.sales.order_items",
     "event_time": "2024-01-15T08:00:00"},
    {"source_table_full_name": "demo_catalog.sales.orders",
     "target_table_full_name": "demo_catalog.sales.returns",
     "event_time": "2024-01-15T08:00:00"},
]


# ── Public API (mirrors tg_db signatures) ────────────────────────────────────

def mock_uc_catalogs() -> list[str]:
    return [MOCK_CATALOG]


def mock_uc_schemas(catalog: str) -> list[str]:
    return [MOCK_SCHEMA]


def mock_uc_tables(catalog: str, schema: str) -> list[str]:
    prefix = f"{catalog}.{schema}."
    return [fqn.split(".")[-1] for fqn in MOCK_TABLES if fqn.startswith(prefix)]


def mock_uc_table_details(fqn: str) -> dict:
    info = MOCK_TABLES.get(fqn)
    if not info:
        return {"fqn": fqn, "columns": [], "row_count": None, "detail": {}}
    return {
        "fqn": fqn,
        "columns": info["columns"],
        "row_count": info.get("row_count"),
        "detail": {"name": fqn.split(".")[-1], "table_type": "DELTA"},
    }


def mock_uc_table_tags(fqn: str) -> dict[str, str]:
    """Mock table tags."""
    if fqn == "demo_catalog.sales.customers":
        return {"data_sensitivity": "high", "data_layer": "silver", "owner": "marketing"}
    if fqn == "demo_catalog.sales.orders":
        return {"data_layer": "silver", "pii": "false"}
    return {"data_layer": "bronze"}


def mock_uc_column_tags(fqn: str) -> dict[str, list[dict]]:
    """Mock column tags."""
    if fqn == "demo_catalog.sales.customers":
        return {
            "email": [{"tag_name": "pii_type", "tag_value": "email"}, {"tag_name": "sensitivity", "tag_value": "high"}],
            "customer_id": [{"tag_name": "is_pk", "tag_value": "true"}]
        }
    return {}


def mock_uc_columns(fqn: str) -> list[dict]:
    return mock_uc_table_details(fqn).get("columns", [])


def mock_uc_table_lineage(fqn: str) -> pd.DataFrame:
    rows = [
        r for r in MOCK_LINEAGE
        if r["source_table_full_name"] == fqn or r["target_table_full_name"] == fqn
    ]
    return pd.DataFrame(rows) if rows else pd.DataFrame(
        columns=["source_table_full_name", "target_table_full_name", "event_time"]
    )


def mock_list_sql_warehouses() -> list[dict]:
    return [{"id": "local-mock", "name": "Local DuckDB (mock)", "state": "RUNNING", "size": "Small"}]


def mock_list_clusters() -> list[dict]:
    return [{"label": "Local mock cluster (0000-000000-local)", "value": "0000-000000-local"}]


def mock_list_serving_endpoints() -> list[dict]:
    return [{"label": "local-mock-endpoint (READY)", "value": "local-mock-endpoint"}]


def mock_discover_primary_keys(fqn: str) -> list[str]:
    cols = mock_uc_columns(fqn)
    names = [c["name"] for c in cols]
    pks = []
    for n in names:
        if n.lower() in ("id", "pk") or n.lower().endswith("_id") or n.lower().startswith("pk_"):
            pks.append(n)
    return pks[:3]


def mock_fetch_table_sample(fqn: str, limit: int = 5) -> pd.DataFrame:
    """Return empty DF with correct columns — no actual data in local mode."""
    cols = [c["name"] for c in mock_uc_columns(fqn)]
    return pd.DataFrame(columns=cols)


# ── FK relationships ──────────────────────────────────────────────────────────
# Reflects the real FK structure of the demo sales schema.

MOCK_FK_RELATIONSHIPS: list[dict] = [
    # orders.customer_id → customers.customer_id
    {"source_table": "demo_catalog.sales.orders",      "source_column": "customer_id",
     "ref_table":    "demo_catalog.sales.customers",   "ref_column":    "customer_id",
     "constraint_name": "fk_orders_customers"},
    # order_items.order_id → orders.order_id
    {"source_table": "demo_catalog.sales.order_items", "source_column": "order_id",
     "ref_table":    "demo_catalog.sales.orders",      "ref_column":    "order_id",
     "constraint_name": "fk_items_orders"},
    # order_items.product_id → products.product_id
    {"source_table": "demo_catalog.sales.order_items", "source_column": "product_id",
     "ref_table":    "demo_catalog.sales.products",    "ref_column":    "product_id",
     "constraint_name": "fk_items_products"},
    # returns.order_id → orders.order_id
    {"source_table": "demo_catalog.sales.returns",     "source_column": "order_id",
     "ref_table":    "demo_catalog.sales.orders",      "ref_column":    "order_id",
     "constraint_name": "fk_returns_orders"},
]


def mock_uc_fk_relationships(fqn: str) -> pd.DataFrame:
    """Return FK edges where fqn is either the source or the referenced table."""
    rows = [
        r for r in MOCK_FK_RELATIONSHIPS
        if r["source_table"] == fqn or r["ref_table"] == fqn
    ]
    cols = ["source_table", "source_column", "ref_table", "ref_column", "constraint_name"]
    return pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)


def mock_uc_set_table_tag(fqn: str, tag_name: str, tag_value: str) -> bool:
    """Mock writing a table tag."""
    print(f"[MOCK UC] Table {fqn}: SET TAG '{tag_name}' = '{tag_value}'")
    return True


def mock_uc_set_column_tag(fqn: str, column_name: str, tag_name: str, tag_value: str) -> bool:
    """Mock writing a column tag."""
    print(f"[MOCK UC] Table {fqn}, Column {column_name}: SET TAG '{tag_name}' = '{tag_value}'")
    return True
