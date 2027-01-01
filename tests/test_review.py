"""Design review: knowledge base, simulations, detectors, coupling with the runtime."""
from __future__ import annotations

import math

import pytest

from residential_design.agent.memory import TurnRecord
from residential_design.agent.ops import parse_plan
from residential_design.agent.policy import AgentPolicy
from residential_design.agent.runtime import AgentRuntime, Trace
from residential_design.agent.tools import ToolContext, ToolRegistry
from residential_design.agents import MockSemanticAgent, SemanticAgent
from residential_design.models import (
    IntentResult,
    MessageTask,
    Point2D,
    PreviewLine,
    ProcessStage,
    ProjectContext,
    ProjectPreview,
    ProjectSpec,
    RenderAsset,
)
from residential_design.preview import build_preview
from residential_design.review import ReviewFinding, ReviewReport, ReviewThresholds, advisory_for, diff_reviews, load_pitfalls, review_design
from residential_design.review import knowledge
from residential_design.review.detectors import DETECTORS
from residential_design.review.knowledge import CATEGORY_ADVISORY, KEYWORD_ADVISORY, ROOM_ADVISORY, _LABEL_ADVISORY
from residential_design.review.simulation import JetUnit, PlanGrid, jet_speed_at, lighting_grid, robot_reachability
from residential_design.service import create_draft
from residential_design.store import SpecStore

BRIEF = (
    "三室两厅两卫，南向客厅带阳台，主卧带卫生间，厨房封闭，有一个小孩，喜欢暖色现代风格，"
    "客厅要放 65 寸电视、三人沙发和 1.8 米餐桌，主卧放 1.8 米双人床和衣柜。"
)


async def preview_from_brief() -> ProjectPreview:
    draft = await create_draft(BRIEF, MockSemanticAgent(), agent_source="mock", agent_model="mock")
    return build_preview(draft.spec)


def by_category(preview: ProjectPreview, category: str) -> RenderAsset:
    return next(item for item in preview.render.assets if item.category == category and item.movable)


def place(asset: RenderAsset, x_mm: int, y_mm: int) -> RenderAsset:
    asset.position = Point2D(x_mm=x_mm, y_mm=y_mm)
    return asset


def ids(report: ReviewReport, pitfall: str | None = None) -> list[str]:
    return [item.pitfall_id for item in report.findings if pitfall is None or item.pitfall_id == pitfall]


# --------------------------------------------------------------------------- knowledge base


def test_knowledge_base_matches_detector_registry():
    pitfalls = load_pitfalls()
    assert len(pitfalls) >= 80 and len({item.id for item in pitfalls}) == len(pitfalls)
    detectable = {item.detect for item in pitfalls if item.detect}
    assert detectable == set(DETECTORS), detectable ^ set(DETECTORS)
    for item in pitfalls:
        assert item.fix and item.verify and item.source, item.id
        assert item.severity in {"fail", "warning", "suggestion"}
    for table in (CATEGORY_ADVISORY, ROOM_ADVISORY, KEYWORD_ADVISORY, _LABEL_ADVISORY):
        for referenced in table.values():
            for pitfall_id in referenced:
                entry = knowledge.pitfall(pitfall_id)
                assert entry is not None, pitfall_id
                # Advisory tables only point at entries the detectors cannot see.
                assert entry.detect is None, pitfall_id


def test_advisory_for_ranks_topic_then_room_then_category():
    vacuum = advisory_for("家里想放个扫地机器人", limit=3)
    assert [item.category for item in vacuum] == ["清洁机器人"] * 3
    ac = advisory_for("", categories=["ac"], limit=4)
    assert {item.id for item in ac} >= {"HVAC.CEILING.CLEAR", "HVAC.DRAIN"}
    bathroom = advisory_for("卫生间", rooms=["bathroom"], limit=4)
    assert "BATH.LOOP.TEST" in {item.id for item in bathroom}
    assert advisory_for("无关的话题") == []


# --------------------------------------------------------------------------- simulations


