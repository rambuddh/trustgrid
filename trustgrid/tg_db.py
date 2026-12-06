# =============================================================================
# trustgrid/tg_db.py — TrustGrid
# Data-access layer: SQL Warehouse queries + Databricks REST API helpers.
# All functions are stateless; connection pooling is handled internally.
#
# LOCAL MODE (TG_LOCAL_MODE=true):
#   qry() and qry_exec() route to DuckDB via trustgrid.local.duckdb_adapter.
#   Unity Catalog helpers return fixture data from trustgrid.local.mock_uc.
#   All other behaviour (REST API, job submission) is gracefully skipped.
# =============================================================================
import logging, os , requests
from urllib.parse import quote, urlencode
from datetime import datetime
import re
import time

import pandas as pd
from trustgrid.tg_config import (
    DB_TOKEN_ENV,
    SQL_HTTP_PATH,
    LOCAL_MODE,
    get_databricks_host,
    get_databricks_sql_http_path,
    get_databricks_token,
    get_databricks_warehouse_id,
)
from trustgrid.services.runtime_secret_service import resolve_runtime_value

# ── Local mode detection ──────────────────────────────────────────────────────
if not LOCAL_MODE:
    try:
        from databricks import sql as dbsql
    except ImportError:
        dbsql = None  # type: ignore

# ── TTL cache for Unity Catalog metadata queries ─────────────────────────────
# Avoids re-querying UC on every page render. Invalidated by refresh buttons.
import threading as _threading

_uc_cache: dict = {}
_uc_cache_lock = _threading.Lock()
_UC_TTL_SECONDS = int(os.environ.get("TG_UC_CACHE_TTL", "300"))  # 5 min default


def _uc_cache_get(key: str):
    with _uc_cache_lock:
        entry = _uc_cache.get(key)
        if entry and (time.time() - entry["ts"]) < _UC_TTL_SECONDS:
            return entry["value"]
    return None


def _uc_cache_set(key: str, value) -> None:
    with _uc_cache_lock:
        _uc_cache[key] = {"value": value, "ts": time.time()}


def invalidate_uc_cache() -> None:
    """Call this when the user clicks a Refresh button to force fresh UC data."""
    with _uc_cache_lock:
        _uc_cache.clear()

# ─────────────────────────────────────────────────────────────────────────────
# SQL WAREHOUSE
# ─────────────────────────────────────────────────────────────────────────────
_sql_conn_cache: dict = {}

# trustgrid/tg_db.py:20-40
logger = logging.getLogger(__name__)

class TgDbError(RuntimeError):
    def __init__(self, operation: str, sql: str = "", original: Exception | None = None):
        sql_preview = " ".join((sql or "").split())[:300]
        message = f"{operation} failed"
        if sql_preview:
            message += f" | sql={sql_preview}"
        if original:
            message += f" | error={type(original).__name__}: {original}"
        super().__init__(message)
        self.operation = operation
        self.sql_preview = sql_preview
        self.original = original



_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def sql_quote(value) -> str:
    if value is None:
        return "NULL"
    return "'" + str(value).replace("'", "''") + "'"


def sql_bool(value: bool) -> str:
    return "TRUE" if bool(value) else "FALSE"


def sql_int(value, default: int = 0) -> str:
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return str(int(default))


def sql_float(value, default: float = 0.0) -> str:
    try:
        return str(float(value))
    except (TypeError, ValueError):
        return str(float(default))


def json_sql(value) -> str:
    import json
    return sql_quote(json.dumps(value, sort_keys=True, default=str))


def safe_identifier(identifier: str) -> str:
    clean = str(identifier or '').strip()
    if not clean or not _IDENTIFIER_RE.match(clean):
        raise ValueError(f"Unsafe SQL identifier: {identifier}")
    return clean


def safe_fqn(fqn: str) -> str:
    parts = [safe_identifier(part) for part in str(fqn or '').split('.') if str(part).strip()]
    if len(parts) != 3:
        raise ValueError(f"Expected catalog.schema.table FQN, got: {fqn}")
    return '.'.join(parts)


def quoted_identifier(identifier: str) -> str:
    clean = str(identifier or '').strip()
    if not clean:
        raise ValueError('Missing SQL identifier')
    return '`' + clean.replace('`', '``') + '`'


def quoted_namespace(*parts: str) -> str:
    quoted = [quoted_identifier(part) for part in parts if str(part or '').strip()]
    if not quoted:
        raise ValueError('Missing namespace parts')
    return '.'.join(quoted)


