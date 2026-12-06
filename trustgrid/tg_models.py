from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator
from dataclasses import dataclass, field

RuleStatus = Literal["draft", "validated", "published", "retired"]
ExecutionMode = Literal["sql_warehouse", "pyspark_cluster", "workflow_job"]
PolicyFrequency = Literal["daily", "weekly", "monthly", "custom"]

RuleType = Literal[
    "not_null",
    "unique",
    "accepted_values",
    "regex",
    "range",
    "freshness",
    "length",
    "comparison",
    "custom_sql",
    "custom_pyspark",
    "cross_table",
]
Severity = Literal["critical", "warning", "info"]
ReviewDecision = Literal["approve", "review", "reject"]
TriggerMode = Literal["schedule", "delta_version", "cdf", "event"]
RunStrategy = Literal["full", "incremental", "hybrid"]

@dataclass
class RuleDefinition:
    rule_id: str
    rule_name: str
    category: str
    description: str
    severity: str = "warning"
    tags: list[str] = field(default_factory=list)
    rule_source: str = "manual"
    is_active: bool = True

@dataclass
class RuleVersion:
    version_id: str
    rule_id: str
    version_num: int
    status: RuleStatus
    sql_expression: str = ""
    pyspark_expression: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    created_at: str = ""
    created_by: str = "app_user"

@dataclass
class RuleArtifact:
    artifact_id: str
    rule_id: str
    version_num: int
    artifact_type: str = "python"
    module_name: str = ""
    entrypoint: str = ""
    source_code: str = ""
    validation_status: str = "draft"
    package_uri: str = ""
    created_at: str = ""
    created_by: str = "app_user"

@dataclass
class RuleValidationResult:
    ok: bool
    syntax_ok: bool = False
    interface_ok: bool = False
    sample_run_ok: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

@dataclass
class RuleMapping:
    mapping_id: str
    rule_id: str
    catalog_name: str
    schema_name: str
    table_name: str
    column_name: str
    mapping_status: str = "active"
    override_severity: str | None = None
    override_expression: str | None = None
    override_parameters: dict[str, Any] = field(default_factory=dict)

    @property
    def table_fqn(self) -> str:
        return f"{self.catalog_name}.{self.schema_name}.{self.table_name}"

@dataclass
class TableExecutionPolicy:
    policy_id: str
    table_fqn: str
    is_active: bool = True
    frequency: PolicyFrequency = "daily"
    execution_mode: ExecutionMode = "sql_warehouse"
    trigger_mode: str = "schedule"
    warehouse_id: str = ""
    workflow_name: str = ""
    cluster_id: str = ""
    custom_cron: str = ""
    run_window_start: str = ""
    run_window_end: str = ""
    notify_on_failure: bool = True
    slack_channel: str = ""
    rule_scope: str = "all_active"

@dataclass
class ExecutionRequest:
    run_mode: str
    execution_mode: ExecutionMode
    selected_rule_ids: list[str] = field(default_factory=list)
    selected_mapping_ids: list[str] = field(default_factory=list)
    selected_table_fqns: list[str] = field(default_factory=list)
    warehouse_id: str = ""
    workflow_name: str = ""
    cluster_id: str = ""
    job_params: dict[str, Any] = field(default_factory=dict)

class ColumnProfile(BaseModel):
    name: str
    data_type: str
    nullable: bool = True
    null_ratio: Optional[float] = None
    distinct_ratio: Optional[float] = None
    min_value: Optional[str] = None
    max_value: Optional[str] = None
    top_values: list[str] = Field(default_factory=list)
    sample_values: list[str] = Field(default_factory=list)
    inferred_semantics: list[str] = Field(default_factory=list)
    likely_key: bool = False
    likely_freshness_column: bool = False


class TableProfile(BaseModel):
    table_fqn: str
    row_count: Optional[int] = None
    delta_version: Optional[int] = None
    columns: list[ColumnProfile] = Field(default_factory=list)
    partition_columns: list[str] = Field(default_factory=list)
    primary_key_columns: list[str] = Field(default_factory=list)
    lineage_upstream_tables: list[str] = Field(default_factory=list)
    lineage_downstream_tables: list[str] = Field(default_factory=list)
    table_tags: dict[str, str] = Field(default_factory=dict)
    column_tags: dict[str, list[dict]] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class RuleSpec(BaseModel):
    rule_id: Optional[str] = None
    name: str
    description: str
    rule_type: RuleType
    table_fqn: str
    column_name: Optional[str] = None
    severity: Severity = "warning"
    tags: list[str] = Field(default_factory=list)
    active: bool = True
    params: dict[str, Any] = Field(default_factory=dict)
    generated_by: str = "human"

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return value.strip()