def test_lighting_grid_decays_from_the_fixture_and_reports_dark_rooms():
    from residential_design.models import RenderLightFixture

    bounds = (0.0, 0.0, 4000.0, 4000.0)
    fixture = RenderLightFixture(id="f", label="筒灯", position=Point2D(x_mm=2000, y_mm=2000), elevation_mm=2650, power_w=9)
    grid, summary = lighting_grid(bounds, [fixture], target_lx=100)
    assert grid.nx == 40 and grid.ny == 40 and grid.unit == "lx"
    assert grid.value_at(2000, 2000) > grid.value_at(200, 200) > 0
    assert summary["interior_mean_lx"] > 0 and summary["fixture_count"] == 1
    assert "非专业照明计算" in grid.model
    dark, dark_summary = lighting_grid(bounds, [], target_lx=100)
    assert max(max(row) for row in dark.values) == 0 and dark_summary["coverage_pct"] == 0.0


def test_jet_lands_in_front_of_the_unit_and_never_behind_it():
    unit = JetUnit(
        x_mm=1000, y_mm=1000, dir_x=1.0, dir_y=0.0, z0_mm=2250, u0=4.5, area_m2=0.08,
        tilt_deg=25.0, label="挂机", asset_id="ac", capacity_w=3500, capacity_known=True,
    )
    landing = unit.landing_mm / 1000.0
    assert 4.0 < landing < 4.4  # (2.25 − 0.3) m / tan 25°
    assert jet_speed_at(unit, -0.5, 0.0, 1.0) == 0.0
    assert jet_speed_at(unit, 0.0, 0.0, 1.0) == 0.0
    # On the centreline the core still carries the outlet speed.
    centreline_z = unit.z0_mm / 1000.0 - 0.3 * math.tan(math.radians(unit.tilt_deg))
    core = jet_speed_at(unit, 0.3, 0.0, centreline_z)
    assert 4.0 <= core <= 4.5
    far = jet_speed_at(unit, 6.0, 0.0, 0.3)
    assert 0 < far < 1.5
    # The same distance off-axis is slower than on the centreline.
    assert jet_speed_at(unit, 3.0, 0.0, 1.0) > jet_speed_at(unit, 3.0, 1.0, 1.0)


async def test_robot_reachability_exposes_rooms_without_a_door():
    plan = PlanGrid(await preview_from_brief())
    report = robot_reachability(plan)
    reached = {room.room_name: room.reached_pct for room in report.rooms}
    assert reached["客餐厅"] == 100.0 and reached["厨房"] == 100.0
    assert reached["主卧"] == 0.0 and reached["次卧"] == 0.0  # the generated plan has no bedroom doors
    assert {pocket.room_name for pocket in report.pockets} >= {"主卧", "次卧"}
    assert report.coverage_pct < 100 and report.dock is not None
    # The dock cell is reachable by construction; the corner of the exterior wall is not.
    assert report.grid.value_at(report.dock.x_mm, report.dock.y_mm) == 1
    assert report.grid.value_at(25, 25) == -1
    bedroom = next(room for room in report.rooms if room.room_name == "主卧")
    assert bedroom.passage_mm == 0


async def test_utilities_estimate_is_plausible_and_lists_its_assumptions():
    utilities = review_design(await preview_from_brief()).utilities
    assert 100 < utilities["ac_kwh_year"] < 3000  # 1.5 匹 in a southern climate
    assert 50 < utilities["lighting_kwh_year"] < 400
    assert 50 < utilities["water_m3_year"] < 120
    assert utilities["electricity_yuan_month"] < 1000
    assert len(utilities["assumptions"]) >= 5


# --------------------------------------------------------------------------- detectors on real engine output