_BOOTSTRAP_ATTEMPTED: set[str] = set()  # (token_hash, warehouse_id) pairs — avoid retry loops


def _is_table_not_found(exc: Exception) -> bool:
    msg = str(exc or "")
    return "TABLE_OR_VIEW_NOT_FOUND" in msg or "42P01" in msg


def _maybe_autobootstrap(token: str, warehouse_id: str) -> bool:
    """If trustgrid.auto_create_tables is enabled, run bootstrap once per
    (token, warehouse_id) pair so a TABLE_NOT_FOUND becomes self-healing."""
    try:
        from trustgrid.tg_config import TG_AUTO_CREATE_TABLES
    except Exception:
        return False
    if not TG_AUTO_CREATE_TABLES:
        return False
    key = f"{hash((token or '')[:12])}:{warehouse_id or ''}"
    if key in _BOOTSTRAP_ATTEMPTED:
        return False
    _BOOTSTRAP_ATTEMPTED.add(key)
    try:
        from trustgrid.tg_rules import bootstrap_tables
        bootstrap_tables(token=token, warehouse_id=warehouse_id)
        logger.info("[tg_db] auto-bootstrap ran after TABLE_NOT_FOUND")
        return True
    except Exception as exc:
        logger.warning("[tg_db] auto-bootstrap failed: %s", exc)
        return False


def _maybe_raise_db_error(operation: str, sql: str, exc: Exception, raise_on_error: bool):
    # Downgrade TABLE_NOT_FOUND to warning — readers expect empty-frame fallback
    # on first boot before bootstrap, and the trace spams logs otherwise.
    if _is_table_not_found(exc):
        logger.warning("[tg_db] %s skipped — TABLE_NOT_FOUND | sql=%s",
                       operation, " ".join((sql or "").split())[:200])
        if raise_on_error:
            raise TgDbError(operation=operation, sql=sql, original=exc) from exc
        return
    logger.exception("[tg_db] %s failed | sql=%s", operation, " ".join((sql or "").split())[:300])
    if raise_on_error:
        raise TgDbError(operation=operation, sql=sql, original=exc) from exc

def _resolve_sql_settings(
    token: str = "",
    warehouse_id: str = "",
    host: str = "",
    http_path: str = "",
) -> tuple[str, str, str]:
    token = resolve_runtime_value(token or DB_TOKEN_ENV or "", fallback=token or DB_TOKEN_ENV or "")
    warehouse_id = resolve_runtime_value(warehouse_id or "", fallback=warehouse_id or "")
    t = get_databricks_token(token or DB_TOKEN_ENV or "")
    resolved_host = get_databricks_host(host)
    wh_id = get_databricks_warehouse_id(warehouse_id)
    resolved_http_path = get_databricks_sql_http_path(
        explicit_warehouse_id=wh_id,
        explicit_http_path=http_path or SQL_HTTP_PATH or "",
    )
    return t, resolved_host, resolved_http_path

def get_sql_conn(
    token: str = "",
    warehouse_id: str = "",
    host: str = "",
    http_path: str = "",
    raise_on_error: bool = False,
):
    t, host, http_path = _resolve_sql_settings(
        token=token,
        warehouse_id=warehouse_id,
        host=host,
        http_path=http_path,
    )

    if not host:
        exc = ValueError("Missing DATABRICKS_HOST")
        logger.error("[tg_db] %s", exc)
        if raise_on_error:
            raise TgDbError("connect", "", exc) from exc
        return None

    if not http_path:
        exc = ValueError("Missing SQL warehouse path / warehouse id")
        logger.error("[tg_db] %s", exc)
        if raise_on_error:
            raise TgDbError("connect", "", exc) from exc
        return None

    if not t:
        exc = ValueError("Missing Databricks token")
        logger.error("[tg_db] %s", exc)
        if raise_on_error:
            raise TgDbError("connect", "", exc) from exc
        return None

    sql_host = host.replace("https://", "").replace("http://", "").rstrip("/")

    try:
        return dbsql.connect(
            server_hostname=sql_host,
            http_path=http_path,
            access_token=t,
        )
    except Exception as exc:
        _maybe_raise_db_error("connect", f"host={sql_host} http_path={http_path}", exc, raise_on_error)
        return None

