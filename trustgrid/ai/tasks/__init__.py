from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any

from trustgrid.ai.providers import AIRequest, call_ai_text


@dataclass(slots=True)
class AITaskSpec:
    task_name: str
    prompt: str
    system: str = ""
    provider: str = "databricks"
    model: str = ""
    api_key: str = ""
    endpoint: str = ""
    databricks_mode: str = ""
    gateway_url: str = ""
    expected_schema: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AITaskResult:
    task_name: str
    ok: bool
    raw_text: str
    parsed: dict[str, Any] = field(default_factory=dict)
    confidence_score: float = 0.0
    error: str = ""


def _extract_json(raw: str) -> dict[str, Any]:
    text = str(raw or "").replace("```json", "").replace("```", "").strip()
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end <= start:
        return {}
    try:
        parsed = json.loads(text[start:end])
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def run_ai_task(spec: AITaskSpec) -> AITaskResult:
    raw = call_ai_text(
        AIRequest(
            prompt=spec.prompt,
            system=spec.system,
            provider=spec.provider,
            model=spec.model,
            api_key=spec.api_key,
            endpoint=spec.endpoint,
            databricks_mode=spec.databricks_mode,
            gateway_url=spec.gateway_url,
        )
    )
    parsed = _extract_json(raw)
    ok = not str(raw).startswith("ERROR:")
    confidence = float(parsed.get("confidence_score") or parsed.get("confidence") or (0.75 if ok else 0.0) or 0.0)
    return AITaskResult(
        task_name=spec.task_name,
        ok=ok,
        raw_text=raw,
        parsed=parsed,
        confidence_score=max(0.0, min(1.0, confidence)),
        error="" if ok else str(raw),
    )


def build_rule_pack_task(*, table_fqn: str, profile_summary: str, provider: str = "databricks") -> AITaskSpec:
    return AITaskSpec(
        task_name="propose_rule_pack",
        provider=provider,
        system="You are an expert data quality architect. Produce reusable rule packs, not one-off checks.",
        prompt=(
            "Return JSON with keys rule_pack_name, summary, confidence_score, templates. "
            "Each template should include name, rule_type, description, parameters, and applicability.\n\n"
            f"TABLE: {table_fqn}\nPROFILE:\n{profile_summary}"
        ),
        expected_schema={"rule_pack_name": "str", "templates": "list"},
    )


def build_incident_summary_task(*, incident_rows: list[dict[str, Any]], provider: str = "databricks") -> AITaskSpec:
    return AITaskSpec(
        task_name="summarize_incident_cluster",
        provider=provider,
        system="You summarize data quality incidents for operators. Be concise and action-oriented.",
        prompt=(
            "Return JSON with keys summary, severity, likely_root_cause, next_actions, confidence_score.\n\n"
            f"INCIDENTS:\n{json.dumps(incident_rows[:20], default=str, indent=2)}"
        ),
        expected_schema={"summary": "str", "next_actions": "list"},
    )




def build_threshold_tuning_task(*, table_fqn: str, rule_name: str, metrics_summary: str, provider: str = "databricks") -> AITaskSpec:
    return AITaskSpec(
        task_name="recommend_threshold_tuning",
        provider=provider,
        system="You recommend threshold changes for enterprise data quality rules. Be conservative and evidence-based.",
        prompt=(
            "Return JSON with keys summary, proposed_thresholds, rationale, confidence_score.\n\n"
            f"TABLE: {table_fqn}\nRULE: {rule_name}\nMETRICS:\n{metrics_summary}"
        ),
        expected_schema={"proposed_thresholds": "dict", "rationale": "str"},
    )


def build_mapping_suggestion_task(*, table_fqn: str, columns: list[str], candidate_templates: list[str], provider: str = "databricks") -> AITaskSpec:
    return AITaskSpec(
        task_name="suggest_rule_mappings",
        provider=provider,
        system="Map reusable templates to dataset columns and return structured recommendations only.",
        prompt=(
            "Return JSON with keys summary, mappings, confidence_score. Each mapping should include template_name, target_columns, and notes.\n\n"
            f"TABLE: {table_fqn}\nCOLUMNS: {columns}\nCANDIDATE_TEMPLATES: {candidate_templates}"
        ),
        expected_schema={"mappings": "list"},
    )


def build_remediation_task(*, incident_summary: str, evidence_rows: list[dict[str, Any]], provider: str = "databricks") -> AITaskSpec:
    return AITaskSpec(
        task_name="draft_remediation",
        provider=provider,
        system="You draft concise remediation steps for data quality incidents. Focus on safe next actions.",
        prompt=(
            "Return JSON with keys remediation_plan, likely_root_cause, owner_hint, confidence_score.\n\n"
            f"INCIDENT_SUMMARY: {incident_summary}\nEVIDENCE: {json.dumps(evidence_rows[:10], default=str)}"
        ),
        expected_schema={"remediation_plan": "list", "likely_root_cause": "str"},
    )


def build_table_description_review_task(*, table_fqn: str, profile_summary: str, draft_description: str, provider: str = "databricks") -> AITaskSpec:
    return AITaskSpec(
        task_name="review_table_description",
        provider=provider,
        system="Review and improve draft table descriptions for rule-generation quality.",
        prompt=(
            "Return JSON with keys refined_description, gaps, suggested_columns, confidence_score.\n\n"
            f"TABLE: {table_fqn}\nPROFILE: {profile_summary}\nDRAFT_DESCRIPTION: {draft_description}"
        ),
        expected_schema={"refined_description": "str", "gaps": "list"},
    )


__all__ = [
    "AITaskSpec",
    "AITaskResult",
    "run_ai_task",
    "build_rule_pack_task",
    "build_incident_summary_task",
    "build_threshold_tuning_task",
    "build_mapping_suggestion_task",
    "build_remediation_task",
    "build_table_description_review_task",
]