async def test_review_of_the_mock_plan_reports_measured_problems_with_fixes():
    report = review_design(await preview_from_brief())
    assert sum(report.counts.values()) == len(report.findings) == len({item.key() for item in report.findings})
    assert report.counts["fail"] >= 1 and report.elapsed_ms < 5000
    found = set(ids(report))
    assert {"LAYOUT.WALKWAY.MIN", "HVAC.CAPACITY.UNDER", "HVAC.DIRECT.BLOW", "MEP.SOCKET.MISSING"} <= found
    # The engine's own layout is clean where the engine guarantees it.
    assert not {"LAYOUT.WALL.OVERLAP", "LAYOUT.DOOR.SWING", "LAYOUT.SOFA.COFFEE"} & found
    under = next(item for item in report.findings if item.pitfall_id == "HVAC.CAPACITY.UNDER")
    assert under.actual["w_per_m2"] < 150 and "4455" in under.message and under.severity == "fail"
    assert under.fix and under.verify and under.source
    assert "直吹" in next(item for item in report.findings if item.pitfall_id == "HVAC.DIRECT.BLOW").message
    rooms = {room.room_name: room for room in report.rooms}
    assert rooms["客餐厅"].walkway_mm >= 800 and rooms["主卧"].walkway_mm == 0
    assert rooms["主卧"].lighting["interior_mean_lx"] < 75 and rooms["客餐厅"].airflow["unit_count"] == 1
    assert set(report.grids) >= {"robot", "lighting:room_living", "airflow:room_living"}


async def test_furniture_in_a_door_arc_is_a_fail_with_the_piece_named():
    preview = await preview_from_brief()
    sofa = by_category(preview, "sofa")
    kitchen_door = next(o for o in preview.construction.openings if o.kind == "door" and "kitchen" in o.id)
    place(sofa, kitchen_door.position.x_mm - 450, kitchen_door.position.y_mm)
    report = review_design(preview)
    swing = next(item for item in report.findings if item.pitfall_id == "LAYOUT.DOOR.SWING")
    assert swing.severity == "fail" and sofa.id in swing.object_ids and kitchen_door.id in swing.object_ids
    assert "门只能开一半" in swing.message and (swing.focus_x_mm, swing.focus_y_mm) == (sofa.position.x_mm, sofa.position.y_mm)


async def test_furniture_inside_a_wall_is_a_fail_even_when_no_tool_placed_it():
    preview = await preview_from_brief()
    sofa = by_category(preview, "sofa")
    place(sofa, 3000, 60)  # the back 520 mm of the sofa sit in the exterior wall band
    report = review_design(preview)
    inside = next(item for item in report.findings if item.pitfall_id == "LAYOUT.WALL.OVERLAP")
    assert inside.severity == "fail" and sofa.id in inside.object_ids
    assert inside.actual["overlap_m2"] == pytest.approx(0.58, abs=0.02)  # 240 mm wall × 2400 mm sofa


async def test_tall_cabinet_in_front_of_a_bed_fails_door_clearance():
    preview = await preview_from_brief()
    bed = by_category(preview, "bed")
    counter = by_category(preview, "cabinet")
    wardrobe = counter.model_copy(
        update={"id": "wardrobe_test", "label": "衣柜", "height_mm": 2000, "width_mm": 1800, "depth_mm": 600, "rotation_deg": 0}
    )
    place(wardrobe, bed.position.x_mm, bed.position.y_mm + 1100 + 300 + 300)  # 325 mm in front of the bed foot
    preview.render.assets.append(wardrobe)
    report = review_design(preview)
    blocked = [item for item in report.findings if item.pitfall_id == "CABINET.DOOR.CLEAR" and "wardrobe_test" in item.object_ids]
    assert blocked and blocked[0].severity == "fail" and blocked[0].actual["front_mm"] < 600


async def test_fridge_jammed_into_a_corner_fails_on_heat_clearance_with_real_gaps():
    preview = await preview_from_brief()
    counter = by_category(preview, "cabinet")
    fridge = counter.model_copy(update={"id": "fridge_test", "label": "零嵌冰箱", "height_mm": 1900, "width_mm": 900, "depth_mm": 700})
    fridge.rotation_deg = 0
    # Width runs along x, depth along y.  The wall face of the 240 mm exterior
    # wall is at 120 mm: leave 20 mm on the west side and 10 mm at the back.
    place(fridge, 120 + 450 + 20, 120 + 350 + 10)
    preview.render.assets.append(fridge)
    report = review_design(preview)
    gap = next(item for item in report.findings if item.pitfall_id == "APPLIANCE.FRIDGE.GAP")
    assert gap.severity == "fail" and fridge.id in gap.object_ids
    assert gap.actual["sides_mm"] == pytest.approx(20, abs=5) and gap.actual["back_mm"] == pytest.approx(10, abs=5)
    assert "散热空间不足" in gap.message and not ids(report, "LAYOUT.WALL.OVERLAP")