def test_sql_connection(token: str = "", warehouse_id: str = "", host: str = "", http_path: str = ""):
    if LOCAL_MODE:
        from trustgrid.local.duckdb_adapter import test_local_connection
        return test_local_connection()
    # --- production path below ---
    conn = get_sql_conn(token=token, warehouse_id=warehouse_id, host=host, http_path=http_path)
    if not conn:
        return False, "Unable to create SQL connection. Check host, token, and warehouse configuration."

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT current_catalog()")
            row = cur.fetchone()
        return True, f"Connected successfully. current_catalog={row[0] if row else 'unknown'}"
    except Exception as exc:
        return False, str(exc)
    finally:
        try:
            conn.close()
        except Exception:
            pass


def qry(
    sql: str,
    token: str = "",
    warehouse_id: str = "",
    host: str = "",
    http_path: str = "",
    context: str = "",
    raise_on_error: bool = False,
):
    if LOCAL_MODE:
        from trustgrid.local.duckdb_adapter import qry_local
        return qry_local(sql, context=context)

    conn = get_sql_conn(
        token=token,
        warehouse_id=warehouse_id,
        host=host,
        http_path=http_path,
        raise_on_error=raise_on_error,
    )
    if conn is None:
        return pd.DataFrame()

    cur = None
    try:
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description] if cur.description else []
        return pd.DataFrame(rows, columns=cols)
    except Exception as exc:
        operation = f"query:{context}" if context else "query"
        # Self-heal: if TABLE_NOT_FOUND + auto-create enabled, bootstrap once
        # then retry silently.  Still returns empty frame on second failure.
        if _is_table_not_found(exc) and _maybe_autobootstrap(token, warehouse_id):
            try:
                cur.close()
            except Exception:
                pass
            try:
                cur = conn.cursor()
                cur.execute(sql)
                rows = cur.fetchall()
                cols = [d[0] for d in cur.description] if cur.description else []
                return pd.DataFrame(rows, columns=cols)
            except Exception as retry_exc:
                _maybe_raise_db_error(operation, sql, retry_exc, raise_on_error)
                return pd.DataFrame()
        _maybe_raise_db_error(operation, sql, exc, raise_on_error)
        return pd.DataFrame()
    finally:
        try:
            if cur is not None:
                cur.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


def qry_exec(
    sql: str,
    token: str = "",
    warehouse_id: str = "",
    host: str = "",
    http_path: str = "",
    context: str = "",
    raise_on_error: bool = False,
):
    if LOCAL_MODE:
        from trustgrid.local.duckdb_adapter import qry_exec_local
        return qry_exec_local(sql, context=context)

    conn = get_sql_conn(
        token=token,
        warehouse_id=warehouse_id,
        host=host,
        http_path=http_path,
        raise_on_error=raise_on_error,
    )
    if not conn:
        return False

    cur = None
    try:
        cur = conn.cursor()
        cur.execute(sql)
        commit = getattr(conn, "commit", None)
        if callable(commit):
            commit()
        return True
    except Exception as exc:
        rollback = getattr(conn, "rollback", None)
        if callable(rollback):
            try:
                rollback()
            except Exception:
                pass
        operation = f"exec:{context}" if context else "exec"
        _maybe_raise_db_error(operation, sql, exc, raise_on_error)
        return False
    finally:
        try:
            if cur is not None:
                cur.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

# ─────────────────────────────────────────────────────────────────────────────
# DATABRICKS REST API
# ─────────────────────────────────────────────────────────────────────────────
def _resolve_rest_host(host: str = "") -> str:
    return get_databricks_host(host)

def db_api(method: str, path: str, token: str, payload: dict = None, host: str = "") -> dict:
    """Generic Databricks REST API call. Always returns a dict."""
    token = resolve_runtime_value(token, fallback=token)
    resolved_host = _resolve_rest_host(host)
    resolved_token = get_databricks_token(token)
    if not resolved_host:
        return {"ok": False, "error": "Missing DATABRICKS_HOST", "data": {}, "body": ""}
    if not resolved_token:
        return {"ok": False, "error": "Missing Databricks token", "data": {}, "body": ""}
    url = f"{resolved_host.rstrip('/')}/api{path}"
    headers = {"Authorization": f"Bearer {resolved_token}", "Content-Type": "application/json"}
    try:
        method_upper = str(method or 'GET').upper()
        if method_upper == 'GET':
            resp = requests.get(url, headers=headers, timeout=30)
        elif method_upper == 'POST':
            resp = requests.post(url, headers=headers, json=payload or {}, timeout=30)
        elif method_upper == 'PUT':
            resp = requests.put(url, headers=headers, json=payload or {}, timeout=30)
        elif method_upper == 'DELETE':
            resp = requests.delete(url, headers=headers, json=payload or {}, timeout=30)
        else:
            return {"ok": False, "error": f"Unsupported method: {method}", "data": {}, "body": ""}
        body = resp.text or ''
        try:
            data = resp.json() if body else {}
        except Exception:
            data = {}
        if resp.status_code >= 400:
            return {"ok": False, "error": f"HTTP {resp.status_code}", "data": data or {}, "body": body[:1000]}
        return {"ok": True, "data": data or {}, "body": body[:1000]}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "data": {}, "body": ""}


