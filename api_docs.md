# TrustGrid — Production API Documentation

## Authentication
Every request to the TrustGrid API must include a `Authorization: Bearer <token>` header, where the token is a valid Databricks Personal Access Token (PAT).

## Endpoints

### 1. Health & Readiness
`GET /api/v1/health`
- **Response:** `{"status": "healthy", "version": "1.0.0"}`

### 2. Rule Management
`GET /api/v1/rules`
- **Description:** List all registered data quality rules.
- **Query Params:** `category` (optional)
- **Response:** `{"ok": true, "count": 25, "rules": [...]}`

### 3. Execution
`POST /api/v1/runs`
- **Description:** Trigger a manual quality run.
- **Payload:**
  ```json
  {
    "run_mode": "table",
    "selected_table_fqns": ["gold.sales.orders"],
    "compute_mode": "sql_warehouse"
  }
  ```
- **Response:** `{"run_id": "uuid-123", "status": "pending_execute"}`

### 4. Incidents
`GET /api/v1/incidents`
- **Description:** Retrieve open data quality incidents.
- **Response:** `{"incidents": [...]}`
