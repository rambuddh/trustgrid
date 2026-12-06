from __future__ import annotations

from trustgrid.services.rule_pack_service import RulePack, diff_packs


def _pack(version: int, templates):
    return {"pack_name": "core", "version": version, "templates": templates}


def test_identical_packs_have_zero_diff():
    a = _pack(1, [{"template_name": "t1", "severity": "warning"}])
    b = _pack(2, [{"template_name": "t1", "severity": "warning"}])
    diff = diff_packs(a, b)
    assert diff["is_identical"] is True
    assert diff["added"] == []
    assert diff["removed"] == []
    assert diff["changed"] == []


def test_diff_detects_added_removed_and_changed():
    a = _pack(1, [
        {"template_name": "t_keep", "severity": "warning"},
        {"template_name": "t_gone", "severity": "info"},
        {"template_name": "t_change", "severity": "info"},
    ])
    b = _pack(2, [
        {"template_name": "t_keep", "severity": "warning"},
        {"template_name": "t_new", "severity": "critical"},
        {"template_name": "t_change", "severity": "critical"},
    ])
    diff = diff_packs(a, b)
    assert diff["is_identical"] is False
    assert [t["template_name"] for t in diff["added"]] == ["t_new"]
    assert [t["template_name"] for t in diff["removed"]] == ["t_gone"]
    assert [c["template_name"] for c in diff["changed"]] == ["t_change"]
    assert diff["changed"][0]["from"]["severity"] == "info"
    assert diff["changed"][0]["to"]["severity"] == "critical"


def test_rule_pack_dataclass_defaults():
    p = RulePack(pack_name="freshness")
    assert p.pack_id            # auto-uuid
    assert p.created_at         # auto timestamp
    assert p.version == 1
    assert p.templates == []
    assert p.is_active is True


def test_diff_preserves_pack_name_and_versions():
    a = _pack(3, [])
    b = _pack(7, [{"template_name": "x"}])
    diff = diff_packs(a, b)
    assert diff["pack_name"] == "core"
    assert diff["from_version"] == 3
    assert diff["to_version"] == 7