async def test_socket_buried_behind_a_cabinet_is_a_fail():
    preview = await preview_from_brief()
    socket = next(p for p in preview.mep.points if p.point_kind == "socket")
    counter = by_category(preview, "cabinet")
    place(counter, socket.position.x_mm, socket.position.y_mm)
    report = review_design(preview)
    covered = next(item for item in report.findings if item.pitfall_id == "CABINET.SOCKET.COVERED")
    assert covered.severity == "fail" and socket.id in covered.object_ids and counter.id in covered.object_ids
    assert "插线板" in covered.message


async def test_blocking_a_doorway_cuts_the_room_off_for_people_and_robots():
    preview = await preview_from_brief()
    sofa = by_category(preview, "sofa")
    kitchen_door = next(o for o in preview.construction.openings if o.kind == "door" and "kitchen" in o.id)
    sofa.rotation_deg = 90  # 920 wide × 2400 deep: fills the 800 mm opening
    place(sofa, kitchen_door.position.x_mm, kitchen_door.position.y_mm)
    report = review_design(preview)
    rooms = {room.room_name: room for room in report.rooms}
    assert rooms["厨房"].walkway_mm == 0
    assert ids(report, "ROBOT.PASSAGE") and ids(report, "ROBOT.REACH")
    assert rooms["厨房"].robot["reached_pct"] == 0.0


async def test_capacity_follows_the_labelled_horsepower():
    preview = await preview_from_brief()
    ac = by_category(preview, "ac")
    ac.label = "立式柜机空调 · 3 匹"
    report = review_design(preview)
    assert not ids(report, "HVAC.CAPACITY.UNDER")
    assert not ids(report, "HVAC.CAPACITY.OVER")  # 7200 W over 30 m² is 240 W/㎡: inside the band


async def test_dark_room_and_missing_sockets_are_warnings_with_targets():
    report = review_design(await preview_from_brief())
    light = next(item for item in report.findings if item.pitfall_id == "LIGHT.LEVEL" and item.room_name == "主卧")
    assert light.severity == "warning" and light.expected["target_lx"] == 75 and light.actual["mean_lx"] < 75
    sockets = {item.room_name: item for item in report.findings if item.pitfall_id == "MEP.SOCKET.MISSING"}
    assert sockets["厨房"].actual["count"] == 1 and sockets["厨房"].expected["min_count"] == 4
    assert "台面" in sockets["厨房"].message


def test_thresholds_are_overridable_and_serialise():
    thresholds = ReviewThresholds(walkway_min_mm=700, light_targets={"living_room": 200})
    assert ReviewThresholds.model_validate(thresholds.model_dump()) == thresholds
    with pytest.raises(ValueError):
        ReviewThresholds(walkway_min_mm=100)  # below the floor


def test_diff_reviews_classifies_resolved_introduced_and_persistent():
    def finding(pitfall_id: str, room: str, severity: str = "warning") -> ReviewFinding:
        return ReviewFinding(pitfall_id=pitfall_id, detector="x", severity=severity, message="m", room_id=room)

    thresholds = ReviewThresholds()
    before = ReviewReport(findings=[finding("A", "r1"), finding("B", "r1", "fail"), finding("C", "r2")], rooms=[], counts={}, thresholds=thresholds)
    after = ReviewReport(findings=[finding("A", "r1"), finding("B", "r1", "warning"), finding("D", "r3", "fail")], rooms=[], counts={}, thresholds=thresholds)
    diff = diff_reviews(before, after)
    assert [item.pitfall_id for item in diff.resolved] == ["C"]
    assert [item.pitfall_id for item in diff.introduced] == ["D"]
    assert {item.pitfall_id for item in diff.persistent} == {"A", "B"}
    assert diff.summary == "解决 1 / 新增 1 / 仍存在 2"
    assert [item.pitfall_id for item in diff.introduced_blocking()] == ["D"]


