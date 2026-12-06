from trustgrid.domain.models import RecommendationModel
from trustgrid.services import recommendation_service as svc


class DummyFrame:
    empty = True

    def fillna(self, _):
        return self

    def to_dict(self, orient="records"):
        return []


def test_create_recommendation_uses_stable_key(monkeypatch):
    executed = []

    def fake_qry(*args, **kwargs):
        return DummyFrame()

    def fake_exec(sql, *args, **kwargs):
        executed.append(sql)
        return True

    monkeypatch.setattr(svc, "qry", fake_qry)
    monkeypatch.setattr(svc, "qry_exec", fake_exec)

    rec_id = svc.create_recommendation(
        RecommendationModel(
            recommendation_type="tune_threshold",
            entity_type="rule_instance",
            entity_key="inst-1",
            title="Raise freshness threshold",
            confidence_score=0.91,
            proposed_payload={"threshold": 2},
        ),
        token="tok",
        warehouse_id="wh",
    )
    assert rec_id
    assert any("CREATE TABLE IF NOT EXISTS" in sql for sql in executed)
    assert any("INSERT INTO" in sql for sql in executed)


def test_summarize_recommendation_queue_counts_priorities(monkeypatch):
    monkeypatch.setattr(
        svc,
        "list_recommendations",
        lambda *args, **kwargs: [
            {"priority": "critical"},
            {"priority": "high"},
            {"priority": "high"},
            {"priority": "low"},
        ],
    )
    summary = svc.summarize_recommendation_queue("tok")
    assert summary["open"] == 4
    assert summary["critical"] == 1
    assert summary["high"] == 2
    assert summary["low"] == 1
