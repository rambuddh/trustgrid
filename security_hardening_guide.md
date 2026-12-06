# TrustGrid — Security Hardening Guide

## 1. Network Security
- **Private Link:** Deploy the TrustGrid backend within a VNet/VPC using Databricks Private Link to ensure data never traverses the public internet.
- **TLS:** Enforce TLS 1.2+ for all communication between the frontend and backend.

## 2. Authentication & Authorization
- **OAuth 2.0:** For production, replace PAT-based authentication with Service Principal OAuth tokens.
- **UC Permissions:** TrustGrid inherits all Unity Catalog row-level and column-level security filters. Ensure the executing identity has `SELECT` and `BROWSE` permissions only on required catalogs.

## 3. PII & Data Masking
- **Auto-PII:** The platform's profiling engine uses the `GovernanceSecurityManager` to flag potential PII.
- **Masking:** Any failed records sampled for investigation must be masked in the `failed_records` table if they contain sensitive columns.

## 4. Secret Management
- **Secret Scopes:** Use Databricks Secret Scopes (`dbutils.secrets`) to store AI provider keys and database credentials. Never hardcode keys in `.env` files for production.