class CompiledRule(BaseModel):
    rule_spec: RuleSpec
    sql_predicate: Optional[str] = None
    pyspark_predicate: Optional[str] = None


class RuleMappingSuggestion(BaseModel):
    table_fqn: str
    rule_name: str
    column_name: str
    confidence: float
    reason: str
    source: str = "ai"


class RuleReview(BaseModel):
    rule_name: str
    decision: ReviewDecision
    confidence: float
    correctness_score: float
    ambiguity_score: float
    false_positive_risk: float
    duplicate_risk: float
    severity_recommendation: Severity
    rationale: str
    suggested_edits: list[str] = Field(default_factory=list)


class SuggestionValidationResult(BaseModel):
    rule_name: str
    column_name: Optional[str] = None
    validity_status: Literal["valid", "invalid", "review"] = "review"
    validation_message: str = ""
    duplicate_with_existing: bool = False


class MonitoringTarget(BaseModel):
    table_fqn: str
    trigger_mode: TriggerMode = "delta_version"
    run_strategy: RunStrategy = "hybrid"
    last_seen_version: Optional[int] = None
    last_run_at: Optional[str] = None
    cdf_enabled: bool = False
    priority: int = 3


class FeedbackEvent(BaseModel):
    table_fqn: str
    rule_name: str
    original_prompt: Optional[str] = None
    generated_payload: dict[str, Any] = Field(default_factory=dict)
    final_payload: dict[str, Any] = Field(default_factory=dict)
    status: Literal["approved", "rejected", "edited"]
    reason: Optional[str] = None


class RunRequest(BaseModel):
    run_mode: Literal["rule", "mapping", "table", "tables"]
    scope_items: list[str] = Field(default_factory=list)
    requested_by: str = "app_user"


class RunResult(BaseModel):
    run_id: str
    status: Literal["completed", "failed", "partial_success", "queued"]
    total_checks: int = 0
    passed_checks: int = 0
    failed_checks: int = 0
    details_json: str = "{}"


class TableDescriptionReview(BaseModel):
    table_fqn: str
    original_context: dict[str, Any] = Field(default_factory=dict)
    refined_business_context: str = ""
    refined_generation_logic: str = ""
    refined_column_relations: str = ""
    refined_examples: str = ""
    suggested_target_columns: list[str] = Field(default_factory=list)
    readiness_score: int = 0
    readiness_label: Literal["low", "medium", "high"] = "medium"
    strengths: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    ai_notes: str = ""


class GeneratedRuleReviewItem(BaseModel):
    rule_name: str
    rule_type: str
    column_name: Optional[str] = None
    rule_description: str = ""
    rule_expression: str = ""
    confidence_score: float = 0.0
    review_action: Literal["keep", "reject", "edit"] = "keep"
    review_reason: Optional[str] = None


class TableRuleDesignHistory(BaseModel):
    table_fqn: str
    target_columns: list[str] = Field(default_factory=list)
    original_context: dict[str, Any] = Field(default_factory=dict)
    reviewed_context: dict[str, Any] = Field(default_factory=dict)
    generated_rules: list[dict[str, Any]] = Field(default_factory=list)
    selected_rules: list[dict[str, Any]] = Field(default_factory=list)
    rejected_rules: list[dict[str, Any]] = Field(default_factory=list)
    feedback: list[dict[str, Any]] = Field(default_factory=list)
    readiness_score: int = 0


# ---------------------------------------------------------------------------
# Enhanced rule families and AI suggestion model (additive — no breakage)
# ---------------------------------------------------------------------------

RuleFamily = Literal[
    "not_null",
    "unique",
    "regex",
    "range",
    "accepted_values",
    "freshness",
    "length",
    "comparison",
    "one_to_one_mapping",
    "parent_child_consistency",
    "cross_table_reconciliation",
    "conditional_dependency",
    "aggregate_anomaly",
    "lineage_consistency",
    "referential_integrity",
    "hierarchy_consistency",
    "temporal_ordering",
    "cross_table",
    "custom_sql",
    "custom_pyspark",
]