def fetch_table_sample(table_fqn: str, token: str = '', warehouse_id: str = '', limit: int = 5) -> pd.DataFrame:
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_fetch_table_sample
        return mock_fetch_table_sample(table_fqn, limit)
    # --- production path below ---
    safe_limit = max(1, min(int(limit or 5), 20))
    return qry(f"SELECT * FROM {table_fqn} LIMIT {safe_limit}", token, warehouse_id, context='fetch_table_sample')


def discover_primary_keys(fqn: str, token: str = '', warehouse_id: str = '') -> list[str]:
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_discover_primary_keys
        return mock_discover_primary_keys(fqn)
    # --- production path below ---
    detail = uc_table_details(fqn, token)  # warehouse_id not needed for UC REST metadata
    columns = detail.get('columns', []) or []
    names = [str(c.get('name') or '') for c in columns if c.get('name')]
    lowered = {n.lower(): n for n in names}
    preferred = []
    for key in ('id', 'pk'):
        if key in lowered:
            preferred.append(lowered[key])
    for n in names:
        ln = n.lower()
        if ln.endswith('_id') or ln.endswith('_key') or ln.startswith('pk_'):
            preferred.append(n)
    seen = []
    for n in preferred:
        if n not in seen:
            seen.append(n)
    return seen[:3]
# ─────────────────────────────────────────────────────────────────────────────
# DATABRICKS SERVING ENDPOINTS LIST
# ─────────────────────────────────────────────────────────────────────────────

def list_serving_endpoints(token: str) -> list[dict]:
    token = (token or '').strip()
    if not token:
        return []

    r = db_api("GET", "/2.0/serving-endpoints", token)
    if not r.get("ok"):
        return []

    endpoints = r.get("data", {}).get("endpoints", []) or []
    return [
        {
            "label": f"{e.get('name', '')} ({e.get('state', {}).get('ready', 'unknown')})",
            "value": e.get("name", ""),
        }
        for e in endpoints
        if e.get("name")
    ]

# ── Cluster helpers ───────────────────────────────────────────────────────────

def list_clusters_raw(token: str) -> dict:
    return db_api("GET", "/2.0/clusters/list", token)


def start_cluster(cluster_id: str, token: str) -> dict:
    return db_api("POST", "/2.0/clusters/start", token, {"cluster_id": cluster_id})


def get_cluster(cluster_id: str, token: str) -> dict:
    r = db_api("GET", f"/2.0/clusters/get?cluster_id={cluster_id}", token)
    return r["data"] if r["ok"] else {}

def list_sql_warehouses(token: str = ""):
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_list_sql_warehouses
        return mock_list_sql_warehouses()
    # --- production path below ---
    token = resolve_runtime_value(token or DB_TOKEN_ENV or "", fallback=token or DB_TOKEN_ENV or "")
    t = get_databricks_token(token or DB_TOKEN_ENV or "")
    host = get_databricks_host("").rstrip("/")

    if not host:
        print("[tg_db] Missing DATABRICKS_HOST")
        return []
    if not t:
        print("[tg_db] Missing Databricks token")
        return []

    url = f"{host}/api/2.0/sql/warehouses"
    headers = {"Authorization": f"Bearer {t}"}

    try:
        r = requests.get(url, headers=headers, timeout=20)
        print("[tg_db] list_sql_warehouses status:", r.status_code)
        if r.status_code >= 400:
            print("[tg_db] list_sql_warehouses response:", r.text[:500])
        r.raise_for_status()
        payload = r.json()
        warehouses = payload.get("warehouses", []) or []

        return [
            {
                "id": w.get("id", ""),
                "name": w.get("name", ""),
                "state": w.get("state", ""),
                "size": w.get("cluster_size", ""),
            }
            for w in warehouses
            if w.get("id")
        ]
    except Exception as exc:
        print(f"[tg_db] list_sql_warehouses error: {exc}")
        return []

