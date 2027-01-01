from __future__ import annotations

from datetime import datetime, UTC
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Millimetres = Annotated[int, Field(ge=0, le=100_000)]
AgentModeLiteral = Literal["external", "mock"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Origin(StrEnum):
    USER_EXPLICIT = "user_explicit"
    USER_SELECTED = "user_selected"
    SYSTEM_DEFAULT = "system_default"
    RULE_DERIVED = "rule_derived"
    SOURCE_DOCUMENT = "source_document"


class Provenance(StrictModel):
    field_path: str
    origin: Origin
    evidence: str | None = None
    confidence: float = Field(default=1.0, ge=0, le=1)
    locked: bool = False


class Point2D(StrictModel):
    x_mm: int
    y_mm: int


class Point3D(StrictModel):
    x_mm: int
    y_mm: int
    z_mm: int


class RoomDraft(StrictModel):
    id: str = Field(default_factory=lambda: f"room_{uuid4().hex[:12]}")
    name: str = Field(min_length=1, max_length=80)
    type: Literal[
        "living_room",
        "bedroom",
        "kitchen",
        "bathroom",
        "dining_room",
        "balcony",
        "courtyard",
        "corridor",
        "other",
    ] = "other"
    boundary: list[Point2D] = Field(default_factory=list)
    ceiling_drop_mm: Millimetres = 0
    floor_finish_mm: Millimetres = 0


class DoorDraft(StrictModel):
    id: str = Field(default_factory=lambda: f"door_{uuid4().hex[:12]}")
    host_wall_length_mm: Millimetres
    width_mm: Millimetres
    height_mm: Millimetres = 2100
    swing_clearance_mm: Millimetres = 0


class ProjectContext(StrictModel):
    area_min_m2: float | None = Field(default=None, gt=0, le=10_000)
    area_max_m2: float | None = Field(default=None, gt=0, le=10_000)
    floor_height_mm: Millimetres | None = None
    structure_type: Literal[
        "frame", "shear_wall", "masonry", "mixed", "unknown"
    ] | None = None
    building_condition: Literal["new", "existing", "renovation"] | None = None
    kitchen_type: Literal["open", "closed", "semi_open"] | None = None
    bathroom_count: int | None = Field(default=None, ge=0, le=20)
    bathroom_locations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def area_order_is_valid(self) -> ProjectContext:
        if (
            self.area_min_m2 is not None
            and self.area_max_m2 is not None
            and self.area_min_m2 > self.area_max_m2
        ):
            raise ValueError("area_min_m2 must be <= area_max_m2")
        return self


class DesignDefaults(StrictModel):
    door_height_mm: Millimetres = 2100
    window_sill_height_mm: Millimetres = 900
    socket_height_mm: Millimetres = 300
    switch_height_mm: Millimetres = 1350


class ObjectIntent(StrictModel):
    category: str = Field(min_length=1, max_length=80)
    room_name: str | None = Field(default=None, max_length=80)
    quantity: int = Field(default=1, ge=1, le=100)
    parameters: dict[str, int | float | str | bool] = Field(default_factory=dict)
    source_text: str | None = None

    @field_validator("parameters", mode="before")
    @classmethod
    def _coerce_numeric_parameters(cls, value: Any) -> Any:
        """LLM output may put dimension strings like "900.5" into *_mm keys.

        Coerce parseable numerics so downstream `int()` consumers never see
        strings; drop unparseable values instead of rejecting the whole intent,
        which would otherwise brick persisted specs on re-validation.
        """
        if not isinstance(value, dict):
            return value
        cleaned: dict[str, int | float | str | bool] = {}
        for key, item in value.items():
            if isinstance(item, str) and (key.endswith("_mm") or key.endswith("_deg")):
                try:
                    parsed = float(item)
                except ValueError:
                    continue
                cleaned[key] = int(parsed) if parsed.is_integer() else parsed
            else:
                cleaned[key] = item
        return cleaned


class CadImportBinding(StrictModel):
    ingestion_id: str
    file_id: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    candidate_id: str
    semantic_model: str
    confirmed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class IntentResult(StrictModel):
    project_context: ProjectContext = Field(default_factory=ProjectContext)
    object_intents: list[ObjectIntent] = Field(default_factory=list)
    explicit_preferences: list[str] = Field(default_factory=list)
    unresolved_phrases: list[str] = Field(default_factory=list)
    provenance: list[Provenance] = Field(default_factory=list)


class Assumption(StrictModel):
    id: str = Field(default_factory=lambda: f"asm_{uuid4().hex[:12]}")
    field_path: str
    value: Any
    reason: str
    status: Literal["active", "superseded"] = "active"


class ClarificationOption(StrictModel):
    id: str
    label: str
    value: Any


class ClarificationQuestion(StrictModel):
    id: str
    field_path: str
    category: Literal["required", "conflict_triggered", "recommended"]
    prompt: str
    why: str
    blocking: bool
    options: list[ClarificationOption] = Field(default_factory=list)


class ProjectSpec(StrictModel):
    schema_version: str = "1.0.0"
    project_id: str = Field(default_factory=lambda: f"prj_{uuid4().hex}")
    spec_version: int = Field(default=1, ge=1)
    parent_version: int | None = Field(default=None, ge=1)
    change_reason: str = "initial_draft"
    source_text: str
    name: str | None = Field(default=None, max_length=120)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC)
    )
    project_context: ProjectContext
    defaults: DesignDefaults = Field(default_factory=DesignDefaults)
    rooms: list[RoomDraft] = Field(default_factory=list)
    doors: list[DoorDraft] = Field(default_factory=list)
    object_intents: list[ObjectIntent] = Field(default_factory=list)
    explicit_preferences: list[str] = Field(default_factory=list)
    provenance: list[Provenance] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
    cad_imports: list[CadImportBinding] = Field(default_factory=list)
    # User/agent-added plumbing terminals (给水/排水/燃气点位).  Ride on the
    # spec so every rebuild reproduces them; build_preview merges them into
    # the MEP layer, where the review and appliance placement read them.
    user_mep_points: list[MepPoint] = Field(default_factory=list)