# --------------------------------------------------------------------------- tool layer honours walls


async def test_tools_refuse_to_put_furniture_inside_a_wall():
    preview = await preview_from_brief()
    sofa, coffee = by_category(preview, "sofa"), by_category(preview, "table")
    walls = [*preview.construction.walls]
    walls.append(
        PreviewLine(id="test_pier", start=Point2D(x_mm=1100, y_mm=3900), end=Point2D(x_mm=1100, y_mm=4100), kind="partition", width_mm=200)
    )
    ctx = ToolContext(
        project_id="review-test",
        spec=ProjectSpec(source_text="x", project_context=ProjectContext()),
        assets=preview.render.assets,
        rooms=preview.render.rooms,
        openings=preview.construction.openings,
        width_mm=preview.width_mm,
        height_mm=preview.height_mm,
        policy=AgentPolicy(),
        walls=walls,
    )
    registry = ToolRegistry()

    def run_ops(*raw: dict) -> list:
        # Same path as the runtime: the kernel's JSON goes through parse_plan first.
        ops, errors = parse_plan({"ops": list(raw)})
        assert not errors
        return registry.run(ops, ctx)

    # Room boundaries sit on wall centrelines: "against the wall" must stop
    # at the wall face, not 20 mm inside the 240 mm exterior wall.
    flush, = run_ops({"kind": "move_asset", "asset_id": sofa.id, "to_x_mm": 3000, "to_y_mm": 0})
    assert flush.status == "applied"
    assert flush.after["y_mm"] - sofa.depth_mm // 2 >= 120
    spin, = run_ops({"kind": "rotate_asset", "asset_id": sofa.id, "rotation_deg": 90})
    assert spin.status == "rejected" and "墙体" in spin.reason
    pier, = run_ops({"kind": "move_asset", "asset_id": coffee.id, "to_x_mm": 1200, "to_y_mm": 4000})
    assert pier.status == "rejected" and "墙体" in pier.reason
    added, = run_ops({"kind": "add_asset", "category": "table_lamp", "x_mm": 1100, "y_mm": 4000})
    assert added.status == "rejected" and "墙体" in added.reason


async def test_a_small_piece_lands_nearby_when_its_requested_spot_is_taken():
    preview = await preview_from_brief()
    dining = [item for item in preview.render.assets if item.category == "table" and "dining" in item.catalog_id]
    assert dining, "the mock plan is expected to place a dining set"
    centre = dining[0].position
    ctx = ToolContext(
        project_id="review-test",
        spec=ProjectSpec(source_text="x", project_context=ProjectContext()),
        assets=preview.render.assets,
        rooms=preview.render.rooms,
        openings=preview.construction.openings,
        width_mm=preview.width_mm,
        height_mm=preview.height_mm,
        policy=AgentPolicy(add_nudge_limit_mm=600),
        walls=preview.construction.walls,
    )
    ops, errors = parse_plan({"ops": [{"kind": "add_asset", "category": "table_lamp", "x_mm": centre.x_mm - 750, "y_mm": centre.y_mm - 925}]})
    assert not errors

    placed, = ToolRegistry().run(ops, ctx)

    # The requested spot sits in the dining set's 380 mm chair zone; a lamp may
    # move further than a big piece would be allowed to.
    assert placed.status == "applied" and "就近调整" in placed.summary
    lamp = next(item for item in ctx.assets if item.category == "table_lamp")
    assert (lamp.position.x_mm, lamp.position.y_mm) != (centre.x_mm - 750, centre.y_mm - 925)
    assert next(
        item for item in ctx.spec.object_intents if item.category == "table_lamp"
    ).parameters["x_mm"] == lamp.position.x_mm


# --------------------------------------------------------------------------- coupling with the runtime


class ScriptedKernel(SemanticAgent):
    def __init__(self, plans: list[object], repairs: list[object] | None = None) -> None:
        self.plans = list(plans)
        self.repairs = list(repairs or [])
        self.repair_envelopes: list[dict] = []

    async def extract(self, text: str) -> IntentResult:
        return IntentResult()

    async def probe(self) -> str:
        return "ok"

    async def plan_operations(self, envelope: dict) -> dict:
        item = self.plans.pop(0)
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[return-value]

    async def repair_operations(self, envelope: dict) -> dict:
        self.repair_envelopes.append(envelope)
        item = self.repairs.pop(0) if self.repairs else {"ops": []}
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[return-value]

    async def compose_reply(self, user_text: str, context: dict) -> str:
        return "内核说明。"


