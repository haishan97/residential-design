from __future__ import annotations

from .clarification import select_questions
from datetime import datetime, UTC

from .models import Assumption, DraftResponse, IntentResult, ProjectSpec
from .providers import IntentProvider, current_provider_usage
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
        project_context=intent.project_context,
        object_intents=intent.object_intents,
        explicit_preferences=intent.explicit_preferences,
        provenance=intent.provenance,
        assumptions=[
            Assumption(field_path=path, value=value, reason=reason)
            for path, value, reason in DEFAULT_ASSUMPTIONS
        ],
    )


async def create_draft(
    text: str,
    provider: IntentProvider,
    *,
    provider_source: str,
    model: str,
) -> DraftResponse:
    intent = await provider.extract(text)
    spec = build_spec(text, intent)
    questions = select_questions(spec, limit=3)
    validation = validate_spec(spec)
    actual_source, actual_model = current_provider_usage(provider_source, model)
    return DraftResponse(
        spec=spec,
        questions=questions,
        validation=validation,
        provider_source=actual_source or provider_source,
        model=actual_model or model,
    )


def update_spec(current: DraftResponse, text: str, intent: IntentResult, *, provider_source: str, model: str) -> DraftResponse:
    spec = current.spec.model_copy(deep=True)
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
    validation = validate_spec(spec)
    return DraftResponse(
        spec=spec,
        questions=questions,
        validation=validation,
        provider_source=provider_source,
        model=model,
    )
