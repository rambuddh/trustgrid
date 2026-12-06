from __future__ import annotations

from unittest.mock import patch

from trustgrid.services.lineage_plan_service import generate_lineage_qa_plan


def test_empty_target_returns_empty_plan():
    plan = generate_lineage_qa_plan("", token="t")
    assert plan["target_table"] == ""
    assert plan["recommended_checks"] == []
    assert plan["upstream_tables"] == []


def test_plan_with_no_upstream_still_covers_target():
    with patch("trustgrid.services.rca_service._get_upstream_tables", return_value=[]):
        plan = generate_lineage_qa_plan("cat.sch.gold_orders", token="t")
    assert plan["target_table"] == "cat.sch.gold_orders"
    assert plan["upstream_tables"] == []
    kinds = {c["kind"] for c in plan["recommended_checks"]}
    assert "freshness" in kinds
    assert "business_threshold" in kinds


def test_plan_with_upstream_generates_cross_table_checks():
    lineage_map = {
        "cat.sch.gold_orders": ["cat.sch.silver_orders"],
        "cat.sch.silver_orders": ["cat.sch.bronze_orders"],
        "cat.sch.bronze_orders": [],
    }

    def fake_upstream(fqn, token, warehouse_id):
        return lineage_map.get(fqn, [])

    fk_rows = [{
        "parent_fqn": "cat.sch.silver_orders",
        "child_fqn": "cat.sch.gold_orders",
        "child_column": "order_id",
    }]

    with patch("trustgrid.services.rca_service._get_upstream_tables", side_effect=fake_upstream), \
         patch("trustgrid.services.fk_lineage_service.discover_fk_candidates", return_value=fk_rows):
        plan = generate_lineage_qa_plan("cat.sch.gold_orders", token="t", max_depth=3)

    assert plan["upstream_tables"] == ["cat.sch.silver_orders", "cat.sch.bronze_orders"]
    assert plan["layers"]["cat.sch.gold_orders"] == "gold"
    assert plan["layers"]["cat.sch.silver_orders"] == "silver"
    assert plan["layers"]["cat.sch.bronze_orders"] == "bronze"
    kinds = [c["kind"] for c in plan["recommended_checks"]]
    assert "referential_integrity" in kinds
    assert "aggregation_reconciliation" in kinds
    assert "temporal_ordering" in kinds
    assert any(c.get("parent_fqn") == "cat.sch.silver_orders" for c in plan["recommended_checks"])


def test_layer_inference_handles_common_naming():
    with patch("trustgrid.services.rca_service._get_upstream_tables", return_value=[]):
        plan = generate_lineage_qa_plan("c.s.fact_sales_mart", token="t")
    assert plan["layers"]["c.s.fact_sales_mart"] in ("gold", "silver")
