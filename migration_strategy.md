# TrustGrid — Migration Strategy

## 1. Incremental Porting
- **Phase A (Foundation):** Set up the FastAPI shell and the new directory structure.
- **Phase B (Service Refactor):** Port services one by one from `trustgrid/services` to `/backend/services`, starting with Rules and Execution.
- **Phase C (Frontend Dual-Running):** Bootstrap the Next.js app and port pages iteratively, keeping the Dash app active until parity is reached.

## 2. Backward Compatibility
- **Database Schema:** Retain the current Delta table structures for rules, runs, and incidents to ensure historical data is preserved.
- **API Wrappers:** Provide a compatibility layer so existing Databricks Jobs and notebooks can still trigger runs during the migration.

## 3. Quality Assurance during Migration
- **Test-First Migration:** Write tests for the new async services before porting the logic.
- **Parity Verification:** Run the original Dash tests and the new FastAPI tests side-by-side to ensure identical logic outcomes.
- **90% Coverage Requirement:** Enforce a strict coverage threshold for all new modules in `/backend`, `/agents`, and `/rag`.

## 4. Deployment Pipeline
- **Staging Environment:** Use Databricks Asset Bundles to deploy a mirrored staging environment for the new stack.
- **Blue-Green Deployment:** Transition traffic from the legacy Dash app to the Next.js frontend using a gradual rollout.

## 5. Documentation Handover
- **Live API Docs:** Use FastAPI's Swagger UI as the living source of truth for platform integration.
- **Migration Log:** Maintain a `changes_applied.txt` to track every major architectural shift and logic migration.