async def make_project(tmp_path) -> tuple[SpecStore, object]:
    store = SpecStore(tmp_path / "review.db")
    store.initialize()
    draft = await create_draft("105 平方米住宅，其他尽量合理", MockSemanticAgent(), agent_source="mock", agent_model="mock")
    return store, store.save_initial(draft)


def preview_of(store: SpecStore, saved) -> ProjectPreview:
    preview = build_preview(saved.spec)
    for overlay in store.list_furniture_overlays(saved.spec.project_id):
        asset = next((item for item in preview.render.assets if item.id == overlay["asset_id"]), None)
        if asset and overlay["position_x_mm"] is not None:
            asset.position = Point2D(x_mm=int(overlay["position_x_mm"]), y_mm=int(overlay["position_y_mm"]))
    return preview


async def run(kernel: SemanticAgent, store: SpecStore, current, *, text: str, policy: AgentPolicy | None = None):
    policy = policy or AgentPolicy()
    task = store.create_message_task(MessageTask(project_id=current.spec.project_id, base_spec_version=current.spec.spec_version))
    outcome = await AgentRuntime(kernel, policy).run_turn(
        task_id=task.id,
        text=text,
        base_spec_version=current.spec.spec_version,
        current=current,
        preview=preview_of(store, current),
        store=store,
        build_preview=lambda saved: preview_of(store, saved),
        trace=Trace(store, project_id=current.spec.project_id, task_id=task.id),
        agent_source="mock",
        agent_model="mock",
    )
    latest = store.get_latest_message_task(current.spec.project_id)
    return outcome, store.list_process_events(current.spec.project_id, latest.id)


def in_front_of_the_entry(preview: ProjectPreview, sofa: RenderAsset) -> Point2D:
    """A free spot 800 mm inside the plan, right in the entry door's approach square."""
    entry = next(o for o in preview.construction.openings if o.kind == "door" and o.is_entry)
    host = next(w for w in preview.construction.walls if w.id == entry.host_wall_id)
    horizontal = abs(host.end.x_mm - host.start.x_mm) >= abs(host.end.y_mm - host.start.y_mm)
    if horizontal:
        sign = 1 if sofa.position.y_mm > entry.position.y_mm else -1
        return Point2D(x_mm=entry.position.x_mm, y_mm=entry.position.y_mm + 800 * sign)
    sign = 1 if sofa.position.x_mm > entry.position.x_mm else -1
    return Point2D(x_mm=entry.position.x_mm + 800 * sign, y_mm=entry.position.y_mm)


async def test_turn_that_breaks_something_gets_one_coupling_repair_round(tmp_path):
    store, current = await make_project(tmp_path)
    preview = preview_of(store, current)
    sofa = next(item for item in preview.render.assets if item.category == "sofa" and item.movable)
    target = in_front_of_the_entry(preview, sofa)
    home = {"kind": "move_asset", "asset_id": sofa.id, "to_x_mm": sofa.position.x_mm, "to_y_mm": sofa.position.y_mm}
    away = {"kind": "move_asset", "asset_id": sofa.id, "to_x_mm": target.x_mm, "to_y_mm": target.y_mm}
    kernel = ScriptedKernel(plans=[{"ops": [away]}], repairs=[{"ops": [home]}])

    outcome, events = await run(kernel, store, current, text="沙发挪到入户门口")

    assert outcome.kernel_calls == 2 and [r.status for r in outcome.results] == ["applied", "applied"]
    # The kernel was told exactly which problem its own move introduced.
    introduced = kernel.repair_envelopes[0]["introduced_issues"]
    swing = next(item for item in introduced if item["id"] == "LAYOUT.DOOR.SWING")
    assert sofa.id in swing["object_ids"] and swing["fix"]
    assert "task" in kernel.repair_envelopes[0]
    # After the repair the sofa is home again: nothing introduced, nothing left broken by this turn.
    assert outcome.review["introduced"] == [] and outcome.review["resolved"] == []
    checks = [event for event in events if event.stage == ProcessStage.COUPLING_CHECK]
    assert len(checks) == 2  # one before the repair, one after
    assert checks[0].metadata["regressions"] >= 1 and checks[1].metadata["regressions"] == 0
    assert "体检" in outcome.assistant_message.content
    record = TurnRecord.model_validate_json(store.list_agent_turns(current.spec.project_id, limit=1)[0])
    assert record.review == outcome.review


