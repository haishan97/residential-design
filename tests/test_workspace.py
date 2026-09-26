from residential_design.clarification import select_questions
from residential_design.models import DraftResponse, IntentResult, MessageRole, ProjectMessage
from residential_design.preview import build_preview
from residential_design.rules import validate_spec
from residential_design.service import build_spec
from residential_design.store import SpecStore


def make_project(text: str, area: float) -> DraftResponse:
    intent = IntentResult()
    intent.project_context.area_min_m2 = area
    intent.project_context.area_max_m2 = area
    spec = build_spec(text, intent)
    return DraftResponse(
        spec=spec,
        questions=select_questions(spec),
        validation=validate_spec(spec),
        provider_source="mock",
        model="mock",
    )


def test_messages_and_memories_are_project_isolated(tmp_path):
    store = SpecStore(tmp_path / "workspace.db")
    store.initialize()
    project_a = store.save_initial(make_project("80 平方米", 80))
    project_b = store.save_initial(make_project("120 平方米", 120))

    store.add_message(ProjectMessage(
        project_id=project_a.spec.project_id,
        sequence=1,
        role=MessageRole.USER,
        content="项目 A 的私有需求",
        spec_version=1,
    ))
    store.add_message(ProjectMessage(
        project_id=project_b.spec.project_id,
        sequence=1,
        role=MessageRole.USER,
        content="项目 B 的私有需求",
        spec_version=1,
    ))

    assert [item.content for item in store.list_messages(project_a.spec.project_id)] == ["项目 A 的私有需求"]
    assert [item.content for item in store.list_messages(project_b.spec.project_id)] == ["项目 B 的私有需求"]
    memories_a = store.list_memories(project_a.spec.project_id)
    memories_b = store.list_memories(project_b.spec.project_id)
    assert any(item.semantic_key == "context.area" and item.value["max_m2"] == 80 for item in memories_a)
    assert any(item.semantic_key == "context.area" and item.value["max_m2"] == 120 for item in memories_b)


def test_preview_is_deterministic_and_contains_mep_systems():
    project = make_project("90 平方米", 90)
    preview = build_preview(project.spec)

    assert preview.width_mm == 10_000
    assert len(preview.construction.rooms) >= 5
    assert len({wall.id for wall in preview.construction.walls}) == len(preview.construction.walls)
    assert {point.system for point in preview.mep.points} >= {"cold_water", "hot_water", "drainage", "power", "weak_current", "gas"}
    assert any(route.slope == 0.035 for route in preview.mep.routes)
    assert preview.render.wall_height_mm == 2800