class Severity(StrEnum):
    MUST = "must"
    WARNING = "warning"
    SUGGESTION = "suggestion"


class Outcome(StrEnum):
    PASS = "pass"
    ASK = "ask"
    FAIL = "fail"


class Finding(StrictModel):
    rule_id: str
    outcome: Outcome
    severity: Severity
    message: str
    object_ids: list[str] = Field(default_factory=list)
    actual: dict[str, Any] | None = None
    expected: dict[str, Any] | None = None


class ValidationResult(StrictModel):
    outcome: Outcome
    findings: list[Finding]
    checked_rule_count: int


class DraftRequest(StrictModel):
    text: str = Field(min_length=1, max_length=20_000)


class DraftResponse(StrictModel):
    spec: ProjectSpec
    questions: list[ClarificationQuestion]
    validation: ValidationResult
    provider_source: str
    model: str


class ClarificationAnswer(StrictModel):
    question_id: str = Field(min_length=1, max_length=120)
    value: Any


class ClarificationAnswerRequest(StrictModel):
    base_spec_version: int = Field(ge=1)
    answers: list[ClarificationAnswer] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def question_ids_are_unique(self) -> ClarificationAnswerRequest:
        ids = [answer.question_id for answer in self.answers]
        if len(ids) != len(set(ids)):
            raise ValueError("Each question_id may be answered only once per request")
        return self


class ProjectVersionSummary(StrictModel):
    project_id: str
    spec_version: int
    parent_version: int | None
    created_at: datetime
    change_reason: str
    outcome: Outcome
    open_question_count: int