async def test_regression_without_a_fix_is_reported_honestly_and_never_hidden(tmp_path):
    store, current = await make_project(tmp_path)
    preview = preview_of(store, current)
    sofa = next(item for item in preview.render.assets if item.category == "sofa" and item.movable)
    target = in_front_of_the_entry(preview, sofa)
    kernel = ScriptedKernel(
        plans=[{"ops": [{"kind": "move_asset", "asset_id": sofa.id, "to_x_mm": target.x_mm, "to_y_mm": target.y_mm}]}]
    )

    outcome, events = await run(
        kernel, store, current, text="沙发挪到入户门口", policy=AgentPolicy(coupling_repair_rounds=0, max_repair_rounds=0)
    )

    assert outcome.kernel_calls == 1
    assert "LAYOUT.DOOR.SWING" in outcome.review["introduced"]
    title = knowledge.pitfall("LAYOUT.DOOR.SWING").title
    assert "⚠ 本次新增：" in outcome.assistant_message.content and title in outcome.assistant_message.content
    check = next(event for event in events if event.stage == ProcessStage.COUPLING_CHECK)
    assert check.metadata["regressions"] >= 1 and "新增" in check.detail


async def test_review_can_be_switched_off_by_policy(tmp_path):
    store, current = await make_project(tmp_path)
    kernel = ScriptedKernel(plans=[{"ops": []}])

    outcome, events = await run(kernel, store, current, text="随便聊聊", policy=AgentPolicy(review_enabled=False))

    assert not [event for event in events if event.stage in (ProcessStage.REVIEWING, ProcessStage.COUPLING_CHECK)]
    assert outcome.review == {"resolved": [], "introduced": [], "persistent_blocking": [], "advisory": []}
    assert "体检" not in outcome.assistant_message.content


async def test_a_crashing_review_never_fails_the_turn(tmp_path, monkeypatch):
    store, current = await make_project(tmp_path)

    def boom(*args, **kwargs):
        raise RuntimeError("grid exploded")

    monkeypatch.setattr("residential_design.agent.runtime.review_design", boom)
    kernel = ScriptedKernel(plans=[{"ops": []}])

    outcome, events = await run(kernel, store, current, text="随便聊聊")

    review_events = [event for event in events if event.stage == ProcessStage.REVIEWING]
    assert review_events and review_events[0].status == "failed" and "体检未能完成" in review_events[0].detail
    assert outcome.review["introduced"] == [] and outcome.saved.spec.spec_version == 1


# --------------------------------------------------------------------------- agent-authored modeling


async def test_model_asset_builds_a_washer_near_the_water_point_and_replays():
    preview = await preview_from_brief()
    water = next(p for p in preview.mep.points if p.point_kind in {"water_terminal", "drain_terminal", "floor_drain"})
    ctx = ToolContext(
        project_id="review-test",
        spec=ProjectSpec(source_text="x", project_context=ProjectContext()),
        assets=preview.render.assets,
        rooms=preview.render.rooms,
        openings=preview.construction.openings,
        width_mm=preview.width_mm,
        height_mm=preview.height_mm,
        policy=AgentPolicy(),
        walls=preview.construction.walls,
        mep_points=preview.mep.points,
    )
    ops, errors = parse_plan({"ops": [{"kind": "model_asset", "category": "appliance", "label": "滚筒洗衣机", "room_name": "厨房"}]})
    assert not errors
    result, = ToolRegistry().run(ops, ctx)
    assert result.status == "applied" and "自主建模" in result.summary
    assert result.after["modeling_steps"] == ["参数化几何", "贴图", "水管感知布置"]
    washer = next(item for item in ctx.assets if item.category == "appliance")
    distance = math.hypot(washer.position.x_mm - water.position.x_mm, washer.position.y_mm - water.position.y_mm)
    assert distance < 3000, "the washer should sit next to the plumbing point"
    assert washer.custom_params["agent_model"] == "washing_machine"
    # The intent replays: rebuilding from the spec keeps the same modeled asset.
    replayed = build_preview(ctx.spec)
    again = next(item for item in replayed.render.assets if item.category == "appliance")
    assert again.id == washer.id and (again.position.x_mm, again.position.y_mm) == (washer.position.x_mm, washer.position.y_mm)