RULE_FAMILY_LABELS: dict[str, str] = {
    "not_null": "Not Null",
    "unique": "Unique",
    "regex": "Regex Pattern",
    "range": "Numeric Range",
    "accepted_values": "Accepted Values",
    "freshness": "Freshness / Timeliness",
    "length": "String Length",
    "comparison": "Column Comparison",
    "one_to_one_mapping": "One-to-One Mapping",
    "parent_child_consistency": "Parent-Child Consistency",
    "cross_table_reconciliation": "Cross-Table Reconciliation",
    "conditional_dependency": "Conditional Dependency",
    "aggregate_anomaly": "Aggregate Anomaly",
    "lineage_consistency": "Lineage Consistency",
    "referential_integrity": "Referential Integrity",
    "hierarchy_consistency": "Hierarchy Consistency",
    "temporal_ordering": "Temporal Ordering",
    "cross_table": "Cross-Table Rule",
    "custom_sql": "Custom SQL",
    "custom_pyspark": "Custom PySpark",
}


@dataclass
class FKRelationship:
    """A single foreign-key edge between two tables."""
    source_table: str
    source_column: str
    ref_table: str
    ref_column: str
    constraint_name: str = ""
    is_user_declared: bool = False


@dataclass
class RCAChainLink:
    """One hop in a root-cause analysis chain."""
    table_fqn: str
    depth: int
    failure_status: str          # "failing" | "passing" | "unknown"
    failed_rules: list[str]
    is_suspected_origin: bool = False
    last_checked: str = ""


class KnownIssue(BaseModel):
    """An acknowledged persistent failure."""
    known_issue_id: str
    rule_id: str = ""
    mapping_id: str = ""
    table_fqn: str
    column_name: str = ""
    acknowledged_by: str = "app_user"
    acknowledged_at: str = ""
    notes: str = ""
    expires_at: str = ""
    jira_key: str = ""
    confluence_page_id: str = ""
    is_active: bool = True


class AIRuleSuggestion(BaseModel):
    """Structured rule suggestion returned by AI services."""
    rule_name: str
    rule_description: str = ""
    rule_family: str = "custom_sql"
    rule_type: str = "custom_sql"
    target_columns: list[str] = Field(default_factory=list)
    column_name: Optional[str] = None
    pk_columns: list[str] = Field(default_factory=list)
    explanation: str = ""
    confidence_score: float = 0.0
    logic_sql: str = ""
    compiled_sql: str = ""
    template_sql: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    severity: str = "warning"
    tags: list[str] = Field(default_factory=list)
    lineage_context: Optional[str] = None
    free_form: bool = False
    source: str = "ai"


@dataclass
class RuleTemplate:
    template_id: str
    name: str
    rule_type: str
    description: str = ""
    parameters_json: str = "{}"
    ai_generated: bool = True
    confidence_score: float = 0.0
    domain: str = ""
    layer: str = ""
    status: str = "draft"
    template_key: str = ""


@dataclass
class RuleInstanceRecord:
    instance_id: str
    template_id: str
    catalog_name: str
    schema_name: str
    table_name: str
    column_name: str = ""
    status: str = "draft"
    thresholds_json: str = "{}"
    source_rule_id: str = ""
    source_mapping_id: str = ""

    @property
    def table_fqn(self) -> str:
        return f"{self.catalog_name}.{self.schema_name}.{self.table_name}"


@dataclass
class RuleRunRecord:
    rule_run_id: str
    run_id: str
    instance_id: str
    run_timestamp: str
    delta_version: int | None = None
    status: str = "queued"
    failed_count: int = 0
    total_count: int = 0


@dataclass
class RuleFailureRecord:
    failure_id: str
    run_id: str
    rule_run_id: str
    instance_id: str
    primary_keys_json: str = "{}"
    failure_reason: str = ""
    snapshot_json: str = "{}"


@dataclass
class RuleLearningStateRecord:
    instance_id: str
    baseline_metrics_json: str = "{}"
    drift_score: float = 0.0
    noise_score: float = 0.0
    auto_tuned_thresholds_json: str = "{}"
    last_updated: str = ""


@dataclass
class EntityRelationshipRecord:
    relationship_id: str
    left_table: str
    right_table: str
    join_condition: str
    relationship_type: str = "fk"
    confidence_score: float = 1.0
    evidence: str = ""
    status: str = "approved"



class FailedRecordRow(BaseModel):
    """A single failed record captured during rule execution."""
    failure_id: str
    run_id: str = ""
    result_id: str = ""
    rule_id: str = ""
    mapping_id: str = ""
    table_fqn: str = ""
    column_name: str = ""
    business_key: str = ""
    failed_row_json: str = "{}"
    failure_reason: str = ""
    query_text: str = ""
    severity: str = "warning"
    created_at: str = ""