def list_clusters(token: str) -> list[dict]:
    token = resolve_runtime_value(token or DB_TOKEN_ENV or "", fallback=token or DB_TOKEN_ENV or "")
    resolved_token = get_databricks_token(token or DB_TOKEN_ENV or "")
    if not resolved_token:
        return []

    host = get_databricks_host("").rstrip("/")
    if not host:
        return []

    try:
        headers = {"Authorization": f"Bearer {resolved_token}"}
        resp = requests.get(f"{host}/api/2.0/clusters/list", headers=headers, timeout=20)
        resp.raise_for_status()
        payload = resp.json() or {}
        clusters = payload.get("clusters", []) or []
        return [
            {
                "label": f"{c.get('cluster_name', 'Unnamed')} ({c.get('cluster_id', '')})",
                "value": c.get("cluster_id", ""),
            }
            for c in clusters
            if c.get("cluster_id")
        ]
    except Exception as exc:
        print(f"[list_clusters] failed: {exc}")
        return []

# ── Job / Run helpers ─────────────────────────────────────────────────────────

def run_notebook(notebook_path: str, cluster_id: str, token: str,
                 params: dict = None) -> dict:
    payload = {
        "run_name": f"TG_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        "existing_cluster_id": cluster_id,
        "notebook_task": {
            "notebook_path": notebook_path,
            "base_parameters": params or {},
        },
    }
    return db_api("POST", "/2.1/jobs/runs/submit", token, payload)


def get_run_status(run_id: int, token: str) -> dict:
    r = db_api("GET", f"/2.1/jobs/runs/get?run_id={run_id}", token)
    return r["data"] if r["ok"] else {}


def trigger_workflow(job_id: str, token: str, params: dict):
    host = get_databricks_host("").rstrip("/")
    token = resolve_runtime_value(token or DB_TOKEN_ENV or "", fallback=token or DB_TOKEN_ENV or "")
    resolved_token = get_databricks_token(token or DB_TOKEN_ENV or "")
    if not host:
        raise Exception("DATABRICKS_HOST is not configured")
    if not resolved_token:
        raise Exception("No Databricks token available for workflow trigger")

    try:
        job_id_int = int(job_id)
    except (ValueError, TypeError):
        raise Exception(f"Invalid job ID: {job_id!r} — must be a numeric Databricks job ID")

    str_params = {}
    if isinstance(params, dict):
        str_params = {str(k): str(v) for k, v in params.items()}

    payload = {
        "job_id": job_id_int,
        "notebook_params": str_params,
    }

    url = f"{host}/api/2.1/jobs/run-now"
    headers = {"Authorization": f"Bearer {resolved_token}", "Content-Type": "application/json"}

    resp = requests.post(url, json=payload, headers=headers, timeout=30)

    if resp.status_code != 200:
        raise Exception(f"Workflow trigger failed (HTTP {resp.status_code}): {resp.text[:500]}")

    return resp.json()


def list_jobs(token: str) -> dict:
    return db_api("GET", "/2.1/jobs/list?limit=100&expand_tasks=false", token)

