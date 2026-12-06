from pathlib import Path

from trustgrid.services import rule_studio_service as rss
from trustgrid.services.platform_summary_service import get_rule_studio_snapshot


def test_list_rule_pack_recommendations_scopes_to_selected_table(monkeypatch):
    monkeypatch.setattr(rss, "list_recommendations", lambda *a, **k: [{"recommendation_id":"rec-1","recommendation_type":"promote_rule_pack","entity_key":"main.gold.customers","title":"Unique customer id","priority":"high","confidence_score":0.92,"summary":"Ensure customer_id is unique.","source":"rule_studio_ai","proposed_payload":{"table_fqn":"main.gold.customers","pack_name":"Customer pack","template_name":"Unique customer id","rule_type":"uniqueness","column_name":"customer_id","layer":"gold","applicability":{"domain":"customer"},"parameters":{"column":"customer_id"}}},{"recommendation_id":"rec-2","recommendation_type":"promote_rule_pack","entity_key":"main.gold.orders","title":"Order id present","priority":"medium","confidence_score":0.5,"summary":"Ensure order_id is not null.","source":"rule_studio_ai","proposed_payload":{"table_fqn":"main.gold.orders","template_name":"Order id present"}}])
    rows = rss.list_rule_pack_recommendations(token="tok", warehouse_id="wh", table_fqn="main.gold.customers")
    assert len(rows) == 1
    assert rows[0]["recommendation_id"] == "rec-1"
    assert rows[0]["pack_name"] == "Customer pack"
    assert rows[0]["column_name"] == "customer_id"


def test_promote_rule_pack_recommendations_by_id_only_promotes_selected(monkeypatch):
    monkeypatch.setattr(rss, "list_recommendations", lambda *a, **k: [{"recommendation_id":"rec-1","recommendation_type":"promote_rule_pack","entity_key":"main.gold.customers","title":"Unique customer id","summary":"Promote unique rule","confidence_score":0.9,"proposed_payload":{"table_fqn":"main.gold.customers","template_name":"Unique customer id","rule_type":"uniqueness","description":"Ensure customer_id is unique.","parameters":{"column":"customer_id"},"column_name":"customer_id","layer":"gold","applicability":{"domain":"customer"}}},{"recommendation_id":"rec-2","recommendation_type":"promote_rule_pack","entity_key":"main.gold.customers","title":"Email present","summary":"Promote null check","confidence_score":0.7,"proposed_payload":{"table_fqn":"main.gold.customers","template_name":"Email present","rule_type":"null_check"}}])
    template_names=[]; instance_tables=[]; transitions=[]
    monkeypatch.setattr(rss, "upsert_rule_template", lambda **kw: template_names.append(kw["name"]) or f"tpl-{len(template_names)}")
    monkeypatch.setattr(rss, "upsert_rule_instance", lambda **kw: instance_tables.append(kw["table_fqn"]) or f"inst-{len(instance_tables)}")
    monkeypatch.setattr(rss, "transition_recommendation_status", lambda recommendation_id, new_status, **kw: transitions.append((recommendation_id, new_status)) or (True, "ok"))
    promoted = rss.promote_rule_pack_recommendations_by_id(["rec-2"], token="tok", warehouse_id="wh")
    assert promoted == [{"recommendation_id":"rec-2","template_id":"tpl-1","instance_id":"inst-1","title":"Email present"}]
    assert template_names == ["Email present"]
    assert instance_tables == ["main.gold.customers"]
    assert transitions == [("rec-2", "approved")]


def test_rule_studio_snapshot_scopes_queue_to_selected_table(monkeypatch):
    monkeypatch.setattr("trustgrid.services.platform_summary_service._safe_qry", lambda *a, **k: None)
    monkeypatch.setattr("trustgrid.services.platform_summary_service.list_recommendations", lambda *a, **k: [{"recommendation_id":"rec-1","entity_key":"main.gold.customers","priority":"high"},{"recommendation_id":"rec-2","entity_key":"main.gold.orders","priority":"low"}])
    snap = get_rule_studio_snapshot("tok", "wh", table_fqn="main.gold.customers")
    assert snap["queue"]["open"] == 1
    assert snap["queue"]["high"] == 1
    assert len(snap["recommendations"]) == 1
    assert snap["recommendations"][0]["recommendation_id"] == "rec-1"


def test_rule_studio_page_and_callback_support_reviewable_selected_promotion_flow():
    page_text = Path("trustgrid/pages/rule_studio.py").read_text()
    callback_text = Path("trustgrid/callbacks/platform_surfaces.py").read_text()
    assert "Promote selected recommendations" in page_text
    assert "row_selectable='multi'" in page_text
    assert "id='rule-studio-rec-detail'" in page_text
    assert "State('rule-studio-rec-grid', 'selected_rows')" in callback_text
    assert "promote_rule_pack_recommendations_by_id" in callback_text
    assert "Select one or more recommendations in the promotion queue before promoting them." in callback_text
    assert "Output('rule-studio-table-context', 'children')" in callback_text
    assert "Output('rule-studio-layer-badge-wrap', 'children')" in callback_text
    assert "Output('rule-studio-schema-summary', 'children')" in callback_text