class ProjectSummary(StrictModel):
    project_id: str
    name: str
    created_at: datetime
    updated_at: datetime
    latest_spec_version: int = Field(ge=1)
    outcome: Outcome
    open_question_count: int = Field(ge=0)
    status: Literal["clarifying", "ready", "attention"]


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ProjectMessage(StrictModel):
    id: str = Field(default_factory=lambda: f"msg_{uuid4().hex}")
    project_id: str
    sequence: int = Field(ge=1)
    role: MessageRole
    content: str = Field(min_length=1, max_length=20_000)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC)
    )
    spec_version: int | None = Field(default=None, ge=1)


class ProjectMessageRequest(StrictModel):
    text: str = Field(min_length=1, max_length=20_000)
    base_spec_version: int = Field(ge=1)


class ProjectMessageResponse(StrictModel):
    project: DraftResponse
    user_message: ProjectMessage
    assistant_message: ProjectMessage


class ProcessStage(StrEnum):
    """Agent-runtime stages.  The legacy linear-pipeline values are kept so
    process events stored before the agent runtime still deserialize."""

    QUEUED = "queued"
    COMPLETE = "complete"
    FAILED = "failed"
    # Agent runtime (plan → run → observe → repair → commit → compact → reply).
    PLANNING = "planning"
    RUNNING_OPS = "running_ops"
    REPAIRING = "repairing"
    COMMITTING = "committing"
    COMPACTING_MEMORY = "compacting_memory"
    REPLYING = "replying"
    # Design review around a turn: pre-turn health check and post-turn
    # coupling diff (what the edit fixed / broke).
    REVIEWING = "reviewing"
    COUPLING_CHECK = "coupling_check"
    # Agent-authored parametric modeling (model_asset): real sub-steps
    # (geometry / materials / plumbing-aware placement) stream as progress.
    MODELING = "modeling"
    # Legacy fixed-stage pipeline (pre agent runtime).
    CONNECTING_MODEL = "connecting_model"
    EXTRACTING_INTENT = "extracting_intent"
    MERGING_SPEC = "merging_spec"
    VALIDATING_RULES = "validating_rules"
    GENERATING_CAD = "generating_cad"
    GENERATING_MEP = "generating_mep"
    GENERATING_SCENE = "generating_scene"


