# TrustGrid — Deployment Guide

## Prerequisites
- Databricks Workspace (Unity Catalog enabled)
- SQL Warehouse (Serverless recommended)
- Python 3.10+

## Local Deployment
1. `pip install -r requirements.txt`
2. Configure `.env` with `DATABRICKS_HOST` and `DATABRICKS_TOKEN`.
3. `make setup`
4. `make start`

## Databricks App Deployment
1. Install Databricks CLI.
2. Initialize the bundle: `databricks bundle init`.
3. Deploy to your workspace:
   ```bash
   cd infrastructure/dab
   databricks bundle deploy
   ```

## Kubernetes Deployment
1. Ensure a Redis instance is available.
2. Update `infrastructure/helm/values.yaml` with your secret references.
3. `helm install trustgrid ./infrastructure/helm`
