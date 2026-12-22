from __future__ import annotations

import re

from .clarification import select_questions
from datetime import datetime, UTC

from .guard import guard_intent, merge_guard_validation
from .models import Assumption, DraftResponse, IntentResult, ProjectSpec
from .agents import SemanticAgent, current_agent_usage
from .rules import validate_spec


DEFAULT_ASSUMPTIONS = (
    ("/defaults/door_height_mm", 2100, "住宅项目初始默认值，可随时覆盖"),
    ("/defaults/window_sill_height_mm", 900, "住宅项目初始默认值，可随时覆盖"),
    ("/defaults/socket_height_mm", 300, "住宅项目初始默认值，可随时覆盖"),
    ("/defaults/switch_height_mm", 1350, "住宅项目初始默认值，可随时覆盖"),
)

# Bound the appended source_text: every chat message would otherwise grow the
# per-version stored payload quadratically. Full text stays in project_messages.
MAX_SOURCE_TEXT_CHARS = 8000


def build_spec(text: str, intent: IntentResult) -> ProjectSpec:
    return ProjectSpec(
        source_text=text,
        name=_display_name(text),
        project_context=intent.project_context,
        object_intents=intent.object_intents,
        explicit_preferences=intent.explicit_preferences,
        provenance=intent.provenance,
        assumptions=[
            Assumption(field_path=path, value=value, reason=reason)
            for path, value, reason in DEFAULT_ASSUMPTIONS
        ],
    )


def _display_name(text: str) -> str | None:
    first = re.split(r"[，,。；;\n]", text.strip(), maxsplit=1)[0].strip()
    return first[:40] or None


async def create_draft(
    text: str,
    agent: SemanticAgent,
    *,
    agent_source: str,
    agent_model: str,
) -> DraftResponse:
    intent = await agent.extract(text)
    guard = guard_intent(intent, text=text)
    spec = build_spec(text, guard.intent)
    questions = select_questions(spec, limit=3)
    validation = merge_guard_validation(validate_spec(spec), guard)
    actual_source, actual_model = current_agent_usage(agent_source, agent_model)
    return DraftResponse(
        spec=spec,
        questions=questions,
        validation=validation,
        provider_source=actual_source or agent_source,
        model=actual_model or agent_model,
    )


def _has_effective_intent(intent: IntentResult) -> bool:
    context = intent.project_context.model_dump()
    if any(value is not None and value != [] for value in context.values()):
        return True
    return any(
        item.parameters.get("action") in {"add", "move", "remove"}
        for item in intent.object_intents
    )


def update_spec(
    current: DraftResponse,
    text: str,
    intent: IntentResult,
    *,
    agent_source: str,
    agent_model: str,
) -> DraftResponse:
    spec = current.spec.model_copy(deep=True)
    guard = guard_intent(intent, current.spec, text=text)
    intent = guard.intent
    if guard.rejected and not _has_effective_intent(intent):
        # A rejected-only turn must not create a new spec version. Keep the
        # previous geometry and expose the guard findings for the UI/assistant.
        validation = merge_guard_validation(validate_spec(spec), guard)
        return DraftResponse(
            spec=spec,
            questions=select_questions(spec, limit=3),
            validation=validation,
            provider_source=agent_source,
            model=agent_model,
        )
    current_context = spec.project_context.model_dump()
    new_context = intent.project_context.model_dump()
    for key, value in new_context.items():
        if value is not None and value != []:
            current_context[key] = value
    spec.project_context = type(spec.project_context).model_validate(current_context)
    known_objects = {item.model_dump_json() for item in spec.object_intents}
    spec.object_intents.extend(
        item
        for item in intent.object_intents
        if item.parameters.get("action") in {"move", "add"}
        or item.model_dump_json() not in known_objects
    )
    spec.explicit_preferences = list(dict.fromkeys([*spec.explicit_preferences, *intent.explicit_preferences]))
    spec.provenance.extend(intent.provenance)
    merged_source = f"{spec.source_text}\n{text}" if spec.source_text else text
    spec.source_text = merged_source[-MAX_SOURCE_TEXT_CHARS:]
    spec.parent_version = spec.spec_version
    spec.spec_version += 1
    spec.change_reason = "chat_update"
    spec.created_at = datetime.now(UTC)
    questions = select_questions(spec, limit=3)
    validation = merge_guard_validation(validate_spec(spec), guard)
    return DraftResponse(
        spec=spec,
        questions=questions,
        validation=validation,
        provider_source=agent_source,
        model=agent_model,
    )