async def test_model_asset_refuses_categories_the_catalog_serves():
    preview = await preview_from_brief()
    ctx = ToolContext(
        project_id="review-test",
        spec=ProjectSpec(source_text="x", project_context=ProjectContext()),
        assets=preview.render.assets,
        rooms=preview.render.rooms,
        openings=preview.construction.openings,
        width_mm=preview.width_mm,
        height_mm=preview.height_mm,
        policy=AgentPolicy(),
        walls=preview.construction.walls,
    )
    ops, errors = parse_plan({"ops": [{"kind": "model_asset", "category": "sofa", "label": "沙发"}]})
    assert not errors
    result, = ToolRegistry().run(ops, ctx)
    assert result.status == "rejected" and "add_asset" in result.reason


async def test_modeling_turn_emits_a_progress_stage(tmp_path):
    store, current = await make_project(tmp_path)
    kernel = ScriptedKernel(plans=[{"ops": [{"kind": "model_asset", "category": "appliance", "label": "滚筒洗衣机", "room_name": "客厅"}]}])

    outcome, events = await run(kernel, store, current, text="客厅加一台洗衣机")

    assert [r.status for r in outcome.results] == ["applied"]
    modeling = [event for event in events if event.stage == ProcessStage.MODELING]
    assert modeling and modeling[0].metadata["progress"] == 100
    assert any(item.category == "appliance" for item in outcome.preview.render.assets)


async def test_modeling_generalizes_to_any_catalog_miss_and_mep_points_persist():
    preview = await preview_from_brief()
    ctx = ToolContext(
        project_id="review-test",
        spec=ProjectSpec(source_text="x", project_context=ProjectContext()),
        assets=preview.render.assets,
        rooms=preview.render.rooms,
        openings=preview.construction.openings,
        width_mm=preview.width_mm,
        height_mm=preview.height_mm,
        policy=AgentPolicy(),
        walls=preview.construction.walls,
        mep_points=preview.mep.points,
    )
    registry = ToolRegistry()
    # Any catalog-missing category is modelable — here a dishwasher-like piece.
    modeled, = registry.run(parse_plan({"ops": [{"kind": "model_asset", "category": "dishwasher", "label": "嵌入式洗碗机", "room_name": "厨房"}]})[0], ctx)
    assert modeled.status == "applied"
    piece = next(item for item in ctx.assets if item.id.startswith("asset_modeled_"))
    assert piece.category == "dishwasher" and piece.custom_params["model_category"] == "dishwasher"
    # The appliance needs a power point: add a socket beside it.
    socket, = registry.run(
        parse_plan({"ops": [{"kind": "add_mep_point", "system": "power", "room_name": "厨房", "near_asset_id": piece.id}]})[0],
        ctx,
    )
    assert socket.status == "applied" and "插座" in socket.summary
    point = ctx.spec.user_mep_points[-1]
    assert point.provenance == "user_added" and point.point_kind == "socket"
    distance = math.hypot(point.position.x_mm - piece.position.x_mm, point.position.y_mm - piece.position.y_mm)
    assert distance < 2500, "the socket should sit next to the appliance"
    # Both persist: a rebuild carries the socket (and the piece) from the spec.
    replayed = build_preview(ctx.spec)
    assert any(p.provenance == "user_added" and p.point_kind == "socket" for p in replayed.mep.points)
    assert any(item.id == piece.id for item in replayed.render.assets)
