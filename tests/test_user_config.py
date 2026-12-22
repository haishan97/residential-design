from __future__ import annotations

from residential_design.models import Outcome, ProjectContext, ProjectSpec
from residential_design.user_config import (
    CustomRuleInput,
    UserConfigStore,
    evaluate_custom_rules,
)


def test_legacy_model_profiles_are_ignored_and_dropped_on_save(tmp_path):
    path = tmp_path / "user_config.json"
    path.write_text(
        '{"active_model_id":"m1","models":[{"id":"m1","api_key":"legacy-secret"}],"rules":[]}',
        encoding="utf-8",
    )
    store = UserConfigStore(path)

    assert not hasattr(store, "list_models")
    assert store.list_rules() == []

    store.save_rule(CustomRuleInput(kind="hint", title="提示", message="复核现场尺寸"))
    payload = path.read_text(encoding="utf-8")
    assert "legacy-secret" not in payload
    assert "active_model_id" not in payload
    assert "models" not in payload


def test_declarative_rule_and_hint_are_evaluated(tmp_path):
    store = UserConfigStore(tmp_path / "user_config.json")
    store.save_rule(
        CustomRuleInput(
            kind="rule",
            title="层高检查",
            field="floor_height_mm",
            operator="<",
            value="2400",
            severity="warning",
            outcome="ask",
            message="层高 {actual}mm 低于 2400mm",
        )
    )
    store.save_rule(
        CustomRuleInput(
            kind="hint",
            title="老人房提示",
            message="老人房建议预留夜灯和扶手。",
        )
    )
    spec = ProjectSpec(
        source_text="test",
        project_context=ProjectContext(area_max_m2=90, floor_height_mm=2300),
    )

    findings = evaluate_custom_rules(spec, store)

    assert any(
        finding.rule_id.startswith("USER.") and finding.outcome == Outcome.ASK
        for finding in findings
    )
    assert any(
        finding.outcome == Outcome.PASS and "夜灯" in finding.message
        for finding in findings
    )
    assert any("2300mm" in finding.message for finding in findings)
