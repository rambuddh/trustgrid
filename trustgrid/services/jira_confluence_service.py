"""
trustgrid/services/jira_confluence_service.py
JIRA and Confluence integration for TrustGrid.

JIRA:
  - Create tickets for new (unacknowledged) QA failures
  - Link existing JIRA tickets to known issues
  - Search for open tickets related to a table/rule
  - Deduplicate: never open a second ticket if one is already open

Confluence:
  - Fetch a page's plain-text content to inject as AI context
    (e.g. "this table has a known migration bug described in page XYZ")

Configuration (env vars):
  JIRA_URL            https://your-org.atlassian.net
  JIRA_TOKEN          Personal access token (cloud) or Bearer token (DC)
  JIRA_PROJECT_KEY    Project key to create issues in (default: DQ)
  CONFLUENCE_URL      https://your-org.atlassian.net/wiki
  CONFLUENCE_TOKEN    Same PAT as JIRA (usually)
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import requests

from trustgrid.tg_config import (
    JIRA_URL, JIRA_TOKEN, JIRA_PROJECT_KEY,
    CONFLUENCE_URL, CONFLUENCE_TOKEN,
    JIRA_LINKS_TABLE,
)
from trustgrid.tg_db import qry, qry_exec

_log = logging.getLogger("trustgrid.jira")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize(v: str) -> str:
    return (v or "").replace("'", "''")


def _jira_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {JIRA_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _is_configured() -> bool:
    return bool(JIRA_URL and JIRA_TOKEN)


def _confluence_configured() -> bool:
    return bool(CONFLUENCE_URL and CONFLUENCE_TOKEN)


# ---------------------------------------------------------------------------
# JIRA — ticket creation
# ---------------------------------------------------------------------------

def create_jira_ticket(
    summary: str,
    description: str,
    table_fqn: str = "",
    rule_name: str = "",
    severity: str = "warning",
    issue_type: str = "Bug",
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """
    Create a JIRA issue for a QA failure.

    Returns {"jira_key": "DQ-123", "jira_url": "...", "created": True}
    or      {"jira_key": "", "created": False, "error": "..."}
    """
    if not _is_configured():
        return {"jira_key": "", "created": False, "error": "JIRA not configured"}

    priority_map = {"critical": "High", "warning": "Medium", "info": "Low"}
    priority = priority_map.get(severity, "Medium")

    all_labels = ["trustgrid", "data-quality"] + (labels or [])
    if table_fqn:
        all_labels.append(table_fqn.replace(".", "_"))

    payload = {
        "fields": {
            "project": {"key": JIRA_PROJECT_KEY},
            "summary": summary[:255],
            "description": {
                "type": "doc",
                "version": 1,
                "content": [
                    {
                        "type": "paragraph",
                        "content": [{"type": "text", "text": description}],
                    }
                ],
            },
            "issuetype": {"name": issue_type},
            "priority": {"name": priority},
            "labels": all_labels,
        }
    }

    try:
        resp = requests.post(
            f"{JIRA_URL}/rest/api/3/issue",
            headers=_jira_headers(),
            json=payload,
            timeout=10,
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            key = data.get("key", "")
            return {
                "jira_key": key,
                "jira_url": f"{JIRA_URL}/browse/{key}",
                "created": True,
            }
        return {
            "jira_key": "",
            "created": False,
            "error": f"HTTP {resp.status_code}: {resp.text[:200]}",
        }
    except Exception as exc:
        return {"jira_key": "", "created": False, "error": str(exc)}


def search_open_tickets(
    table_fqn: str,
    rule_name: str = "",
    token: str = "",
    warehouse_id: str = "",
) -> list[dict[str, Any]]:
    """
    Return open JIRA tickets linked to this table/rule.
    First checks the local qa_jira_links table, then queries JIRA directly.
    """
    results: list[dict[str, Any]] = []

    # Check local links table first (fast, no network)
    try:
        df = qry(
            f"""SELECT jira_key, jira_summary, jira_status, jira_url
                FROM {JIRA_LINKS_TABLE}
                WHERE table_fqn = '{_sanitize(table_fqn)}'
                  AND jira_status NOT IN ('Done', 'Closed', 'Resolved')
                ORDER BY created_at DESC LIMIT 10""",
            token, warehouse_id, context="search_jira_links",
        )
        if not df.empty:
            results = df.to_dict(orient="records")
    except Exception:
        pass

    if results or not _is_configured():
        return results

    # Live JIRA search as fallback
    label = table_fqn.replace(".", "_")
    jql = f'project = "{JIRA_PROJECT_KEY}" AND labels = "{label}" AND statusCategory != Done ORDER BY created DESC'
    try:
        resp = requests.get(
            f"{JIRA_URL}/rest/api/3/search",
            headers=_jira_headers(),
            params={"jql": jql, "maxResults": 10, "fields": "summary,status"},
            timeout=10,
        )
        if resp.ok:
            for issue in resp.json().get("issues", []):
                key = issue.get("key", "")
                results.append({
                    "jira_key": key,
                    "jira_summary": issue["fields"].get("summary", ""),
                    "jira_status": issue["fields"].get("status", {}).get("name", ""),
                    "jira_url": f"{JIRA_URL}/browse/{key}",
                })
    except Exception as exc:
        _log.debug("JIRA search failed: %s", exc)

    return results


def link_ticket_to_issue(
    known_issue_id: str,
    jira_key: str,
    table_fqn: str,
    rule_id: str,
    mapping_id: str,
    token: str,
    warehouse_id: str = "",
    jira_summary: str = "",
    jira_status: str = "Open",
) -> bool:
    """Persist a link between a known issue and a JIRA ticket."""
    now = _now()
    link_id = str(uuid.uuid4())
    jira_url = f"{JIRA_URL}/browse/{jira_key}" if JIRA_URL else ""
    return qry_exec(
        f"""INSERT INTO {JIRA_LINKS_TABLE}
              (link_id, table_fqn, rule_id, mapping_id, jira_key, jira_summary,
               jira_status, jira_url, link_type, created_at, updated_at)
            VALUES
              ('{link_id}', '{_sanitize(table_fqn)}', '{_sanitize(rule_id)}',
               '{_sanitize(mapping_id)}', '{_sanitize(jira_key)}',
               '{_sanitize(jira_summary)}', '{_sanitize(jira_status)}',
               '{_sanitize(jira_url)}', 'bug', '{now}', '{now}')""",
        token, warehouse_id, context="link_jira_ticket",
    )


def create_tickets_for_run(
    run_result: dict[str, Any],
    token: str,
    warehouse_id: str = "",
) -> list[str]:
    """
    Post-run hook: for every unacknowledged failure in the run, check if a
    JIRA ticket already exists; if not, create one.

    Returns list of created JIRA keys.
    """
    if not _is_configured():
        return []

    created_keys: list[str] = []
    details = run_result.get("details", [])

    for d in details:
        if d.get("status") != "failed":
            continue
        if d.get("known_issue"):
            continue  # already acknowledged — skip

        table_fqn = str(d.get("table_fqn") or "")
        rule_name = str(d.get("rule_name") or "")
        severity = str(d.get("severity") or "warning")
        failure_count = int(d.get("failure_count") or 0)

        # Don't create a ticket if one is already open for this rule+table
        existing = search_open_tickets(table_fqn, rule_name, token, warehouse_id)
        if existing:
            continue

        summary = f"[TrustGrid] Data quality failure: {rule_name} on {table_fqn}"
        description = (
            f"Rule: {rule_name}\n"
            f"Table: {table_fqn}\n"
            f"Column: {d.get('column_name') or 'N/A'}\n"
            f"Failures: {failure_count}\n"
            f"Severity: {severity}\n"
            f"Run ID: {run_result.get('run_id', 'N/A')}\n\n"
            f"Auto-created by TrustGrid. Review the Failed Records page for details."
        )

        result = create_jira_ticket(
            summary=summary,
            description=description,
            table_fqn=table_fqn,
            rule_name=rule_name,
            severity=severity,
        )

        if result.get("created") and result.get("jira_key"):
            key = result["jira_key"]
            created_keys.append(key)
            # Persist the link
            try:
                link_ticket_to_issue(
                    known_issue_id="",
                    jira_key=key,
                    table_fqn=table_fqn,
                    rule_id=str(d.get("rule_id") or ""),
                    mapping_id=str(d.get("mapping_id") or ""),
                    token=token,
                    warehouse_id=warehouse_id,
                    jira_summary=summary,
                    jira_status="Open",
                )
            except Exception:
                pass

    return created_keys


# ---------------------------------------------------------------------------
# Confluence — context fetching for AI prompts
# ---------------------------------------------------------------------------

def fetch_confluence_page_text(
    page_id: str,
    max_chars: int = 4000,
) -> str:
    """
    Fetch a Confluence page and return its body as plain text.
    Used to inject known-bug context into AI rule generation prompts.
    """
    if not _confluence_configured():
        return ""

    try:
        resp = requests.get(
            f"{CONFLUENCE_URL}/rest/api/content/{page_id}",
            headers={
                "Authorization": f"Bearer {CONFLUENCE_TOKEN}",
                "Accept": "application/json",
            },
            params={"expand": "body.storage"},
            timeout=10,
        )
        if not resp.ok:
            return ""

        # Strip HTML tags from storage format (basic approach)
        import re
        body = resp.json().get("body", {}).get("storage", {}).get("value", "")
        text = re.sub(r"<[^>]+>", " ", body)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:max_chars]
    except Exception as exc:
        _log.debug("Confluence fetch failed for page %s: %s", page_id, exc)
        return ""


def search_confluence_pages(
    query: str,
    space_key: str = "",
    max_results: int = 5,
) -> list[dict[str, Any]]:
    """Search Confluence for pages related to a query (e.g. a table name or bug)."""
    if not _confluence_configured():
        return []

    params: dict[str, Any] = {
        "cql": f'text ~ "{query}" AND type = "page"',
        "limit": max_results,
        "expand": "metadata.labels",
    }
    if space_key:
        params["cql"] = f'space = "{space_key}" AND ' + params["cql"]

    try:
        resp = requests.get(
            f"{CONFLUENCE_URL}/rest/api/content/search",
            headers={
                "Authorization": f"Bearer {CONFLUENCE_TOKEN}",
                "Accept": "application/json",
            },
            params=params,
            timeout=10,
        )
        if not resp.ok:
            return []

        pages = []
        for r in resp.json().get("results", []):
            pages.append({
                "page_id": r.get("id", ""),
                "title": r.get("title", ""),
                "url": f"{CONFLUENCE_URL}/pages/{r.get('id', '')}",
            })
        return pages
    except Exception as exc:
        _log.debug("Confluence search failed: %s", exc)
        return []
