"""User-managed declarative rules and hints.

Model connections are intentionally gone: the only semantic backend is the
external agent configured in ``.env``.  This store keeps only declarative
rules/hints, which are field/operator/value checks and never execute code.
Legacy ``models``/``active_model_id`` keys in an old user_config.json are
ignored on read and dropped on the next save.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .models import Finding, Outcome, ProjectSpec, Severity

DEFAULT_PATH = Path("data/runtime/user_config.json")
MAX_RULES = 200

RULE_FIELDS = {
    "area_min_m2": "最小面积",
    "area_max_m2": "最大面积",
    "floor_height_mm": "层高",
    "bathroom_count": "卫生间数量",
    "kitchen_type": "厨房形式",
    "building_condition": "房屋状态",
    "structure_type": "结构形式",
}
OPERATORS = ("<", "<=", ">", ">=", "==", "!=", "contains")


class CustomRuleInput(BaseModel):
    id: str | None = None
    kind: Literal["rule", "hint"] = "rule"
    title: str = Field(min_length=1, max_length=120)
    field: str = "floor_height_mm"
    operator: str = ">="
    value: str = ""
    severity: Literal["must", "warning", "suggestion"] = "warning"
    outcome: Literal["ask", "fail"] = "ask"
    message: str = Field(default="", max_length=600)
    enabled: bool = True


class UserConfigStore:
    def __init__(self, path: Path | str | None = None) -> None:
        configured = path or os.environ.get("DESIGN_USER_CONFIG_PATH") or DEFAULT_PATH
        self.path = Path(configured)
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"rules": []}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"rules": []}
        if not isinstance(payload, dict):
            return {"rules": []}
        rules = payload.get("rules")
        return {"rules": rules if isinstance(rules, list) else []}

    def _save(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".part")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(self.path)

    def list_rules(self) -> list[dict[str, Any]]:
        return self._load()["rules"]

    def save_rule(self, data: CustomRuleInput) -> dict[str, Any]:
        payload = self._load()
        existing = next(
            (item for item in payload["rules"] if item.get("id") == data.id),
            None,
        )
        rule = {
            "id": data.id or f"rule_{uuid4().hex[:12]}",
            "kind": data.kind,
            "title": data.title.strip(),
            "field": data.field,
            "operator": data.operator,
            "value": data.value,
            "severity": data.severity,
            "outcome": data.outcome,
            "message": data.message.strip(),
            "enabled": data.enabled,
            "created_at": (existing or {}).get("created_at")
            or datetime.now(UTC).isoformat(),
        }
        if existing is None:
            if len(payload["rules"]) >= MAX_RULES:
                raise ValueError(f"规则/提示最多 {MAX_RULES} 条")
            payload["rules"].append(rule)
        else:
            payload["rules"] = [
                rule if item.get("id") == rule["id"] else item
                for item in payload["rules"]
            ]
        self._save(payload)
        return rule

    def delete_rule(self, rule_id: str) -> None:
        payload = self._load()
        payload["rules"] = [
            item for item in payload["rules"] if item.get("id") != rule_id
        ]
        self._save(payload)


_STORE = UserConfigStore()


def get_user_config() -> UserConfigStore:
    return _STORE


def _field_value(spec: ProjectSpec, field: str) -> Any:
    context = spec.project_context
    return getattr(context, field, None)


def _coerce_value(value: str) -> Any:
    text = str(value).strip()
    try:
        number = float(text)
        return int(number) if number.is_integer() else number
    except ValueError:
        return text


def _matches(actual: Any, operator: str, expected: Any) -> bool:
    if actual is None:
        return False
    if operator == "contains":
        return str(expected) in str(actual)
    try:
        left, right = float(actual), float(expected)
    except (TypeError, ValueError):
        left, right = str(actual), str(expected)
    return {
        "<": left < right,
        "<=": left <= right,
        ">": left > right,
        ">=": left >= right,
        "==": left == right,
        "!=": left != right,
    }.get(operator, False)


def evaluate_custom_rules(
    spec: ProjectSpec, store: UserConfigStore | None = None
) -> list[Finding]:
    findings: list[Finding] = []
    for rule in (store or get_user_config()).list_rules():
        if not rule.get("enabled", True):
            continue
        if rule.get("kind") == "hint":
            findings.append(
                Finding(
                    rule_id=f"USER.{rule['id']}",
                    outcome=Outcome.PASS,
                    severity=Severity.SUGGESTION,
                    message=rule.get("message") or rule.get("title") or "设计提示",
                )
            )
            continue
        actual = _field_value(spec, rule.get("field", ""))
        if not _matches(actual, rule.get("operator", ""), _coerce_value(rule.get("value", ""))):
            continue
        message = rule.get("message") or rule.get("title") or "自定义规则触发"
        message = (
            message.replace("{field}", rule.get("field", ""))
            .replace("{value}", str(rule.get("value", "")))
            .replace("{actual}", str(actual))
        )
        findings.append(
            Finding(
                rule_id=f"USER.{rule['id']}",
                outcome=Outcome(rule.get("outcome", "ask")),
                severity=Severity(rule.get("severity", "warning")),
                message=message,
                actual={"field": rule.get("field"), "value": actual},
                expected={"operator": rule.get("operator"), "value": rule.get("value")},
            )
        )
    return findings
