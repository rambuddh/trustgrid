from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

# --- Rule Models ---

class RuleBase(BaseModel):
    rule_name: str
    rule_type: str
    category: str
    column_name: Optional[str] = None
    rule_expression: str
    rule_description: Optional[str] = None
    severity: str = "warning"
    parameters: Optional[Dict[str, Any]] = None

class RuleCreate(RuleBase):
    pass

class RuleUpdate(BaseModel):
    rule_name: Optional[str] = None
    rule_expression: Optional[str] = None
    rule_description: Optional[str] = None
    severity: Optional[str] = None

class Rule(RuleBase):
    rule_id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

# --- Run Models ---

class RunBase(BaseModel):
    run_mode: str
    compute_mode: str = "sql_warehouse"
    scope_json: Dict[str, Any]

class RunCreate(RunBase):
    run_id: Optional[str] = None

class RunResultDetail(BaseModel):
    mapping_id: Optional[str] = None
    rule_name: str
    table_fqn: str
    column_name: Optional[str] = None
    status: str
    failure_count: int
    query: str

class Run(RunBase):
    run_id: str
    status: str
    requested_at: datetime
    total_checks: int = 0
    passed_checks: int = 0
    failed_checks: int = 0
    details: Optional[List[RunResultDetail]] = None

    class Config:
        from_attributes = True

# --- Incident Models ---

class IncidentBase(BaseModel):
    incident_type: str
    status: str = "open"
    severity: str = "warning"
    summary: str
    table_fqn: str
    related_run_id: Optional[str] = None

class Incident(IncidentBase):
    incident_id: str
    created_at: datetime
    updated_at: datetime
    ai_summary: Optional[str] = None

    class Config:
        from_attributes = True

# --- Discovery Models ---

class TableMetadata(BaseModel):
    table_fqn: str
    columns: List[Dict[str, str]]
    layer: str = "unknown"
    tags: Dict[str, str] = {}
