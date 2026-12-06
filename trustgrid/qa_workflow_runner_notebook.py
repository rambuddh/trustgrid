# Databricks notebook source
# QA workflow runner for TrustGrid
# This notebook is intended to be attached to a Databricks Job task.
# It expects the TrustGrid package/repo to be available on the cluster path.

# COMMAND ----------

dbutils.widgets.text("host", "")
dbutils.widgets.text("databricks_host", "")
dbutils.widgets.text("databricks_token", "")
dbutils.widgets.text("catalog", "")
dbutils.widgets.text("run_mode", "mapping")
dbutils.widgets.text("table_fqns", "")
dbutils.widgets.text("mapping_ids", "")
dbutils.widgets.text("rule_ids", "")
dbutils.widgets.text("warehouse_id", "")
dbutils.widgets.text("job_params", "{}")
dbutils.widgets.text("cluster_id", "")

host = dbutils.widgets.get("host") or dbutils.widgets.get("databricks_host")
run_mode = dbutils.widgets.get("run_mode")
table_fqns = [x.strip() for x in dbutils.widgets.get("table_fqns").split(",") if x.strip()]
mapping_ids = [x.strip() for x in dbutils.widgets.get("mapping_ids").split(",") if x.strip()]
rule_ids = [x.strip() for x in dbutils.widgets.get("rule_ids").split(",") if x.strip()]
warehouse_id = dbutils.widgets.get("warehouse_id").strip()
job_params = dbutils.widgets.get("job_params").strip()
cluster_id = dbutils.widgets.get("cluster_id").strip()

print("TrustGrid QA workflow runner")
print({
    "host": host,
    "run_mode": run_mode,
    "table_fqns": table_fqns,
    "mapping_ids": mapping_ids,
    "rule_ids": rule_ids,
    "warehouse_id": warehouse_id,
    "cluster_id": cluster_id,
})

# COMMAND ----------

import os

host_value = host
token_value = dbutils.widgets.get("databricks_token")
warehouse_id_value = warehouse_id
catalog_value = dbutils.widgets.get("catalog")

if catalog_value:
    os.environ["TG_CATALOG"] = catalog_value
if host_value:
    os.environ["DATABRICKS_HOST"] = host_value
if token_value:
    os.environ["DATABRICKS_TOKEN"] = token_value
if warehouse_id_value:
    os.environ["DATABRICKS_WAREHOUSE_ID"] = warehouse_id_value

# COMMAND ----------

from trustgrid.tg_execution import execute_manual_run
from trustgrid.tg_config import DB_TOKEN_ENV


# COMMAND ----------

import trustgrid.tg_db as _tg_db

if host:
    _host_val = host.strip().rstrip('/')
    _tg_db.DB_HOST = _host_val if _host_val.startswith(('http://', 'https://')) else f"https://{_host_val}"

result = execute_manual_run(
    token=DB_TOKEN_ENV or "",
    warehouse_id=warehouse_id,
    run_mode=run_mode,
    selected_rule_ids=rule_ids,
    selected_mapping_ids=mapping_ids,
    selected_table_fqns=table_fqns,
    compute_mode="sql_warehouse" if warehouse_id else "dedicated_compute",
    job_id="",
    notebook_path="",
    create_job_if_missing="no",
    job_params=job_params,
    cluster_id=cluster_id,
)

print(result)
dbutils.notebook.exit(str(result))