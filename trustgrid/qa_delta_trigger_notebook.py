# Databricks notebook source
# Delta-aware trigger watcher for TrustGrid

# COMMAND ----------

dbutils.widgets.text("databricks_token", "")
dbutils.widgets.text("warehouse_id", "")
dbutils.widgets.text("job_id", "")
dbutils.widgets.text("execution_mode", "sql_warehouse")

import os

os.environ["DATABRICKS_TOKEN"] = dbutils.widgets.get("databricks_token")
os.environ["DATABRICKS_WAREHOUSE_ID"] = dbutils.widgets.get("warehouse_id")

from trustgrid.tg_config import DB_TOKEN_ENV
from trustgrid.services.delta_trigger_service import check_and_trigger_delta_runs

result = check_and_trigger_delta_runs(
    token=DB_TOKEN_ENV or "",
    warehouse_id=dbutils.widgets.get("warehouse_id").strip(),
    execution_mode=dbutils.widgets.get("execution_mode").strip() or "sql_warehouse",
    job_id=dbutils.widgets.get("job_id").strip(),
)
print(result)
dbutils.notebook.exit(str(result))