class MessageTask(StrictModel):
    id: str = Field(default_factory=lambda: f"task_{uuid4().hex}")
    project_id: str
    base_spec_version: int = Field(ge=1)
    status: Literal["queued", "running", "complete", "failed"] = "queued"
    provider_source: str | None = None
    model: str | None = None
    result_spec_version: int | None = Field(default=None, ge=1)
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ProcessEvent(StrictModel):
    id: str = Field(default_factory=lambda: f"evt_{uuid4().hex}")
    project_id: str
    task_id: str
    sequence: int = Field(default=1, ge=1)
    stage: ProcessStage
    status: Literal["pending", "running", "complete", "failed"]
    title: str = Field(min_length=1, max_length=120)
    detail: str = Field(min_length=1, max_length=2_000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MessageTaskResponse(StrictModel):
    task: MessageTask
    events: list[ProcessEvent]


class MemoryCategory(StrEnum):
    FACT = "fact"
    ASSUMPTION = "assumption"
    DECISION = "decision"
    PENDING = "pending"


class ProjectMemory(StrictModel):
    id: str
    project_id: str
    category: MemoryCategory
    semantic_key: str
    label: str
    value: Any
    status: Literal["active", "superseded"]
    source_spec_version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime


class PreviewLine(StrictModel):
    id: str
    start: Point2D
    end: Point2D
    kind: str
    width_mm: int = Field(default=120, ge=1)
    renderable: bool = True
    # --- Additive topology metadata (optional, defaults keep old payloads valid).
    # `width_mm` stays the authoritative wall thickness; `thickness_mm` mirrors
    # it for consumers that prefer an explicit name.
    is_exterior: bool = False
    thickness_mm: int | None = Field(default=None, ge=1)
    # Render extents along the centreline. Positive = pull back from the node
    # (butt joint), negative = run past the node to close an outside corner.
    # Renderers that ignore these fields keep the legacy centreline extrusion.
    trim_start_mm: int = 0
    trim_end_mm: int = 0
    # Identifier of the continuous, maximal collinear centreline this wall
    # segment belongs to (several segments share a run when T-junctions split it).
    run_id: str | None = None


class PreviewRoom(StrictModel):
    id: str
    name: str
    type: str
    boundary: list[Point2D] = Field(min_length=4)


class PreviewOpening(StrictModel):
    id: str
    kind: Literal["door", "window"]
    position: Point2D
    source_position: Point2D | None = None
    width_mm: int = Field(ge=1)
    height_mm: int = Field(default=2100, ge=300)
    rotation_deg: int = 0
    source_rotation_deg: int | None = None
    host_wall_id: str | None = None
    is_entry: bool = False
    sill_height_mm: int | None = Field(default=None, ge=0)
    eligible_for_blender: bool = True
    validation_status: Literal["pass", "warning", "fail", "unresolved"] = "pass"
    validation_issues: list[str] = Field(default_factory=list)
    knowledge_refs: list[str] = Field(default_factory=list)
    source_entity_ids: list[str] = Field(default_factory=list)


CadEntityCategory = Literal[
    "wall",
    "door",
    "window",
    "room_label",
    "dimension",
    "furniture",
    "fixture",
    "structure",
    "annotation",
    "other",
    "ignore",
]


class CadPreviewEntity(StrictModel):
    id: str
    source_layer: str
    source_block: str | None = None
    category: CadEntityCategory
    points: list[Point2D] = Field(min_length=2)
    closed: bool = False


class ConstructionPreview(StrictModel):
    rooms: list[PreviewRoom]
    walls: list[PreviewLine]
    openings: list[PreviewOpening]
    source: Literal["generated", "cad_import"] = "generated"
    source_file_id: str | None = None
    cad_entities: list[CadPreviewEntity] = Field(default_factory=list)
    # QA-only topology report for the wall graph (counts, junction audit,
    # trimmed-solid overlap check, opening host check). None for legacy callers.
    wall_audit: dict[str, Any] | None = None


class MepPoint(StrictModel):
    id: str
    system: Literal["cold_water", "hot_water", "drainage", "power", "weak_current", "gas"]
    label: str
    position: Point2D
    elevation_mm: int = Field(ge=0)
    provenance: Literal["source_drawing", "rule_generated", "user_added"] = "rule_generated"
    confidence: float = Field(default=0.6, ge=0, le=1)
    point_kind: str = "terminal"
    circuit_id: str | None = None
    knowledge_refs: list[str] = Field(default_factory=list)


class MepRoute(StrictModel):
    id: str
    system: Literal["cold_water", "hot_water", "drainage", "power", "weak_current", "gas"]
    label: str
    points: list[Point2D] = Field(min_length=2)
    diameter_mm: int | None = Field(default=None, ge=1)
    slope: float | None = Field(default=None, ge=0)
    provenance: Literal["source_drawing", "rule_generated"] = "rule_generated"
    confidence: float = Field(default=0.6, ge=0, le=1)
    route_kind: Literal["trunk", "branch", "circuit", "connection"] = "branch"
    circuit_id: str | None = None
    knowledge_refs: list[str] = Field(default_factory=list)


class MepPreview(StrictModel):
    points: list[MepPoint]
    routes: list[MepRoute]


class RenderAsset(StrictModel):
    id: str
    catalog_id: str
    label: str
    category: str
    position: Point2D
    width_mm: int = Field(ge=40)
    depth_mm: int = Field(ge=40)
    height_mm: int = Field(ge=40)
    rotation_deg: int = 0
    material_id: str
    room_name: str | None = None
    movable: bool = True
    provenance: Literal["catalog_placeholder", "user_selected", "source_drawing", "custom_match"] = (
        "catalog_placeholder"
    )
    confidence: float = Field(default=0.5, ge=0, le=1)
    # Parametric style for custom-built furniture (cushion count, arm/leg
    # style, ...); consumed by the deterministic builders.
    custom_params: dict[str, Any] | None = None


class RenderFloorSlab(StrictModel):
    id: str = "floor_slab_main"
    label: str = "结构楼板"
    elevation_mm: int = 0
    thickness_mm: int = Field(default=140, ge=80, le=500)
    width_mm: int = Field(ge=1000)
    depth_mm: int = Field(ge=1000)
    finish_thickness_mm: int = Field(default=18, ge=3, le=150)
    finish_material_id: str = "mat_oak"


class RenderFloorZone(StrictModel):
    id: str
    label: str
    center: Point2D
    width_mm: int = Field(ge=600)
    depth_mm: int = Field(ge=600)
    material_id: str
    rotation_deg: int = 0
    elevation_mm: int = Field(default=22, ge=0, le=150)
    provenance: Literal["case_reference", "user_selected", "rule_generated"] = "case_reference"
    confidence: float = Field(default=0.65, ge=0, le=1)


class RenderStaircase(StrictModel):
    id: str
    center: Point2D
    width_mm: int = Field(ge=800)
    length_mm: int = Field(ge=1600)
    floor_height_mm: int = Field(ge=2100)
    flights: Literal[1, 2] = 2
    steps_per_flight: int = Field(default=9, ge=3, le=30)
    orientation_deg: int = 0
    provenance: Literal["source_drawing", "rule_generated"] = "rule_generated"
    confidence: float = Field(default=0.6, ge=0, le=1)


class RenderCameraView(StrictModel):
    id: str
    label: str
    position: Point3D
    target: Point3D
    lens_mm: int = Field(default=28, ge=16, le=85)
    # Horizontal field of view (degrees) for a 36 mm sensor; mirrors lens_mm
    # so WebGL/Blender can consume either parameter.
    fov_deg: float | None = None


class RenderCeilingZone(StrictModel):
    id: str
    label: str
    center: Point2D
    width_mm: int = Field(ge=600)
    depth_mm: int = Field(ge=600)
    elevation_mm: int = Field(ge=2100)
    drop_mm: int = Field(default=120, ge=40, le=600)
    rotation_deg: int = 0


class RenderLightFixture(StrictModel):
    id: str
    label: str
    position: Point2D
    elevation_mm: int = Field(ge=1800)
    kind: Literal["downlight", "pendant", "track"] = "downlight"
    group: Literal["ceiling", "accent"] = "ceiling"
    power_w: int = Field(default=9, ge=1, le=200)


class RenderPreview(StrictModel):
    wall_height_mm: int = Field(ge=2100)
    rooms: list[PreviewRoom]
    style: str = "warm_modern"
    north_angle_deg: int = 0
    assets: list[RenderAsset] = Field(default_factory=list)
    staircases: list[RenderStaircase] = Field(default_factory=list)
    camera_views: list[RenderCameraView] = Field(default_factory=list)
    ceiling_zones: list[RenderCeilingZone] = Field(default_factory=list)
    light_fixtures: list[RenderLightFixture] = Field(default_factory=list)
    floor_slabs: list[RenderFloorSlab] = Field(default_factory=list)
    floor_zones: list[RenderFloorZone] = Field(default_factory=list)
    material_ids: list[str] = Field(default_factory=list)
    # Client-picked wall paint (overlay), consumed by worker + viewport.
    wall_color_hex: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    # Compact wall-topology summary for QA (before/after counts, overlap=0,
    # continuous centreline runs). Full detail lives in construction.wall_audit.
    wall_topology: dict[str, Any] | None = None


# Furniture spec extracted from a client-supplied photo (e.g. a Taobao
# listing); the deterministic builders turn this into a parametric model.
class FurnitureExtraction(StrictModel):
    category: Literal["sofa", "bed", "table", "cabinet", "chair", "table_lamp", "tv", "tv_cabinet", "ac"]
    style_label: str = Field(min_length=1, max_length=40)
    primary_color_hex: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    secondary_color_hex: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    upholstery: Literal["leather", "fabric", "wood", "metal", "stone"] = "fabric"
    cushion_count: int = Field(default=3, ge=1, le=4)
    arm_style: Literal["square", "round", "none"] = "square"
    leg_style: Literal["wood", "metal"] = "wood"
    notes: str = Field(default="", max_length=400)


class FurnitureTransformRequest(StrictModel):
    position_x_mm: int | None = Field(default=None, ge=60, le=30_000)
    position_y_mm: int | None = Field(default=None, ge=60, le=30_000)
    rotation_deg: int | None = Field(default=None, ge=-360, le=360)
    finish_material_id: str | None = Field(default=None, max_length=40)


class WallFinishRequest(StrictModel):
    color_hex: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")


class RefineRequest(StrictModel):
    max_iterations: int = Field(default=2, ge=1, le=4)
    apply: bool = True


class RefineChange(StrictModel):
    asset_id: str
    detail: str


class RefineIteration(StrictModel):
    iteration: int
    score_before: float
    score_after: float
    changes: list[RefineChange] = Field(default_factory=list)


class RefineReport(StrictModel):
    project_id: str
    spec_version: int
    applied: bool
    iterations: list[RefineIteration] = Field(default_factory=list)
    final_score: float
    remaining_findings: list[Finding] = Field(default_factory=list)


class ProjectPreview(StrictModel):
    project_id: str
    spec_version: int = Field(ge=1)
    width_mm: int = Field(ge=1000)
    height_mm: int = Field(ge=1000)
    construction: ConstructionPreview
    mep: MepPreview
    render: RenderPreview


class WorkflowStage(StrictModel):
    id: Literal["brief", "source", "geometry", "mep", "scene", "render"]
    label: str
    status: Literal["complete", "in_progress", "blocked", "ready"]
    summary: str
    next_action: str
    evidence_count: int = Field(default=0, ge=0)
    blocking: bool = False


class ProjectWorkflow(StrictModel):
    project_id: str
    spec_version: int = Field(ge=1)
    overall_status: Literal["complete", "in_progress", "blocked"]
    next_action: str
    stages: list[WorkflowStage]


class BlenderSystemInfo(StrictModel):
    available: bool
    executable: str | None = None
    version: str | None = None
    native_worker: str = "blender_background"


class BlenderRenderRequest(StrictModel):
    weather: Literal["sunny", "cloudy", "rainy", "night"] = "sunny"
    daylight: bool = True
    ceiling_lights: bool = True
    accent_lights: bool = True
    quality: Literal["standard", "final"] = "standard"
    # v0.4.0: "cycles" renders a path-traced still on the GPU when available
    # (slower, more photographic); "eevee" keeps the real-time EEVEE Next path.
    engine: Literal["eevee", "cycles"] = "eevee"
    transparent_walls: bool = False
    show_floor_slab: bool = True
    # Sun override for the daylight key.  None keeps the scene default
    # (elevation 30°, azimuth 150°).  Converting a geographic location and
    # date into these angles is the caller's job (solar declination); the
    # worker only aims the light.
    sun_elevation_deg: float | None = Field(default=None, ge=0, le=90)
    sun_azimuth_deg: float | None = Field(default=None, ge=-180, le=360)


class BlenderRenderImage(StrictModel):
    id: str
    label: str
    path: str
    download_url: str | None = None


class BlenderRenderResult(StrictModel):
    ok: bool
    project_id: str
    spec_version: int
    executable: str | None = None
    blend_path: str | None = None
    image_path: str | None = None
    images: list[BlenderRenderImage] = Field(default_factory=list)
    error: str | None = None


class CadExportResult(StrictModel):
    ok: bool
    project_id: str
    spec_version: int
    dxf_path: str | None = None
    autocad_executable: str | None = None
    opened: bool = False
    error: str | None = None


class ProjectDrawingFile(StrictModel):
    id: str = Field(default_factory=lambda: f"file_{uuid4().hex}")
    project_id: str
    original_name: str = Field(min_length=1, max_length=255)
    kind: Literal["image", "dwg"]
    discipline: Literal["floor_plan", "construction_plan", "reference_render"]
    media_type: str
    size_bytes: int = Field(ge=1, le=52_428_800)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    download_url: str


class CadLayerSummary(StrictModel):
    name: str
    entity_count: int = Field(ge=0)
    entity_types: dict[str, int] = Field(default_factory=dict)


class CadBlockSummary(StrictModel):
    name: str
    insert_count: int = Field(ge=1)
    definition_entity_count: int = Field(ge=0)
    source_layers: list[str] = Field(default_factory=list)


class CadLayerMapping(StrictModel):
    layer_name: str
    category: CadEntityCategory
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(min_length=1, max_length=240)


class CadViewportCandidate(StrictModel):
    id: str
    label: str
    layout_name: str
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    width_mm: int = Field(ge=1)
    height_mm: int = Field(ge=1)
    entity_count: int = Field(ge=0)
    geometry_truncated: bool = False
    preview_url: str


class CadSemanticResult(StrictModel):
    recommended_candidate_id: str
    confidence: float = Field(ge=0, le=1)
    drawing_summary: str = Field(min_length=1, max_length=1_000)
    layer_mappings: list[CadLayerMapping] = Field(default_factory=list)
    detected_room_names: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CadIngestion(StrictModel):
    id: str = Field(default_factory=lambda: f"cad_{uuid4().hex}")
    project_id: str
    file_id: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    dxf_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["processing", "ready", "failed", "confirmed"]
    dxf_version: str
    audit_errors: int = Field(ge=0)
    audit_fixes: int = Field(ge=0)
    model_entity_count: int = Field(ge=0)
    parsed_entity_count: int = Field(default=0, ge=0)
    geometry_truncated: bool = False
    insert_count: int = Field(default=0, ge=0)
    layer_count: int = Field(ge=0)
    layers: list[CadLayerSummary] = Field(default_factory=list)
    blocks: list[CadBlockSummary] = Field(default_factory=list)
    text_samples: list[str] = Field(default_factory=list)
    candidates: list[CadViewportCandidate] = Field(default_factory=list)
    semantic: CadSemanticResult | None = None
    provider_source: str | None = None
    model: str | None = None
    confirmed_candidate_id: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CadCandidateSceneIR(StrictModel):
    candidate_id: str
    entities: list[CadPreviewEntity]


class CadSceneIR(StrictModel):
    ingestion_id: str
    candidates: list[CadCandidateSceneIR]


class CadIngestionConfirmRequest(StrictModel):
    candidate_id: str
    base_spec_version: int = Field(ge=1)


class DrawingExportRequest(StrictModel):
    format: Literal["dwg", "pdf", "dxf"]


class DrawingExportArtifact(StrictModel):
    id: str = Field(default_factory=lambda: f"exp_{uuid4().hex}")
    project_id: str
    spec_version: int = Field(ge=1)
    format: Literal["dwg", "pdf", "dxf"]
    filename: str
    size_bytes: int = Field(ge=1)
    sheet: str = "A3 landscape"
    scale: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    download_url: str


class AgentInfo(StrictModel):
    """Public description of the configured external semantic agent."""

    mode: AgentModeLiteral
    source: str
    base_url: str | None = None
    app_id: str | None = None
    agent_label: str
    credentials_available: bool
    vision_enabled: bool = False


class AgentProbeResult(StrictModel):
    ok: bool
    source: str
    agent_label: str
    app_version: str | None = None
    response_excerpt: str | None = None
    error: str | None = None
