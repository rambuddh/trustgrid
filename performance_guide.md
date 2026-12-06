# TrustGrid — Performance Optimization Guide

## 1. Asynchronous Execution
- All backend services in `/backend/services/` are implemented using `async/await`. Ensure the ASGI server (uvicorn/gunicorn) is configured with an adequate number of workers (typically `2 * cores + 1`).

## 2. Caching Strategy
- **Redis:** Configure `REDIS_URL` to enable metadata caching. This significantly reduces latency for sidebar loading and schema discovery by avoiding repeated calls to the Unity Catalog API.
- **TTL:** Adjust `TG_UC_CACHE_TTL` based on your metadata volatility (default: 300s).

## 3. SQL Warehouse Optimization
- **Serverless:** Use Databricks SQL Serverless for rule execution to benefit from instant scaling and reduced cold-start times.
- **Scaling:** Set the min/max cluster count on your warehouse to handle parallel execution of complex rule packs.

## 4. Vector Search Performance
- **Incremental Sync:** Ensure your Databricks Vector Search index is configured for incremental sync to minimize the overhead on source tables.