# trustgrid/tg_db.py
def get_workflow_run(run_id: str, token: str):
    host = get_databricks_host("").rstrip("/")
    token = resolve_runtime_value(token or DB_TOKEN_ENV or "", fallback=token or DB_TOKEN_ENV or "")
    t = get_databricks_token(token or DB_TOKEN_ENV or "")
    if not host or not t or not str(run_id or "").strip():
        return {}

    url = f"{host}/api/2.1/jobs/runs/get"
    headers = {"Authorization": f"Bearer {t}"}
    resp = requests.get(url, headers=headers, params={"run_id": str(run_id)}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def map_databricks_run_status(run_payload: dict) -> tuple[str, str]:
    state = (run_payload or {}).get("state") or {}
    life_cycle = str(state.get("life_cycle_state") or "").upper()
    result_state = str(state.get("result_state") or "").upper()
    state_message = str(state.get("state_message") or "")

    if life_cycle in {"PENDING", "QUEUED"}:
        return "queued", state_message or "Queued in Databricks"
    if life_cycle in {"RUNNING", "TERMINATING", "BLOCKED"}:
        return "running", state_message or "Running in Databricks"
    if life_cycle in {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}:
        if result_state == "SUCCESS":
            return "completed", state_message or "Completed"
        if result_state in {"FAILED", "TIMEDOUT", "CANCELED"}:
            return "failed", state_message or result_state.title()
        return "failed", state_message or "Finished with unknown result"

    return "queued", state_message or "Status pending"

# ── Secrets ───────────────────────────────────────────────────────────────────

def get_secret_scope_keys(scope: str, token: str) -> list:
    r = db_api("GET", f"/2.0/secrets/list?scope={scope}", token)
    return [s["key"] for s in r["data"].get("secrets", [])] if r["ok"] else []


def list_secret_scopes(token: str) -> list:
    r = db_api("GET", "/2.0/secrets/scopes/list", token)
    return [s["name"] for s in r["data"].get("scopes", [])] if r["ok"] else []


# ─────────────────────────────────────────────────────────────────────────────
# UNITY CATALOG METADATA  (REST — no SQL warehouse needed)
# ─────────────────────────────────────────────────────────────────────────────

def uc_catalogs(token: str, warehouse_id: str = "") -> list:
    """
    List Unity Catalog catalogs.
    Strategy: when a warehouse_id is available use SQL (SHOW CATALOGS) — more
    reliable in Databricks Apps where the REST UC API may need extra perms.
    Falls back to REST API if warehouse execution fails.
    """
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_catalogs
        return mock_uc_catalogs()

    cache_key = f"catalogs:{token[:8]}:{warehouse_id}"
    cached = _uc_cache_get(cache_key)
    if cached is not None:
        return cached

    # ── Primary: SQL via warehouse (fastest, most permissive) ────────────────
    wh = warehouse_id or get_databricks_warehouse_id()
    if wh:
        try:
            df = qry("SHOW CATALOGS", token=token, warehouse_id=wh, context="uc_catalogs")
            if df is not None and not df.empty:
                col = next((c for c in df.columns if "catalog" in c.lower()), df.columns[0])
                result = sorted(df[col].dropna().tolist())
                _uc_cache_set(cache_key, result)
                return result
        except Exception as exc:
            print(f"[tg_db] SHOW CATALOGS via warehouse failed, trying REST: {exc}")

    # ── Fallback: REST API ────────────────────────────────────────────────────
    r = db_api("GET", "/2.1/unity-catalog/catalogs", token)
    if not r.get("ok"):
        print(f"[tg_db] UC catalogs REST error: {r.get('error')} {r.get('body', '')[:300]}")
        return []
    result = [c.get("name") for c in r.get("data", {}).get("catalogs", []) if c.get("name")]
    _uc_cache_set(cache_key, result)
    return result


def uc_schemas(catalog: str, token: str, warehouse_id: str = "") -> list:
    """
    List schemas in a catalog.
    Prefers SQL (SHOW SCHEMAS IN <catalog>) over REST API.
    """
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_schemas
        return mock_uc_schemas(catalog)

    cache_key = f"schemas:{token[:8]}:{catalog}:{warehouse_id}"
    cached = _uc_cache_get(cache_key)
    if cached is not None:
        return cached

    # ── Primary: SQL ─────────────────────────────────────────────────────────
    wh = warehouse_id or get_databricks_warehouse_id()
    if wh:
        try:
            df = qry(f"SHOW SCHEMAS IN {quoted_identifier(catalog)}", token=token, warehouse_id=wh,
                     context="uc_schemas")
            if df is not None and not df.empty:
                col = next((c for c in df.columns if "schema" in c.lower() or "database" in c.lower()),
                           df.columns[0])
                result = sorted(df[col].dropna().tolist())
                _uc_cache_set(cache_key, result)
                return result
        except Exception as exc:
            print(f"[tg_db] SHOW SCHEMAS via warehouse failed, trying REST: {exc}")

    # ── Fallback: REST API ────────────────────────────────────────────────────
    r = db_api("GET", f"/2.1/unity-catalog/schemas?{urlencode({'catalog_name': catalog})}", token)
    if not r.get("ok"):
        print(f"[tg_db] UC schemas REST error for {catalog}: {r.get('error')} {r.get('body', '')[:300]}")
        return []
    result = [s.get("name") for s in r.get("data", {}).get("schemas", []) if s.get("name")]
    _uc_cache_set(cache_key, result)
    return result


def uc_tables(catalog: str, schema: str, token: str, warehouse_id: str = "") -> list:
    """
    List tables in a schema.
    Prefers SQL (SHOW TABLES IN <catalog>.<schema>) over REST API.
    """
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_tables
        return mock_uc_tables(catalog, schema)

    cache_key = f"tables:{token[:8]}:{catalog}.{schema}:{warehouse_id}"
    cached = _uc_cache_get(cache_key)
    if cached is not None:
        return cached

    # ── Primary: SQL ─────────────────────────────────────────────────────────
    wh = warehouse_id or get_databricks_warehouse_id()
    if wh:
        try:
            df = qry(f"SHOW TABLES IN {quoted_namespace(catalog, schema)}", token=token, warehouse_id=wh,
                     context="uc_tables")
            if df is not None and not df.empty:
                col = next((c for c in df.columns if "tablename" in c.lower() or "table" in c.lower()),
                           df.columns[-1])
                result = sorted(df[col].dropna().tolist())
                _uc_cache_set(cache_key, result)
                return result
        except Exception as exc:
            print(f"[tg_db] SHOW TABLES via warehouse failed, trying REST: {exc}")

    # ── Fallback: REST API ────────────────────────────────────────────────────
    r = db_api("GET", f"/2.1/unity-catalog/tables?{urlencode({'catalog_name': catalog, 'schema_name': schema})}", token)
    if not r.get("ok"):
        print(f"[tg_db] UC tables REST error for {catalog}.{schema}: {r.get('error')} {r.get('body', '')[:300]}")
        return []
    result = [t.get("name") for t in r.get("data", {}).get("tables", []) if t.get("name")]
    _uc_cache_set(cache_key, result)
    return result


def uc_table_details(fqn: str, token: str) -> dict:
    """Return {fqn, columns:[{name,type,comment}], row_count, detail} for a UC table."""
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_table_details
        return mock_uc_table_details(fqn)
    # --- production path below ---
    cache_key = f"detail:{token[:8]}:{fqn}"
    cached = _uc_cache_get(cache_key)
    if cached is not None:
        return cached
    parts = fqn.split(".")
    if len(parts) != 3:
        return {"fqn": fqn, "columns": [], "row_count": None, "detail": {}}
    catalog, schema, table = parts

    table_path = quote(f"{catalog}.{schema}.{table}", safe="")
    r = db_api("GET", f"/2.1/unity-catalog/tables/{table_path}", token)

    if not r.get("ok"):
        print(f"[tg_db] UC table detail error for {fqn}: {r.get('error')} {r.get('body', '')[:300]}")
        return {"fqn": fqn, "columns": [], "row_count": None, "detail": {}}
    detail = r.get("data", {}) or {}
    cols = [
        {
            "name": c.get("name", ""),
            "type": c.get("type_text") or c.get("type_name") or "?",
            "comment": c.get("comment", "") or "",
        }
        for c in detail.get("columns", []) or []
    ]
    result = {"fqn": fqn, "columns": cols, "row_count": None, "detail": detail}
    _uc_cache_set(cache_key, result)
    return result


def uc_columns(fqn: str, token: str) -> list:
    """Shortcut — returns just the columns list for a UC table."""
    return uc_table_details(fqn, token).get("columns", [])


def uc_table_lineage(fqn: str, token: str, warehouse_id: str = "") -> pd.DataFrame:
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_table_lineage
        return mock_uc_table_lineage(fqn)
    # --- production path below ---
    safe_fqn = fqn.replace("'", "''")
    sql = f"SELECT source_table_full_name, target_table_full_name, event_time FROM system.access.table_lineage WHERE source_table_full_name = '{safe_fqn}' OR target_table_full_name = '{safe_fqn}' ORDER BY event_time DESC LIMIT 500"
    return qry(sql, token, warehouse_id)


def uc_column_lineage(fqn: str, token: str, warehouse_id: str = "") -> pd.DataFrame:
    safe_fqn = fqn.replace("'", "''")
    sql = f"SELECT source_table_full_name, source_column_name, target_table_full_name, target_column_name, event_time FROM system.access.column_lineage WHERE source_table_full_name = '{safe_fqn}' OR target_table_full_name = '{safe_fqn}' ORDER BY event_time DESC LIMIT 1000"
    return qry(sql, token, warehouse_id)

def uc_table_tags(fqn: str, token: str, warehouse_id: str = "") -> dict[str, str]:
    """Fetch table-level tags from Unity Catalog information_schema."""
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_table_tags
        return mock_uc_table_tags(fqn)
    try:
        parts = fqn.split(".")
        if len(parts) != 3:
            return {}
        catalog, schema, table = [p.strip() for p in parts]
        if catalog.startswith("__"):
            return {}
        sql = f"""
        SELECT tag_name, tag_value
        FROM {catalog}.information_schema.table_tags
        WHERE schema_name = '{schema.replace("'", "''")}'
          AND table_name = '{table.replace("'", "''")}'
        """
        df = qry(sql, token, warehouse_id, context="uc_table_tags")
        if df.empty:
            return {}
        return dict(zip(df["tag_name"].astype(str), df["tag_value"].astype(str)))
    except Exception:
        return {}


def uc_column_tags(fqn: str, token: str, warehouse_id: str = "") -> dict[str, list[dict]]:
    """Fetch column-level tags from Unity Catalog information_schema."""
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_column_tags
        return mock_uc_column_tags(fqn)
    try:
        parts = fqn.split(".")
        if len(parts) != 3:
            return {}
        catalog, schema, table = [p.strip() for p in parts]
        if catalog.startswith("__"):
            return {}
        sql = f"""
        SELECT column_name, tag_name, tag_value
        FROM {catalog}.information_schema.column_tags
        WHERE schema_name = '{schema.replace("'", "''")}'
          AND table_name = '{table.replace("'", "''")}'
        """
        df = qry(sql, token, warehouse_id, context="uc_column_tags")
        if df.empty:
            return {}
        res = {}
        for col, group in df.groupby("column_name"):
            res[str(col)] = group[["tag_name", "tag_value"]].to_dict("records")
        return res
    except Exception:
        return {}


def uc_table_layer(fqn: str, token: str, warehouse_id: str = "") -> str:
    """
    Resolve table layer from Unity Catalog tags.
    Returns: bronze | silver | gold | '' (if not found or unsupported)
    """
    tags = uc_table_tags(fqn, token, warehouse_id)
    val = str(tags.get("data_layer", "")).strip().lower()
    if val in ("bronze", "silver", "gold"):
        return val
    return ""


def uc_set_table_tag(fqn: str, tag_name: str, tag_value: str, token: str, warehouse_id: str = "") -> bool:
    """Write a table-level tag back to Unity Catalog."""
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_set_table_tag
        return mock_uc_set_table_tag(fqn, tag_name, tag_value)
    safe_val = tag_value.replace("'", "''")
    sql = f"ALTER TABLE {fqn} SET TAGS ('{tag_name}' = '{safe_val}')"
    return qry_exec(sql, token, warehouse_id, context="uc_set_table_tag")


def uc_set_column_tag(fqn: str, column_name: str, tag_name: str, tag_value: str, token: str, warehouse_id: str = "") -> bool:
    """Write a column-level tag back to Unity Catalog."""
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_set_column_tag
        return mock_uc_set_column_tag(fqn, column_name, tag_name, tag_value)
    safe_val = tag_value.replace("'", "''")
    sql = f"ALTER TABLE {fqn} ALTER COLUMN {column_name} SET TAGS ('{tag_name}' = '{safe_val}')"
    return qry_exec(sql, token, warehouse_id, context="uc_set_column_tag")


def fetch_one(sql: str, token: str = "", warehouse_id: str = "") -> dict:
    df = qry(sql, token, warehouse_id)
    return {} if df.empty else df.iloc[0].to_dict()


def uc_fk_relationships(fqn: str, token: str, warehouse_id: str = "") -> pd.DataFrame:
    """
    Return FK relationships for a table.
    In local mode: returns fixture data from mock_uc.
    In production: queries information_schema.referential_constraints + key_column_usage.
    """
    if LOCAL_MODE:
        from trustgrid.local.mock_uc import mock_uc_fk_relationships
        return mock_uc_fk_relationships(fqn)

    # Production: Unity Catalog stores FK constraints in information_schema
    parts = fqn.split(".")
    if len(parts) != 3:
        return pd.DataFrame(columns=["source_table", "source_column", "ref_table", "ref_column", "constraint_name"])
    catalog, schema, table = parts
    safe = lambda s: s.replace("'", "''")
    sql = f"""
    SELECT
        CONCAT(kcu.table_catalog, '.', kcu.table_schema, '.', kcu.table_name) AS source_table,
        kcu.column_name AS source_column,
        CONCAT(kcu2.table_catalog, '.', kcu2.table_schema, '.', kcu2.table_name) AS ref_table,
        kcu2.column_name AS ref_column,
        rc.constraint_name
    FROM {catalog}.information_schema.referential_constraints rc
    JOIN {catalog}.information_schema.key_column_usage kcu
        ON rc.constraint_name = kcu.constraint_name
        AND rc.constraint_catalog = kcu.constraint_catalog
    JOIN {catalog}.information_schema.key_column_usage kcu2
        ON rc.unique_constraint_name = kcu2.constraint_name
        AND rc.unique_constraint_catalog = kcu2.constraint_catalog
    WHERE (kcu.table_schema = '{safe(schema)}' AND kcu.table_name = '{safe(table)}')
       OR (kcu2.table_schema = '{safe(schema)}' AND kcu2.table_name = '{safe(table)}')
    """
    try:
        return qry(sql, token, warehouse_id, context="uc_fk_relationships")
    except Exception:
        return pd.DataFrame(columns=["source_table", "source_column", "ref_table", "ref_column", "constraint_name"])
