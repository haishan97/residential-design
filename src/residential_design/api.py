from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import tempfile
import time
from contextlib import asynccontextmanager
from datetime import datetime, UTC
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from collections.abc import AsyncIterator
from uuid import uuid4

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import (
    AgentConfigurationError,
    Settings,
    load_settings,
    require_agent_credentials,
)
from .models import (
    AgentInfo,
    AgentProbeResult,
    BlenderRenderResult,
    BlenderRenderRequest,
    BlenderSystemInfo,
    CadImportBinding,
    CadIngestion,
    CadIngestionConfirmRequest,
    CadExportResult,
    ClarificationAnswerRequest,
    DraftRequest,
    DraftResponse,
    DrawingExportArtifact,
    DrawingExportRequest,
    IntentResult,
    MessageTask,
    MessageTaskResponse,
    MessageRole,
    ProcessEvent,
    ProcessStage,
    ProjectMessage,
    ProjectMessageRequest,
    ProjectMessageResponse,
    ProjectMemory,
    ProjectDrawingFile,
    ProjectPreview,
    Point2D,
    RenderAsset,
    FurnitureTransformRequest,
    WallFinishRequest,
    ProjectWorkflow,
    ProjectSummary,
    ProjectSpec,
    ProjectVersionSummary,
    RefineChange,
    RefineIteration,
    RefineReport,
    RefineRequest,
    ValidationResult,
    WorkflowStage,
)
from .blender import blender_info, render_preview, find_blender_executable
from .autocad import (
    build_a3_dxf,
    build_a3_pdf,
    convert_dxf_to_dwg,
    export_dxf,
    find_accoreconsole_executable,
    find_oda_converter_executable,
    open_in_autocad,
    find_autocad_executable,
)
from .mcp_bridge import blender_mcp_info
from .blender_mcp_client import render_via_mcp
from .catalog import load_asset_catalog, load_case_library, public_real_product_manifest
from .clarification import ClarificationValueError, apply_clarification_answers
from .clarification import select_questions
from .guard import guard_intent, merge_guard_validation
from .user_config import (
    CustomRuleInput,
    OPERATORS,
    RULE_FIELDS,
    get_user_config,
)
from .cad_ingest import (
    apply_semantic_result,
    candidate_image_data_urls,
    parse_dwg,
    read_scene_ir,
    scene_candidate,
    write_scene_ir,
)
from .agents import (
    AgentError,
    FurnitureExtraction,
    SemanticAgent,
    aclose_agent_clients,
    build_semantic_agent,
    current_agent_telemetry,
    current_agent_usage,
    heuristic_furniture_extraction,
)
from .vision import (
    VisionAgent,
    VisionAgentError,
    VisionAgentStatus,
    VisionProbeResult,
    build_vision_agent,
    current_vision_telemetry,
)
from .rules import validate_spec
from .service import create_draft, update_spec
from .preview import build_preview, find_asset_conflict, first_free_placement
from .procedural_modeling import procedural_model_root
from .aesthetics import QualityReport, aesthetic_report, lifestyle_findings, plan_refine_fixes
from .variants import VariantCandidate, build_variant_candidates
from .knowledge import load_knowledge_entries, search_knowledge
from .plugins import (
    LicenseError,
    LibraryError,
    PluginContext,
    PluginManifest,
    PluginRunRequest,
    PluginRunResult,
    UserAssetLibrary,
    build_registry,
    check_update,
    load_license_registry,
    load_update_manifest,
)
from .store import (
    ProjectNotFoundError,
    SpecStore,
    StoreError,
    VersionConflictError,
)
from . import sourcing as sourcing_service


logger = logging.getLogger("residential_design.api")

_background_tasks: set[asyncio.Task[None]] = set()


@lru_cache
def get_settings() -> Settings:
    return load_settings()


@lru_cache
def get_agent() -> SemanticAgent:
    """Return the single external semantic agent used by every AI feature."""
    return build_semantic_agent(get_settings())


@lru_cache
def get_vision_agent() -> VisionAgent:
    """Return the independently configured external vision agent."""
    return build_vision_agent(get_settings())


@lru_cache
def get_store() -> SpecStore:
    store = SpecStore(get_settings().database_path)
    store.initialize()
    return store


@lru_cache
def get_plugin_registry():
    return build_registry()


def get_plugin_context() -> PluginContext:
    settings = get_settings()
    return PluginContext(
        settings=settings,
        library=UserAssetLibrary(settings.user_asset_path),
    )


def _configured_agent_identity(settings: Settings) -> tuple[str, str]:
    if settings.agent_mode == "mock":
        return "mock", "mock-semantic-agent-v1"
    return (
        f"external-agent:{settings.semantic_agent_app_id}",
        settings.semantic_agent_label,
    )


def _asset_root(settings: Settings) -> Path:
    if settings.asset_root is not None:
        return settings.asset_root.expanduser().resolve()
    local = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()))
    return local / "ResidentialDesign" / "project-assets"


def _build_project_preview(store: SpecStore, spec: ProjectSpec) -> ProjectPreview:
    preview = _compile_project_preview(store, spec)
    _apply_furniture_overlays(store, preview)
    return preview


def _compile_project_preview(store: SpecStore, spec: ProjectSpec) -> ProjectPreview:
    if not spec.cad_imports:
        return build_preview(spec)
    binding = spec.cad_imports[-1]
    confirmed = store.get_confirmed_cad_ingestion(
        spec.project_id, binding.ingestion_id
    )
    if confirmed is None:
        return build_preview(spec)
    ingestion, _dxf_path, ir_path = confirmed
    if not ir_path.is_file():
        return build_preview(spec)
    return build_preview(spec, ingestion, read_scene_ir(ir_path))


def _apply_furniture_overlays(store: SpecStore, preview: ProjectPreview) -> None:
    """Merge client drag/finish/wall-paint overlays and custom furniture."""
    project_id = preview.project_id
    for record in store.list_custom_furniture(project_id):
        params = record["params"]
        preview.render.assets.append(RenderAsset(
            id=f"custom_{record['id']}",
            catalog_id=f"custom:{record['category']}",
            label=str(record["name"]),
            category=str(record["category"]),
            position=Point2D(x_mm=int(record["position_x_mm"]), y_mm=int(record["position_y_mm"])),
            width_mm=int(record["width_mm"]),
            depth_mm=int(record["depth_mm"]),
            height_mm=int(record["height_mm"]),
            rotation_deg=int(record.get("rotation_deg") or 0),
            material_id=str(params.get("primary_color_hex") or "#8f8f8b"),
            movable=True,
            provenance="custom_match",
            confidence=0.62,
            custom_params=params,
        ))
    for overlay in store.list_furniture_overlays(project_id):
        if overlay["asset_id"] == "__wall__":
            if overlay["wall_color_hex"]:
                preview.render.wall_color_hex = overlay["wall_color_hex"]
            continue
        asset = next(
            (item for item in preview.render.assets if item.id == overlay["asset_id"]),
            None,
        )
        if asset is None:
            continue
        if overlay["position_x_mm"] is not None or overlay["position_y_mm"] is not None:
            asset.position = Point2D(
                x_mm=int(overlay["position_x_mm"] if overlay["position_x_mm"] is not None else asset.position.x_mm),
                y_mm=int(overlay["position_y_mm"] if overlay["position_y_mm"] is not None else asset.position.y_mm),
            )
        if overlay["rotation_deg"] is not None:
            asset.rotation_deg = int(overlay["rotation_deg"])
        if overlay["finish_material_id"]:
            asset.material_id = str(overlay["finish_material_id"])


def _build_project_workflow(
    store: SpecStore, spec: ProjectSpec, settings: Settings
) -> ProjectWorkflow:
    """Derive an auditable workflow state from persisted project evidence."""
    questions = select_questions(spec, limit=20)
    preview = _build_project_preview(store, spec)
    drawing_files = store.list_drawing_files(spec.project_id)
    confirmed = (
        store.get_confirmed_cad_ingestion(spec.project_id, spec.cad_imports[-1].ingestion_id)
        if spec.cad_imports
        else None
    )

    def stage(
        stage_id: str,
        label: str,
        status: str,
        summary: str,
        next_action: str,
        evidence_count: int,
        blocking: bool = False,
    ) -> WorkflowStage:
        return WorkflowStage(
            id=stage_id,
            label=label,
            status=status,
            summary=summary,
            next_action=next_action,
            evidence_count=evidence_count,
            blocking=blocking,
        )

    stages: list[WorkflowStage] = []
    if questions:
        stages.append(stage(
            "brief", "需求", "blocked",
            f"还有 {len(questions)} 项必要输入未确认。",
            f"先确认：{questions[0].prompt}", len(questions), True,
        ))
    else:
        stages.append(stage(
            "brief", "需求", "complete",
            "面积、层高、结构及使用条件已具备。",
            "可继续检查源图与工程约束。", 1,
        ))

    if confirmed is not None:
        stages.append(stage(
            "source", "源图", "complete",
            f"已确认 CAD 候选，保留 {len(drawing_files)} 个项目图纸文件。",
            "以已确认 CAD 作为后续几何唯一来源。", len(drawing_files) + 1,
        ))
    elif drawing_files:
        stages.append(stage(
            "source", "源图", "blocked",
            f"发现 {len(drawing_files)} 个图纸文件，但尚未确认 CAD 候选。",
            "打开 CAD 候选并确认正确的平面图。", len(drawing_files), True,
        ))
    else:
        stages.append(stage(
            "source", "源图", "ready",
            "尚未导入 CAD，当前可使用需求生成草模。",
            "导入原始平面图后再锁定门窗与墙体位置。", 0,
        ))

    walls = len(preview.construction.walls)
    openings = len(preview.construction.openings)
    eligible_openings = sum(
        opening.eligible_for_blender for opening in preview.construction.openings
    )
    blocked_openings = openings - eligible_openings
    if not walls:
        stages.append(stage(
            "geometry", "建筑几何", "blocked", "尚未生成墙体几何。",
            "先完成源图确认或重新编译建筑预览。", 0, True,
        ))
    elif blocked_openings:
        stages.append(stage(
            "geometry", "建筑几何", "blocked",
            f"墙体已生成，{eligible_openings}/{openings} 组门窗通过 Blender 准入。",
            "复核 CAD 中未通过校核的门窗位置和尺寸。", walls + eligible_openings, True,
        ))
    else:
        stages.append(stage(
            "geometry", "建筑几何", "complete",
            f"已生成 {walls} 段墙体和 {openings} 组经校核门窗。",
            "继续检查水电路线与场景布置。", walls + openings,
        ))

    systems = {point.system for point in preview.mep.points}
    route_systems = {route.system for route in preview.mep.routes}
    if not preview.mep.points or not preview.mep.routes:
        stages.append(stage(
            "mep", "水电", "blocked",
            f"当前有 {len(preview.mep.points)} 个点位、{len(preview.mep.routes)} 条管线。",
            "补齐给排水和强弱电的分系统管线后再进入施工校核。",
            len(preview.mep.points) + len(preview.mep.routes), True,
        ))
    elif len(route_systems) < len(systems):
        stages.append(stage(
            "mep", "水电", "in_progress",
            f"点位已分为 {len(systems)} 个系统，管线覆盖 {len(route_systems)} 个系统。",
            "为缺少路线的水电系统补充连接并检查坡度。",
            len(preview.mep.points) + len(preview.mep.routes),
        ))
    else:
        stages.append(stage(
            "mep", "水电", "complete",
            f"已生成 {len(preview.mep.points)} 个分系统点位和 {len(preview.mep.routes)} 条管线。",
            "可在水电综合视图中逐系统复核。",
            len(preview.mep.points) + len(preview.mep.routes),
        ))

    scene_evidence = (
        len(preview.render.assets)
        + len(preview.render.floor_slabs)
        + len(preview.render.floor_zones)
        + len(preview.render.ceiling_zones)
        + len(preview.render.light_fixtures)
        + len(preview.render.staircases)
    )
    missing_scene = []
    if not preview.render.assets:
        missing_scene.append("家具")
    if not preview.render.floor_slabs:
        missing_scene.append("楼板")
    if not preview.render.floor_zones:
        missing_scene.append("地面")
    if not preview.render.ceiling_zones:
        missing_scene.append("吊顶")
    if not preview.render.light_fixtures:
        missing_scene.append("灯光")
    if missing_scene:
        stages.append(stage(
            "scene", "三维场景", "in_progress",
            f"已加载 {len(preview.render.assets)} 个家具素材，仍缺少{'、'.join(missing_scene)}。",
            "补齐场景构件后再执行多天气、多灯光组合渲染。", scene_evidence,
        ))
    else:
        stages.append(stage(
            "scene", "三维场景", "complete",
            f"家具、楼板、地面、吊顶和 {len(preview.render.light_fixtures)} 个灯具已就绪。",
            "选择天气、墙体透视和灯光组合生成效果图。", scene_evidence,
        ))

    render_root = settings.database_path.resolve().parent / "blender" / spec.project_id / f"v{spec.spec_version}"
    png_count = len(list(render_root.glob("render*.png"))) if render_root.is_dir() else 0
    blend_count = len(list(render_root.glob("*.blend"))) if render_root.is_dir() else 0
    if png_count and blend_count:
        stages.append(stage(
            "render", "渲染出图", "complete",
            f"当前版本已有 {png_count} 张 PNG 和 {blend_count} 个 Blender 场景文件。",
            "可继续增加机位或切换天气、灯光组合。", png_count + blend_count,
        ))
    elif png_count or blend_count:
        stages.append(stage(
            "render", "渲染出图", "in_progress",
            f"已有 {png_count} 张 PNG、{blend_count} 个 Blender 场景文件。",
            "完成缺少的场景或渲染产物后再归档本版本。", png_count + blend_count,
        ))
    else:
        stages.append(stage(
            "render", "渲染出图", "ready",
            "当前版本还没有实际 PNG/Blend 产物。",
            "在 Blender 工作台选择参数并执行渲染出图。", 0,
        ))

    blocked = next((item for item in stages if item.blocking), None)
    pending = next((item for item in stages if item.status != "complete"), None)
    overall_status = "blocked" if blocked else "complete" if not pending else "in_progress"
    return ProjectWorkflow(
        project_id=spec.project_id,
        spec_version=spec.spec_version,
        overall_status=overall_status,
        next_action=(blocked or pending or stages[-1]).next_action,
        stages=stages,
    )


def _classify_drawing_upload(filename: str, payload: bytes) -> tuple[str, str, str]:
    extension = Path(filename).suffix.casefold()
    signatures = {
        ".png": ("image", "image/png", payload.startswith(b"\x89PNG\r\n\x1a\n")),
        ".jpg": ("image", "image/jpeg", payload.startswith(b"\xff\xd8\xff")),
        ".jpeg": ("image", "image/jpeg", payload.startswith(b"\xff\xd8\xff")),
        ".webp": (
            "image",
            "image/webp",
            len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP",
        ),
        ".dwg": (
            "dwg",
            "application/acad",
            len(payload) >= 6 and payload[:4] == b"AC10" and payload[4:6].isdigit(),
        ),
    }
    if extension not in signatures:
        raise ValueError("仅支持 PNG、JPG、WEBP 图片或 DWG 图纸。")
    kind, media_type, valid = signatures[extension]
    if not valid:
        raise ValueError("文件内容与扩展名不匹配，已拒绝保存。")
    return kind, media_type, extension


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    store = get_store()
    logger.info("SQLite 数据库: %s", store.database_path)
    try:
        catalog = load_asset_catalog()
        licenses = load_license_registry()
        missing = licenses.missing_from_catalog(catalog)
        if missing:
            logger.error("资产许可缺失: %s", ", ".join(sorted(missing)))
        else:
            logger.info("资产许可校验通过: %d 条", len(licenses.entries))
    except LicenseError as exc:
        logger.error("资产许可清单无效: %s", exc)
    swept = store.fail_stale_message_tasks(created_before=datetime.now(UTC))
    if swept:
        logger.warning("已将 %d 个进程重启前遗留的进行中任务标记为失败", swept)
    settings = get_settings()
    if not settings.semantic_agent_verify_tls:
        logger.warning(
            "DESIGN_SEMANTIC_AGENT_VERIFY_TLS=false：已对外部智能体禁用 TLS 校验，"
            "仅允许在隔离测试环境使用。"
        )
    if settings.vision_agent_mode != "disabled" and not settings.vision_agent_verify_tls:
        logger.warning(
            "DESIGN_VISION_AGENT_VERIFY_TLS=false：已对外接视觉智能体禁用 TLS 校验，"
            "仅允许在隔离测试环境使用。"
        )
    if settings.api_token is None:
        logger.info("未设置 DESIGN_API_TOKEN，状态变更接口仅适合本机回环使用。")
    try:
        yield
    finally:
        await aclose_agent_clients()


app = FastAPI(
    title="Residential Design API",
    version="0.4.0",
    description="External semantic agent with deterministic clarification, geometry and validation.",
    lifespan=lifespan,
)

# CORS is disabled by default because the bundled web workbench is served from
# this same origin. Set DESIGN_CORS_ORIGINS to an explicit, comma-separated
# allow-list (e.g. "https://design.example.com") when the front-end is hosted
# elsewhere. Never use "*" together with DESIGN_API_TOKEN: credentialed
# cross-origin requests would leak the bearer token to any site.
_cors_origins = [
    origin.strip() for origin in get_settings().cors_origins.split(",") if origin.strip()
]
if _cors_origins:
    if "*" in _cors_origins and get_settings().api_token is not None:
        logger.warning(
            "DESIGN_CORS_ORIGINS 包含 *，但已启用 API 令牌；"
            "跨域调用方将无法携带凭据，请改为显式来源列表。"
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.middleware("http")
async def request_observability(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or f"req_{uuid4().hex[:16]}"
    started = time.perf_counter()
    token = get_settings().api_token
    if (
        token is not None
        and request.method not in {"GET", "HEAD", "OPTIONS"}
    ):
        supplied = request.headers.get("authorization", "")
        if not hmac.compare_digest(supplied, f"Bearer {token.get_secret_value()}"):
            return JSONResponse(
                status_code=401,
                content={"detail": "缺少或无效的 API 令牌"},
                headers={"X-Request-ID": request_id},
            )
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "未处理异常 %s %s request_id=%s", request.method, request.url.path, request_id
        )
        raise
    duration_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "%s %s -> %s %.1fms request_id=%s",
        request.method, request.url.path, response.status_code, duration_ms, request_id,
    )
    return response


@app.exception_handler(AgentConfigurationError)
async def agent_configuration_error_handler(
    request: Request, exc: AgentConfigurationError
) -> JSONResponse:
    logger.error("外接智能体配置错误 %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(AgentError)
async def agent_error_handler(
    request: Request, exc: AgentError
) -> JSONResponse:
    logger.error("外接智能体请求失败 %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=502, content={"detail": str(exc)})

WEB_ROOT = Path(__file__).parent / "web"
if WEB_ROOT.is_dir():
    app.mount("/assets", StaticFiles(directory=WEB_ROOT), name="assets")

DOWNLOADS_ROOT = Path("dist")
if DOWNLOADS_ROOT.is_dir():
    app.mount("/downloads", StaticFiles(directory=DOWNLOADS_ROOT), name="downloads")


@app.get("/", include_in_schema=False)
async def web_app() -> FileResponse:
    return FileResponse(WEB_ROOT / "index.html")


@app.get("/plugins", include_in_schema=False)
async def plugins_web_app() -> FileResponse:
    return FileResponse(WEB_ROOT / "plugins.html")


@app.get("/sw.js", include_in_schema=False)
async def service_worker() -> FileResponse:
    return FileResponse(
        WEB_ROOT / "sw.js",
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@app.get("/health")
async def health(store: SpecStore = Depends(get_store)) -> dict[str, object]:
    try:
        await asyncio.to_thread(store.list_projects, limit=1)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"数据库不可用: {exc}") from exc
    return {"status": "ok", "service": "residential-design", "database": "ok"}


@app.get("/v1/system/blender", response_model=BlenderSystemInfo)
async def blender_system_info(settings: Settings = Depends(get_settings)) -> BlenderSystemInfo:
    """Report the locally available native Blender worker without exposing secrets."""
    # Subprocess probes take up to ~10s; keep them off the event loop.
    return await asyncio.to_thread(blender_info, settings)


@app.get("/v1/system/blender-mcp")
async def blender_mcp_system_info() -> dict[str, object]:
    return blender_mcp_info()


@app.get("/v1/system/autocad")
async def autocad_system_info() -> dict[str, object]:
    # Executable discovery globs Program Files recursively; run off the loop.
    def discover() -> dict[str, object]:
        executable = find_autocad_executable()
        oda = find_oda_converter_executable()
        core = find_accoreconsole_executable()
        return {
            "executable": executable,
            "oda": oda,
            "core": core,
        }

    discovered = await asyncio.to_thread(discover)
    executable = discovered["executable"]
    oda = discovered["oda"]
    core = discovered["core"]
    core_usable = core is not None and "2013" not in str(core)
    return {
        "available": executable is not None,
        "executable": str(executable) if executable else None,
        "dxf_writer": "ezdxf",
        "dwg_converter": "oda" if oda else "autocad_core" if core_usable else None,
        "dwg_export_available": oda is not None or core_usable,
        "oda_executable": str(oda) if oda else None,
        "core_console": str(core) if core else None,
        "compatibility_warning": (
            "AutoCAD 2013 Core Console is disabled because it crashes on valid DXF input."
            if core is not None and not core_usable and oda is None
            else None
        ),
    }


@app.get("/v1/catalog/assets")
async def asset_catalog() -> dict[str, object]:
    return await asyncio.to_thread(load_asset_catalog)


@app.get("/v1/assets/real-products")
async def real_product_assets() -> dict[str, object]:
    """Render-gated view of the user-supplied real-product library.

    Only the workbench needs these fields; authorization evidence paths and
    reviewer identities stay on the backend.  Entries that are not approved
    remain listed with render_gate.eligible=false so the UI can explain why
    they are not rendered.
    """

    return await asyncio.to_thread(public_real_product_manifest)


# Runtime procedural approximations are local user assets. They are bound to
# catalog entries that match the same furniture class so the main WebGL
# workbench can display them without touching the bundled CC0 model library.
_PROCEDURAL_CATALOG_BINDINGS: dict[str, list[str]] = {
    "sofa": ["sofa_3seat_modern"],
    "bed": ["bed_queen_soft"],
    "table": ["dining_table_6"],
    "cabinet": ["tv_cabinet_1800"],
}


@app.get("/v1/assets/procedural")
async def procedural_asset_manifest() -> dict[str, object]:
    """Expose local llm-procedural GLB approximations for WebGL bindings.

    Only assets that have a valid model file on disk and complete dimensions
    are listed. Thumbnail data URLs stay out of this manifest; the workbench
    loads the model itself and optional preview from the dedicated endpoints.
    """
    settings = get_settings()
    library = UserAssetLibrary(settings.user_asset_path)
    result: list[dict[str, object]] = []
    for asset in await library.list():
        if not isinstance(asset, dict):
            continue
        spec = asset.get("spec")
        if not isinstance(spec, dict) or spec.get("kind") != "llm-procedural":
            continue
        asset_id = str(asset.get("id") or "")
        if not asset_id or _procedural_asset_file(asset, "model_file") is None:
            continue
        dims: dict[str, float] = {}
        for key in ("width_mm", "depth_mm", "height_mm"):
            try:
                dims[key] = float(asset.get(key) or 0)
            except (TypeError, ValueError):
                dims[key] = 0.0
        if not all(value > 0 for value in dims.values()):
            continue
        category = str(asset.get("category") or "")
        raw_bindings = spec.get("bind_catalog_ids")
        bindings = (
            [str(item) for item in raw_bindings if isinstance(item, str) and item]
            if isinstance(raw_bindings, list)
            else list(_PROCEDURAL_CATALOG_BINDINGS.get(category, []))
        )
        result.append(
            {
                "asset_id": asset_id,
                "name": str(asset.get("name") or asset_id),
                "category": category,
                "kind": "llm-procedural",
                "approximate": True,
                "provider": spec.get("provider"),
                "model": spec.get("model"),
                "deepseek_api_used": bool(spec.get("deepseek_api_used", False)),
                "needs_verification": bool(asset.get("needs_verification", True)),
                "width_mm": dims["width_mm"],
                "depth_mm": dims["depth_mm"],
                "height_mm": dims["height_mm"],
                "model_url": f"/v1/library/assets/{asset_id}/model",
                "preview_url": (
                    f"/v1/library/assets/{asset_id}/preview"
                    if _procedural_asset_file(asset, "preview_file") is not None
                    else None
                ),
                "bind_catalog_ids": bindings,
                "license": str(asset.get("license") or ""),
                "commercial_use": bool(asset.get("commercial_use", False)),
                "redistributable": bool(asset.get("redistributable", False)),
                "triangle_count": spec.get("triangle_count"),
                "measured_dimensions_mm": spec.get("measured_dimensions_mm"),
                "model_sha256": spec.get("model_sha256"),
            }
        )
    return {"assets": result, "total": len(result)}


@app.get("/v1/cases")
async def case_library() -> dict[str, object]:
    return await asyncio.to_thread(load_case_library)


@app.get("/v1/plugins", response_model=list[PluginManifest])
async def list_plugins() -> list[PluginManifest]:
    return get_plugin_registry().manifests()


@app.post("/v1/plugins/{plugin_id}/run", response_model=PluginRunResult)
async def run_plugin(plugin_id: str, request: PluginRunRequest) -> PluginRunResult:
    registry = get_plugin_registry()
    if registry.get(plugin_id) is None:
        raise HTTPException(status_code=404, detail=f"未知插件: {plugin_id}")
    return await registry.run(plugin_id, request, get_plugin_context())


@app.get("/v1/licenses/summary")
async def license_summary() -> dict[str, object]:
    return load_license_registry().summary()


@app.get("/v1/licenses/assets")
async def license_assets(
    kind: str | None = Query(default=None),
    commercial_only: bool = Query(default=False),
) -> dict[str, object]:
    registry = load_license_registry()
    entries = registry.list(kind)
    if commercial_only:
        entries = [entry for entry in entries if entry.commercial_use]
    return {
        "assets": [entry.to_dict() for entry in entries],
        "summary": registry.summary(),
    }


@app.get("/v1/assets/remote")
async def remote_assets(
    query: str | None = Query(default=None),
    category: str | None = Query(default=None),
) -> dict[str, object]:
    result = await get_plugin_registry().run(
        "licensed-asset-provider",
        PluginRunRequest(payload={"query": query or "", "category": category or ""}),
        get_plugin_context(),
    )
    return result.output


@app.get("/v1/library/assets")
async def list_library_assets(
    query: str | None = Query(default=None),
    category: str | None = Query(default=None),
) -> dict[str, object]:
    library = get_plugin_context().library
    assets = await library.list(query=query, category=category)
    return {"assets": assets, "total": len(assets)}


@app.post("/v1/library/assets")
async def add_library_asset(
    asset: dict[str, object] = Body(...),
) -> dict[str, object]:
    library = get_plugin_context().library
    try:
        saved = await library.add(asset)
    except (LicenseError, LibraryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"asset": saved}


@app.delete("/v1/library/assets/{asset_id}")
async def delete_library_asset(asset_id: str) -> dict[str, object]:
    library = get_plugin_context().library
    deleted = await library.delete(asset_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="本地家具库中没有该资产")
    return {"deleted": True, "asset_id": asset_id}


def _procedural_asset_file(asset: dict[str, object] | None, key: str) -> Path | None:
    if not isinstance(asset, dict):
        return None
    spec = asset.get("spec")
    if not isinstance(spec, dict) or spec.get("kind") != "llm-procedural":
        return None
    name = Path(str(spec.get(key) or "")).name
    if not name or name in {".", ".."}:
        return None
    root = procedural_model_root(get_settings())
    path = (root / name).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        return None
    return path


@app.get("/v1/library/assets/{asset_id}/model")
async def library_asset_model(asset_id: str) -> FileResponse:
    settings = get_settings()
    asset = await UserAssetLibrary(settings.user_asset_path).get(asset_id)
    path = _procedural_asset_file(asset, "model_file")
    if path is None:
        raise HTTPException(status_code=404, detail="该资产没有可下载的程序化 GLB 模型。")
    return FileResponse(path, media_type="model/gltf-binary", filename=f"{asset_id}.glb")


@app.get("/v1/library/assets/{asset_id}/preview")
async def library_asset_preview(asset_id: str) -> FileResponse:
    settings = get_settings()
    asset = await UserAssetLibrary(settings.user_asset_path).get(asset_id)
    path = _procedural_asset_file(asset, "preview_file")
    if path is None:
        raise HTTPException(status_code=404, detail="该资产没有程序化预览图。")
    return FileResponse(path, media_type="image/jpeg", filename=f"{asset_id}.jpg")


@app.get("/v1/library/assets/{asset_id}/design")
async def library_asset_design(asset_id: str) -> dict[str, object]:
    settings = get_settings()
    asset = await UserAssetLibrary(settings.user_asset_path).get(asset_id)
    path = _procedural_asset_file(asset, "design_file")
    if path is None:
        raise HTTPException(status_code=404, detail="该资产没有程序化设计记录。")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="程序化设计记录无法读取。") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=500, detail="程序化设计记录格式无效。")
    return payload


@app.get("/v1/system/update")
async def update_info(
    current: str = Query(default="0.0.0"),
    platform: str = Query(default="web"),
) -> dict[str, object]:
    settings = get_settings()
    try:
        manifest = load_update_manifest(settings.update_manifest_path)
    except Exception as exc:
        logger.error("更新清单无效: %s", exc)
        raise HTTPException(status_code=503, detail=f"更新清单无效: {exc}") from exc
    return check_update(manifest, current=current, platform=platform)


_IMAGE_MEDIA_TYPES = {
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
    "image/webp": b"RIFF",
}
MAX_FURNITURE_IMAGE_BYTES = 8 * 1024 * 1024


def _classify_furniture_image(filename: str, payload: bytes) -> str:
    for media_type, magic in _IMAGE_MEDIA_TYPES.items():
        is_webp_ok = media_type != "image/webp" or payload[8:12] == b"WEBP"
        if payload.startswith(magic) and is_webp_ok:
            return media_type
    raise HTTPException(
        status_code=422,
        detail=f"不支持的图片格式 {filename or '(未命名)'}；请上传 PNG / JPG / WEBP。",
    )


def _default_custom_placement(preview: ProjectPreview, width_mm: int, depth_mm: int) -> Point2D:
    living = next(
        (room for room in preview.render.rooms if room.type == "living_room"),
        None,
    )
    if living is not None:
        xs = [point.x_mm for point in living.boundary]
        ys = [point.y_mm for point in living.boundary]
        bounds = (min(xs), min(ys), max(xs), max(ys))
    else:
        bounds = (0, 0, preview.width_mm, preview.height_mm)
    spot = first_free_placement(
        preview.render.assets,
        width_mm=width_mm,
        depth_mm=depth_mm,
        room_bounds=bounds,
        margin_mm=300,
        slack_mm=0,
    )
    if spot is None:
        raise HTTPException(
            status_code=409,
            detail="客厅没有可容纳该尺寸家具的连续空位，请缩小尺寸或先移开家具。",
        )
    return spot


async def _extract_furniture_with_vision(
    settings: Settings,
    agent: SemanticAgent,
    image_data_url: str,
    *,
    width_mm: int,
    depth_mm: int,
    height_mm: int,
    vision_agent: VisionAgent | None = None,
) -> tuple[FurnitureExtraction, str]:
    if vision_agent is not None and vision_agent.available:
        try:
            analysis = await vision_agent.analyze_furniture_image(
                image_data_url,
                width_mm=width_mm,
                depth_mm=depth_mm,
                height_mm=height_mm,
            )
        except VisionAgentError as exc:
            logger.warning(
                "外接视觉智能体参考图解析失败（%s），回退确定性启发式: %s",
                exc.code,
                exc.public_message,
            )
            return heuristic_furniture_extraction(width_mm, depth_mm, height_mm), "heuristic"
        extraction = analysis.to_furniture_extraction(source_label=vision_agent.label)
        if extraction is None:
            logger.warning(
                "外接视觉智能体返回的类别 %s 无法映射为定制家具参数，回退确定性启发式",
                analysis.category,
            )
            return heuristic_furniture_extraction(width_mm, depth_mm, height_mm), "heuristic"
        return extraction, f"vision:{vision_agent.mode}"
    if settings.agent_mode == "mock":
        extraction = await agent.analyze_furniture_image(
            image_data_url, width_mm=width_mm, depth_mm=depth_mm, height_mm=height_mm
        )
        return extraction, "mock"
    if not settings.semantic_agent_vision_enabled:
        extraction = await agent.analyze_furniture_image(
            image_data_url, width_mm=width_mm, depth_mm=depth_mm, height_mm=height_mm
        )
        return extraction, "heuristic"
    try:
        extraction = await agent.analyze_furniture_image(
            image_data_url, width_mm=width_mm, depth_mm=depth_mm, height_mm=height_mm
        )
        return extraction, "agent"
    except AgentError as exc:
        logger.warning("外接智能体参考图解析失败，回退确定性启发式: %s", exc)
    return heuristic_furniture_extraction(width_mm, depth_mm, height_mm), "heuristic"


@app.post(
    "/v1/projects/{project_id}/furniture/custom",
    response_model=dict[str, object],
    status_code=201,
)
async def create_custom_furniture(
    project_id: str,
    width_mm: Annotated[int, Form(ge=300, le=5000)],
    depth_mm: Annotated[int, Form(ge=200, le=3000)],
    height_mm: Annotated[int, Form(ge=200, le=2600)],
    image: Annotated[UploadFile | None, File()] = None,
    name: Annotated[str | None, Form(max_length=40)] = None,
    agent: SemanticAgent = Depends(get_agent),
    vision_agent: VisionAgent = Depends(get_vision_agent),
    store: SpecStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Build a parametric furniture model from a client photo + dimensions."""
    try:
        preview = _build_project_preview(store, store.get(project_id).spec)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    image_data_url: str | None = None
    if image is not None and image.filename:
        payload = await image.read(MAX_FURNITURE_IMAGE_BYTES + 1)
        await image.close()
        if not payload:
            raise HTTPException(status_code=422, detail="上传的图片是空文件。")
        if len(payload) > MAX_FURNITURE_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="参考图不能超过 8 MB。")
        media_type = _classify_furniture_image(image.filename, payload)
        image_data_url = (
            f"data:{media_type};base64,{base64.b64encode(payload).decode('ascii')}"
        )
    if image_data_url is not None:
        extraction, extraction_source = await _extract_furniture_with_vision(
            settings, agent, image_data_url,
            width_mm=width_mm, depth_mm=depth_mm, height_mm=height_mm,
            vision_agent=vision_agent,
        )
    else:
        extraction = heuristic_furniture_extraction(width_mm, depth_mm, height_mm)
        extraction_source = "heuristic"
    placement = _default_custom_placement(preview, width_mm, depth_mm)
    params = {**extraction.model_dump(), "extraction_source": extraction_source}
    if extraction_source.startswith("vision:"):
        params["vision_provenance"] = {
            "mode": vision_agent.mode,
            "label": vision_agent.label,
            "model": vision_agent.model,
            "telemetry": current_vision_telemetry(),
        }
    record = await asyncio.to_thread(
        store.add_custom_furniture,
        project_id=project_id,
        identifier=f"cst_{uuid4().hex[:10]}",
        name=(name or extraction.style_label).strip() or "客户定制家具",
        category=extraction.category,
        width_mm=width_mm,
        depth_mm=depth_mm,
        height_mm=height_mm,
        position_x_mm=placement.x_mm,
        position_y_mm=placement.y_mm,
        params=params,
    )
    logger.info(
        "自定义家具已生成 project=%s id=%s category=%s source=%s",
        project_id, record["id"], extraction.category,
        "vision" if image_data_url else "heuristic",
    )
    return {**record, "extraction": extraction.model_dump()}


def _resolve_furniture_target(
    store: SpecStore, project_id: str, asset_id: str, preview: ProjectPreview
) -> tuple[bool, int, int, int]:
    """Return (is_custom, current_x_mm, current_y_mm, current_rotation_deg)."""
    if asset_id.startswith("custom_"):
        identifier = asset_id.removeprefix("custom_")
        record = next(
            (item for item in store.list_custom_furniture(project_id) if item["id"] == identifier),
            None,
        )
        if record is None:
            raise HTTPException(status_code=404, detail=f"定制家具 {asset_id} 不存在。")
        return True, int(record["position_x_mm"]), int(record["position_y_mm"]), int(record["rotation_deg"])
    asset = next(
        (item for item in preview.render.assets if item.id == asset_id),
        None,
    )
    if asset is None:
        raise HTTPException(status_code=404, detail=f"家具 {asset_id} 不在当前场景中。")
    return False, asset.position.x_mm, asset.position.y_mm, asset.rotation_deg % 360


def _validate_finish(finish_material_id: str) -> str:
    if finish_material_id.startswith("#"):
        return finish_material_id
    catalog = load_asset_catalog()
    if any(item["id"] == finish_material_id for item in catalog["materials"]):
        return finish_material_id
    raise HTTPException(
        status_code=422, detail=f"未知材质 {finish_material_id}；请从素材库材质中选择。"
    )


@app.patch("/v1/projects/{project_id}/furniture/{asset_id}/transform")
async def transform_project_furniture(
    project_id: str,
    asset_id: str,
    request: FurnitureTransformRequest,
    store: SpecStore = Depends(get_store),
) -> dict[str, object]:
    """Apply a drag/nudge/finish change as a persisted overlay."""
    try:
        preview = _build_project_preview(store, store.get(project_id).spec)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    is_custom, current_x, current_y, current_rotation = _resolve_furniture_target(
        store, project_id, asset_id, preview
    )
    next_x = request.position_x_mm if request.position_x_mm is not None else current_x
    next_y = request.position_y_mm if request.position_y_mm is not None else current_y
    next_x = max(60, min(preview.width_mm - 60, int(next_x)))
    next_y = max(60, min(preview.height_mm - 60, int(next_y)))
    rotation = request.rotation_deg
    if rotation is not None:
        rotation = int(rotation) % 360
    finish = (
        _validate_finish(request.finish_material_id)
        if request.finish_material_id
        else None
    )
    # Collision validation: moving/rotating a floor item into another one is
    # rejected server-side, so neither the viewport nor scripted clients can
    # create stacked furniture.
    target = next(
        (item for item in preview.render.assets if item.id == asset_id), None
    )
    if target is not None and (
        request.position_x_mm is not None
        or request.position_y_mm is not None
        or rotation is not None
    ):
        candidate = target.model_copy(
            update={
                "position": Point2D(x_mm=next_x, y_mm=next_y),
                "rotation_deg": rotation if rotation is not None else target.rotation_deg,
            }
        )
        conflict = find_asset_conflict(preview.render.assets, candidate)
        if conflict is not None:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "FOOTPRINT_CONFLICT",
                    "message": f"该位置与「{conflict.label}」重叠，请选择空位或使用微调逐步移动。",
                    "conflicts_with": conflict.id,
                },
            )
    changed_position = (
        request.position_x_mm is not None or request.position_y_mm is not None
    )
    if is_custom:
        if changed_position or rotation is not None:
            await asyncio.to_thread(
                store.move_custom_furniture,
                project_id,
                asset_id.removeprefix("custom_"),
                position_x_mm=next_x,
                position_y_mm=next_y,
                rotation_deg=rotation if rotation is not None else current_rotation,
            )
        # Custom furniture stores its own finish via a finish-only overlay row.
        if finish is not None:
            await asyncio.to_thread(
                store.upsert_furniture_overlay,
                project_id,
                asset_id,
                finish_material_id=finish,
            )
    else:
        # Catalog asset: persist every changed field. Custom pieces manage
        # their own coordinates in project_custom_furniture, so position and
        # rotation live there, not in the overlay.
        if changed_position or rotation is not None or finish is not None:
            await asyncio.to_thread(
                store.upsert_furniture_overlay,
                project_id,
                asset_id,
                position_x_mm=next_x if changed_position else None,
                position_y_mm=next_y if changed_position else None,
                rotation_deg=rotation,
                finish_material_id=finish,
            )
    return {
        "asset_id": asset_id,
        "position_x_mm": next_x,
        "position_y_mm": next_y,
        "rotation_deg": rotation if rotation is not None else current_rotation,
        "finish_material_id": finish,
    }


@app.delete("/v1/projects/{project_id}/furniture/{asset_id}/transform")
async def reset_project_furniture(
    project_id: str,
    asset_id: str,
    store: SpecStore = Depends(get_store),
) -> dict[str, bool]:
    try:
        cleared = await asyncio.to_thread(
            store.clear_furniture_overlay, project_id, asset_id
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"reset": cleared}


@app.post("/v1/projects/{project_id}/walls/finish")
async def set_wall_finish(
    project_id: str,
    request: WallFinishRequest,
    store: SpecStore = Depends(get_store),
) -> dict[str, str]:
    try:
        await asyncio.to_thread(
            store.upsert_furniture_overlay,
            project_id,
            "__wall__",
            wall_color_hex=request.color_hex.upper(),
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"wall_color_hex": request.color_hex.upper()}


# ---------------------------------------------------------------- quality --
# Deterministic aesthetic scoring, circulation checks, render-review-revise loop and design variants.


def _project_preview_or_404(store: SpecStore, project_id: str) -> ProjectPreview:
    try:
        record = store.get(project_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _build_project_preview(store, record.spec)


@app.get("/v1/projects/{project_id}/quality", response_model=QualityReport)
async def project_quality(
    project_id: str,
    store: SpecStore = Depends(get_store),
) -> QualityReport:
    preview = _project_preview_or_404(store, project_id)
    return QualityReport(
        project_id=project_id,
        spec_version=preview.spec_version,
        aesthetic=aesthetic_report(preview),
        findings=lifestyle_findings(preview),
    )


@app.post("/v1/projects/{project_id}/refine", response_model=RefineReport)
async def refine_project_layout(
    project_id: str,
    request: RefineRequest = RefineRequest(),
    store: SpecStore = Depends(get_store),
) -> RefineReport:
    """Review-revision loop: circulation findings -> collision-safe one-click fix -> re-scoring."""
    try:
        spec = store.get(project_id).spec
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    preview = _build_project_preview(store, spec)
    score_before = aesthetic_report(preview).score
    iterations: list[RefineIteration] = []
    applied = False
    for index in range(1, request.max_iterations + 1):
        fixes = plan_refine_fixes(preview)
        if not fixes:
            break
        changes: list[RefineChange] = []
        applied_positions: dict[str, tuple[int, int]] = {}
        for fix in fixes:
            asset = next((item for item in preview.render.assets if item.id == fix.asset_id), None)
            if asset is None:
                continue
            moved = asset.model_copy(update={"position": Point2D(x_mm=fix.x_mm, y_mm=fix.y_mm)})
            others = [item for item in preview.render.assets if item.id != fix.asset_id]
            if find_asset_conflict(others, moved) is not None:
                continue
            applied_positions[fix.asset_id] = (fix.x_mm, fix.y_mm)
            changes.append(RefineChange(asset_id=fix.asset_id, detail=fix.reason))
            if request.apply:
                store.upsert_furniture_overlay(
                    project_id,
                    fix.asset_id,
                    position_x_mm=fix.x_mm,
                    position_y_mm=fix.y_mm,
                )
        if not changes:
            break
        if request.apply:
            preview = _build_project_preview(store, spec)
        else:
            # Dry run: mirror the planned moves in memory so the rescore is honest.
            for asset_id, (x_mm, y_mm) in applied_positions.items():
                target = next(item for item in preview.render.assets if item.id == asset_id)
                target.position = Point2D(x_mm=x_mm, y_mm=y_mm)
        score_after = aesthetic_report(preview).score
        iterations.append(RefineIteration(
            iteration=index,
            score_before=score_before,
            score_after=score_after,
            changes=changes,
        ))
        applied = applied or request.apply
        score_before = score_after
        if score_after <= iterations[-1].score_before:
            break
    return RefineReport(
        project_id=project_id,
        spec_version=preview.spec_version,
        applied=applied,
        iterations=iterations,
        final_score=score_before,
        remaining_findings=lifestyle_findings(preview),
    )


def _variant_candidate_from_row(row: dict[str, object]) -> VariantCandidate:
    payload = row["payload"]
    assert isinstance(payload, dict)
    return VariantCandidate(
        variant_id=str(row["variant_id"]),
        style_id=str(row["style_id"]),
        label=str(row["label"]),
        description=str(payload.get("description", "")),
        wall_color_hex=str(payload.get("wall_color_hex") or "#F4F4F1"),
        score=float(row["score"]),
        components=list(payload.get("components") or []),
        asset_finishes=dict(payload.get("asset_finishes") or {}),
        asset_positions=dict(payload.get("asset_positions") or {}),
        floor_finish=str(payload.get("floor_finish") or "mat_oak"),
    )


@app.post("/v1/projects/{project_id}/variants", response_model=list[VariantCandidate])
async def generate_design_variants(
    project_id: str,
    store: SpecStore = Depends(get_store),
) -> list[VariantCandidate]:
    preview = _project_preview_or_404(store, project_id)
    candidates = build_variant_candidates(preview)
    store.replace_design_variants(
        project_id,
        [
            {
                "variant_id": candidate.variant_id,
                "spec_version": preview.spec_version,
                "style_id": candidate.style_id,
                "label": candidate.label,
                "score": candidate.score,
                "payload": {
                    "description": candidate.description,
                    "wall_color_hex": candidate.wall_color_hex,
                    "floor_finish": candidate.floor_finish,
                    "components": candidate.components,
                    "asset_finishes": candidate.asset_finishes,
                    "asset_positions": candidate.asset_positions,
                },
            }
            for candidate in candidates
        ],
    )
    return candidates


@app.get("/v1/projects/{project_id}/variants", response_model=list[VariantCandidate])
async def list_design_variants(
    project_id: str,
    store: SpecStore = Depends(get_store),
) -> list[VariantCandidate]:
    try:
        rows = store.list_design_variants(project_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [_variant_candidate_from_row(row) for row in rows]


@app.post("/v1/projects/{project_id}/variants/{variant_id}/apply")
async def apply_design_variant(
    project_id: str,
    variant_id: str,
    store: SpecStore = Depends(get_store),
) -> dict[str, object]:
    try:
        row = store.get_design_variant(project_id, variant_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail=f"方案候选 {variant_id} 不存在")
    payload = row["payload"]
    assert isinstance(payload, dict)
    wall_hex = payload.get("wall_color_hex")
    if wall_hex:
        store.upsert_furniture_overlay(project_id, "__wall__", wall_color_hex=str(wall_hex))
    finishes = dict(payload.get("asset_finishes") or {})
    for asset_id, material_id in finishes.items():
        store.upsert_furniture_overlay(project_id, str(asset_id), finish_material_id=str(material_id))
    positions = dict(payload.get("asset_positions") or {})
    for asset_id, position in positions.items():
        store.upsert_furniture_overlay(
            project_id,
            str(asset_id),
            position_x_mm=int(position[0]),
            position_y_mm=int(position[1]),
        )
    return {
        "applied": variant_id,
        "style_id": row["style_id"],
        "label": row["label"],
        "finishes": len(finishes),
        "moves": len(positions),
        "wall_color_hex": wall_hex,
    }


@app.get("/v1/knowledge/search")
async def design_knowledge_search(
    q: str = Query(default="", max_length=240),
    limit: int = Query(default=8, ge=1, le=30),
) -> dict[str, object]:
    entries = search_knowledge(q, limit=limit) if q.strip() else load_knowledge_entries()[:limit]
    return {"query": q, "count": len(entries), "entries": entries}


def _pagination(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> tuple[int, int]:
    return limit, offset


@app.get("/v1/projects", response_model=list[ProjectSummary])
async def list_projects(
    store: SpecStore = Depends(get_store),
    pagination: tuple[int, int] = Depends(_pagination),
) -> list[ProjectSummary]:
    limit, offset = pagination
    return store.list_projects(limit=limit, offset=offset)


@app.get("/v1/settings/meta")
async def settings_meta() -> dict[str, object]:
    return {
        "rule_fields": RULE_FIELDS,
        "operators": OPERATORS,
    }


@app.get("/v1/settings/rules")
async def list_custom_rules() -> dict[str, object]:
    return {
        "rules": get_user_config().list_rules(),
        "fields": RULE_FIELDS,
        "operators": OPERATORS,
    }


@app.post("/v1/settings/rules")
async def save_custom_rule(payload: CustomRuleInput) -> dict[str, object]:
    if payload.kind == "rule" and payload.field not in RULE_FIELDS:
        raise HTTPException(status_code=422, detail=f"不支持的规则字段: {payload.field}")
    if payload.kind == "rule" and payload.operator not in OPERATORS:
        raise HTTPException(status_code=422, detail=f"不支持的运算符: {payload.operator}")
    try:
        rule = get_user_config().save_rule(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"rule": rule, "rules": get_user_config().list_rules()}


@app.delete("/v1/settings/rules/{rule_id}")
async def delete_custom_rule(rule_id: str) -> dict[str, object]:
    get_user_config().delete_rule(rule_id)
    return {"rules": get_user_config().list_rules()}


@app.get("/v1/system/agent", response_model=AgentInfo)
async def agent_info(settings: Settings = Depends(get_settings)) -> AgentInfo:
    """Describe the configured external agent without exposing its API key."""
    if settings.agent_mode == "mock":
        return AgentInfo(
            mode="mock",
            source="mock",
            base_url=None,
            app_id=None,
            agent_label="MockSemanticAgent",
            credentials_available=True,
            vision_enabled=False,
        )
    try:
        require_agent_credentials(settings)
    except AgentConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return AgentInfo(
        mode="external",
        source=f"external-agent:{settings.semantic_agent_app_id}",
        base_url=settings.semantic_agent_base_url.rstrip("/"),
        app_id=settings.semantic_agent_app_id,
        agent_label=settings.semantic_agent_label,
        credentials_available=True,
        vision_enabled=settings.semantic_agent_vision_enabled,
    )


@app.post("/v1/system/agent/probe", response_model=AgentProbeResult)
async def agent_probe(settings: Settings = Depends(get_settings)) -> AgentProbeResult:
    """Round-trip one minimal semantic task through the external agent."""
    if settings.agent_mode == "mock":
        return AgentProbeResult(
            ok=True,
            source="mock",
            agent_label="MockSemanticAgent",
            response_excerpt="ok",
        )
    source = f"external-agent:{settings.semantic_agent_app_id}"
    label = settings.semantic_agent_label
    try:
        response = await get_agent().probe()
        telemetry = current_agent_telemetry()
        actual_source, actual_model = current_agent_usage(source, label)
        return AgentProbeResult(
            ok=response.lower() == "ok",
            source=actual_source or source,
            agent_label=actual_model or label,
            app_version=telemetry.get("app_version"),
            response_excerpt=response[:80],
        )
    except (AgentConfigurationError, AgentError) as exc:
        return AgentProbeResult(
            ok=False,
            source=source,
            agent_label=label,
            error=str(exc)[:300],
        )


@app.get("/v1/system/vision-agent", response_model=VisionAgentStatus)
async def vision_agent_info(settings: Settings = Depends(get_settings)) -> VisionAgentStatus:
    """Describe the independent external vision agent without exposing secrets.

    Always returns 200 with a read-only status: ``disabled`` (default),
    enabled-but-unconfigured, or available.  The API key is never echoed.
    """
    return build_vision_agent(settings).status()


@app.post("/v1/system/vision-agent/probe", response_model=VisionProbeResult)
async def vision_agent_probe(
    vision_agent: VisionAgent = Depends(get_vision_agent),
) -> VisionProbeResult:
    """Run one minimal, sanitised vision round-trip; upstream failures stay 200."""
    try:
        return await vision_agent.probe()
    except VisionAgentError as exc:
        return VisionProbeResult(
            ok=False,
            mode=vision_agent.mode,
            source=vision_agent.source,
            label=vision_agent.label,
            model=vision_agent.model,
            latency_ms=0,
            error_code=exc.code,
            error=exc.public_message[:300],
        )
    except Exception:
        logger.exception("视觉智能体探针内部错误")
        return VisionProbeResult(
            ok=False,
            mode=vision_agent.mode,
            source=vision_agent.source,
            label=vision_agent.label,
            model=vision_agent.model,
            latency_ms=None,
            error_code="internal_error",
            error="视觉智能体探针内部错误。",
        )


@app.post("/v1/projects/draft", response_model=DraftResponse)
async def draft_project(
    request: DraftRequest,
    settings: Settings = Depends(get_settings),
    agent: SemanticAgent = Depends(get_agent),
) -> DraftResponse:
    agent_source, agent_model = _configured_agent_identity(settings)
    try:
        return await create_draft(
            request.text,
            agent,
            agent_source=agent_source,
            agent_model=agent_model,
        )
    except AgentError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/v1/projects", response_model=DraftResponse, status_code=201)
async def create_project(
    request: DraftRequest,
    settings: Settings = Depends(get_settings),
    agent: SemanticAgent = Depends(get_agent),
    store: SpecStore = Depends(get_store),
) -> DraftResponse:
    agent_source, agent_model = _configured_agent_identity(settings)
    try:
        response = await create_draft(
            request.text,
            agent,
            agent_source=agent_source,
            agent_model=agent_model,
        )
        saved = store.save_initial(response)
        store.add_message(ProjectMessage(
            project_id=saved.spec.project_id,
            sequence=1,
            role=MessageRole.USER,
            content=request.text,
            spec_version=1,
        ))
        store.add_message(ProjectMessage(
            project_id=saved.spec.project_id,
            sequence=1,
            role=MessageRole.ASSISTANT,
            content=_assistant_summary(saved),
            spec_version=1,
        ))
        return saved
    except AgentError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except StoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Brand sourcing (v0.4.0, additive): public product snapshot search, optional
# external search connector and modelling-request registration.  None of the
# existing routes above are changed; these endpoints never generate 3D models.
# ---------------------------------------------------------------------------


def get_sourcing_settings() -> sourcing_service.SourcingSettings:
    """Read DESIGN_SOURCING_* / provider settings from the environment/.env."""
    try:
        return sourcing_service.SourcingSettings()
    except Exception as exc:
        message = sourcing_service.redact_secrets(f"Sourcing 配置无效: {exc}")
        raise HTTPException(status_code=503, detail=message) from exc


@app.exception_handler(RequestValidationError)
async def sourcing_request_validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Sourcing routes report invalid input as 400; every other route keeps 422."""
    if request.url.path.startswith("/v1/sourcing/"):
        return JSONResponse(status_code=400, content={"detail": jsonable_encoder(exc.errors())})
    return await request_validation_exception_handler(request, exc)


@app.get("/v1/sourcing/catalog", response_model=sourcing_service.BrandCatalog)
async def sourcing_catalog(
    settings: sourcing_service.SourcingSettings = Depends(get_sourcing_settings),
) -> sourcing_service.BrandCatalog:
    """Read-only bundled seed catalogue (public search snapshot, not licensed assets)."""
    try:
        return await asyncio.to_thread(
            sourcing_service.load_brand_catalog, settings.sourcing_catalog_path
        )
    except sourcing_service.SourcingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/sourcing/search", response_model=list[sourcing_service.ProductCandidate])
async def sourcing_search(
    query: sourcing_service.SourcingQuery,
    settings: sourcing_service.SourcingSettings = Depends(get_sourcing_settings),
) -> list[sourcing_service.ProductCandidate]:
    """Search local seed + optional configured external connector; returns candidates only."""
    try:
        return await sourcing_service.search_candidates(
            query, connector=None, settings=settings
        )
    except sourcing_service.SourcingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post(
    "/v1/sourcing/model-requests",
    response_model=sourcing_service.ModelingRequest,
)
async def create_sourcing_model_request(
    payload: sourcing_service.ModelingRequestCreate,
    settings: sourcing_service.SourcingSettings = Depends(get_sourcing_settings),
) -> sourcing_service.ModelingRequest:
    """Register a modelling request for a seed candidate_id or an inline candidate."""
    try:
        candidate = payload.candidate
        if payload.candidate_id:
            catalog = await asyncio.to_thread(
                sourcing_service.load_brand_catalog, settings.sourcing_catalog_path
            )
            candidate = catalog.by_id(payload.candidate_id)
            if candidate is None:
                raise HTTPException(
                    status_code=404, detail=f"未找到候选商品: {payload.candidate_id}"
                )
        if candidate is None:
            raise HTTPException(status_code=400, detail="candidate_id 与 candidate 必须且只能提供一个。")
        return await asyncio.to_thread(
            sourcing_service.create_modeling_request, candidate, settings
        )
    except sourcing_service.SourcingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get(
    "/v1/sourcing/model-requests",
    response_model=list[sourcing_service.ModelingRequest],
)
async def list_sourcing_model_requests(
    candidate_id: str | None = Query(default=None),
    status: Literal["queued", "needs_provider", "processing", "ready", "failed"] | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    settings: sourcing_service.SourcingSettings = Depends(get_sourcing_settings),
) -> list[sourcing_service.ModelingRequest]:
    """List persisted modelling requests (newest first); never returns secrets."""
    try:
        store = sourcing_service.ModelingRequestStore(settings.sourcing_request_store_path)
        return await asyncio.to_thread(
            store.list, candidate_id=candidate_id, status=status, limit=limit
        )
    except sourcing_service.SourcingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/projects/validate", response_model=ValidationResult)
async def validate_project(spec: ProjectSpec) -> ValidationResult:
    return validate_spec(spec)


@app.patch("/v1/projects/{project_id}")
async def rename_project(
    project_id: str,
    name: str = Body(..., embed=True, min_length=1, max_length=120),
    store: SpecStore = Depends(get_store),
) -> dict[str, object]:
    try:
        store.rename_project(project_id, name)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"project_id": project_id, "name": name.strip()}


@app.delete("/v1/projects/{project_id}")
async def delete_project(
    project_id: str,
    store: SpecStore = Depends(get_store),
) -> dict[str, object]:
    try:
        store.delete_project(project_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": True, "project_id": project_id}


@app.get("/v1/projects/{project_id}", response_model=DraftResponse)
async def get_project(
    project_id: str,
    version: int | None = Query(default=None, ge=1),
    store: SpecStore = Depends(get_store),
) -> DraftResponse:
    try:
        response = store.get(project_id, version)
        validation = validate_spec(response.spec)
        try:
            messages = store.list_messages(project_id, limit=500)
            last_user = next(
                (message for message in reversed(messages) if message.role == "user"),
                None,
            )
            if last_user is not None:
                guard = guard_intent(IntentResult(), response.spec, text=last_user.content)
                validation = merge_guard_validation(validation, guard)
        except ProjectNotFoundError:
            pass
        return response.model_copy(update={"validation": validation})
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/projects/{project_id}/messages", response_model=list[ProjectMessage])
async def list_project_messages(
    project_id: str,
    store: SpecStore = Depends(get_store),
    pagination: tuple[int, int] = Depends(_pagination),
) -> list[ProjectMessage]:
    limit, offset = pagination
    try:
        return store.list_messages(project_id, limit=limit, offset=offset)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/projects/{project_id}/memory", response_model=list[ProjectMemory])
async def list_project_memory(project_id: str, store: SpecStore = Depends(get_store)) -> list[ProjectMemory]:
    try:
        return store.list_memories(project_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/projects/{project_id}/preview", response_model=ProjectPreview)
async def get_project_preview(project_id: str, store: SpecStore = Depends(get_store)) -> ProjectPreview:
    try:
        return _build_project_preview(store, store.get(project_id).spec)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/projects/{project_id}/workflow", response_model=ProjectWorkflow)
async def get_project_workflow(
    project_id: str,
    store: SpecStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> ProjectWorkflow:
    try:
        return _build_project_workflow(store, store.get(project_id).spec, settings)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/projects/{project_id}/blender/render", response_model=BlenderRenderResult)
async def render_project_blender(
    project_id: str,
    render_options: BlenderRenderRequest = BlenderRenderRequest(),
    settings: Settings = Depends(get_settings),
    store: SpecStore = Depends(get_store),
) -> BlenderRenderResult:
    try:
        preview = _build_project_preview(store, store.get(project_id).spec)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    output_root = settings.database_path.resolve().parent / "blender"
    result = await render_preview(preview, settings, output_root, render_options)
    if not result.ok:
        return result
    images = [
        image.model_copy(
            update={
                "download_url": (
                    f"/v1/projects/{project_id}/blender/renders/"
                    f"v{preview.spec_version}/{Path(image.path).name}"
                )
            }
        )
        for image in result.images
    ]
    return result.model_copy(update={"images": images})


def _scan_render_version(
    root: Path,
    version: int,
    project_id: str,
    camera_views: list,
) -> list[dict[str, str]]:
    """List rendered images in one version directory (filesystem is the archive)."""
    images: list[dict[str, str]] = []
    seen: set[Path] = set()
    if not root.is_dir():
        return images
    for index, view in enumerate(camera_views):
        path = root / ("render.png" if index == 0 else f"render-{view.id}.png")
        if not path.is_file():
            continue
        seen.add(path)
        images.append(
            {
                "id": view.id,
                "label": view.label,
                "download_url": f"/v1/projects/{project_id}/blender/renders/v{version}/{path.name}",
            }
        )
    for path in sorted(root.glob("render*.png")):
        if not path.is_file() or path in seen:
            continue
        profile = path.stem.removeprefix("render-")
        view = camera_views[0] if camera_views else None
        for candidate in sorted(camera_views, key=lambda item: len(item.id), reverse=True):
            suffix = f"-{candidate.id}"
            if profile.endswith(suffix):
                profile = profile[: -len(suffix)]
                view = candidate
                break
        if path.name == "render.png" and view is None:
            view_id = "render"
            label = "主视角"
        else:
            view_id = f"{profile}:{view.id if view else 'camera'}"
            label = f"{_render_profile_label(profile)} · {view.label if view else '效果图'}"
        images.append(
            {
                "id": view_id,
                "label": label,
                "download_url": f"/v1/projects/{project_id}/blender/renders/v{version}/{path.name}",
            }
        )
    return images


@app.get("/v1/projects/{project_id}/blender/renders")
async def list_project_blender_renders(
    project_id: str,
    store: SpecStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    try:
        current = store.get(project_id)
        version = current.spec.spec_version
        preview = _build_project_preview(store, current.spec)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    base = settings.database_path.resolve().parent / "blender" / project_id
    root = base / f"v{version}"
    images = _scan_render_version(
        root, version, project_id, preview.render.camera_views
    )
    # Archive: every version directory that holds renders, so clients can
    # compare any two spec versions without re-rendering.
    versions: list[dict[str, object]] = []
    for vdir in sorted(base.glob("v*"), key=lambda item: item.name):
        try:
            archived_version = int(vdir.name.removeprefix("v"))
        except ValueError:
            continue
        if archived_version == version:
            continue
        archived_images = _scan_render_version(
            vdir, archived_version, project_id, preview.render.camera_views
        )
        if archived_images:
            stamps = [
                item.stat().st_mtime
                for item in vdir.glob("render*.png")
                if item.is_file()
            ]
            rendered_at = datetime.fromtimestamp(
                max(stamps) if stamps else vdir.stat().st_mtime, tz=UTC
            ).isoformat()
            versions.append(
                {
                    "spec_version": archived_version,
                    "rendered_at": rendered_at,
                    "images": archived_images,
                }
            )
    versions.sort(key=lambda item: int(item["spec_version"]), reverse=True)
    return {
        "project_id": project_id,
        "spec_version": version,
        "images": images,
        "versions": versions,
    }


def _render_profile_label(profile: str) -> str:
    parts = profile.split("-")
    if len(parts) != 5:
        return profile
    weather, quality, walls, slab, lights = parts
    light_labels = [
        label
        for flag, label in zip(lights, ("自然光", "基础照明", "重点照明"), strict=True)
        if flag != "0"
    ]
    return " · ".join(
        (
            {"sunny": "晴天", "cloudy": "阴天", "rainy": "雨天", "night": "夜间"}.get(weather, weather),
            {"standard": "标准", "final": "最终"}.get(quality, quality),
            "墙体透视" if walls == "xray" else "墙体不透视",
            "完整楼板" if slab == "slab" else "移走楼板",
            "/".join(light_labels) or "灯光全关",
        )
    )


@app.get("/v1/projects/{project_id}/blender/renders/v{spec_version}/{filename}")
async def download_project_blender_render(
    project_id: str,
    spec_version: int,
    filename: str,
    store: SpecStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
):
    try:
        store.get(project_id, spec_version)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if Path(filename).name != filename or not filename.casefold().endswith(".png"):
        raise HTTPException(status_code=400, detail="Invalid render filename")
    root = (settings.database_path.resolve().parent / "blender" / project_id / f"v{spec_version}").resolve()
    path = (root / filename).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(status_code=404, detail="Render image not found")
    return FileResponse(path, media_type="image/png", filename=filename)


@app.post("/v1/projects/{project_id}/blender/mcp/render", response_model=BlenderRenderResult)
async def render_project_blender_mcp(
    project_id: str,
    settings: Settings = Depends(get_settings),
    store: SpecStore = Depends(get_store),
) -> BlenderRenderResult:
    try:
        preview = _build_project_preview(store, store.get(project_id).spec)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    # Keep MCP subprocess paths ASCII-safe on Windows; the regular native
    # worker still uses the project runtime directory.
    output_root = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "ResidentialDesign" / "blender-mcp"
    try:
        executable = find_blender_executable(settings)
        return await asyncio.to_thread(render_via_mcp, preview, output_root, executable)
    except Exception as exc:
        logger.exception(
            "Blend-MCP 渲染失败 project=%s v%s", preview.project_id, preview.spec_version
        )
        return BlenderRenderResult(
            ok=False, project_id=preview.project_id, spec_version=preview.spec_version,
            error=f"Blend-MCP call failed: {exc}",
        )


@app.post("/v1/projects/{project_id}/autocad/export", response_model=CadExportResult)
async def export_project_autocad(
    project_id: str,
    open_document: bool = Query(default=False),
    settings: Settings = Depends(get_settings),
    store: SpecStore = Depends(get_store),
) -> CadExportResult:
    try:
        preview = _build_project_preview(store, store.get(project_id).spec)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    path = await export_dxf(preview, settings.database_path.resolve().parent / "autocad")
    opened = False
    autocad_path = None
    if open_document:
        opened_result = await open_in_autocad(path)
        opened = bool(opened_result.get("ok"))
        autocad_path = opened_result.get("executable")
        if not opened:
            return CadExportResult(project_id=project_id, spec_version=preview.spec_version, ok=False, dxf_path=str(path), error=str(opened_result.get("error")))
    return CadExportResult(project_id=project_id, spec_version=preview.spec_version, ok=True, dxf_path=str(path), autocad_executable=autocad_path, opened=opened)


@app.post(
    "/v1/projects/{project_id}/files",
    response_model=ProjectDrawingFile,
    status_code=201,
)
async def upload_project_drawing_file(
    project_id: str,
    file: Annotated[UploadFile, File(...)],
    discipline: Annotated[
        Literal["floor_plan", "construction_plan", "reference_render"], Form(...)
    ],
    settings: Settings = Depends(get_settings),
    store: SpecStore = Depends(get_store),
) -> ProjectDrawingFile:
    try:
        store.get(project_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    original_name = Path(file.filename or "").name.strip()
    if not original_name or original_name in {".", ".."}:
        raise HTTPException(status_code=422, detail="文件名无效。")
    payload = await file.read(52_428_801)
    await file.close()
    if not payload:
        raise HTTPException(status_code=422, detail="不能上传空文件。")
    if len(payload) > 52_428_800:
        raise HTTPException(status_code=413, detail="单个图纸文件不能超过 50 MB。")
    try:
        kind, media_type, extension = _classify_drawing_upload(original_name, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    digest = hashlib.sha256(payload).hexdigest()
    record = ProjectDrawingFile(
        project_id=project_id,
        original_name=original_name,
        kind=kind,
        discipline=discipline,
        media_type=media_type,
        size_bytes=len(payload),
        sha256=digest,
        download_url=f"/v1/projects/{project_id}/files/pending/download",
    )
    record = record.model_copy(
        update={
            "download_url": f"/v1/projects/{project_id}/files/{record.id}/download"
        }
    )
    storage_path = _asset_root(settings) / "uploads" / project_id / f"{record.id}{extension}"
    storage_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = storage_path.with_suffix(storage_path.suffix + ".part")
    try:
        await asyncio.to_thread(temporary_path.write_bytes, payload)
        temporary_path.replace(storage_path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise
    try:
        return store.add_drawing_file(record, storage_path)
    except StoreError as exc:
        storage_path.unlink(missing_ok=True)
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get(
    "/v1/projects/{project_id}/files",
    response_model=list[ProjectDrawingFile],
)
async def list_project_drawing_files(
    project_id: str,
    store: SpecStore = Depends(get_store),
    pagination: tuple[int, int] = Depends(_pagination),
) -> list[ProjectDrawingFile]:
    limit, offset = pagination
    try:
        return store.list_drawing_files(project_id, limit=limit, offset=offset)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/projects/{project_id}/files/{file_id}/download")
async def download_project_drawing_file(
    project_id: str,
    file_id: str,
    store: SpecStore = Depends(get_store),
):
    try:
        record, storage_path = store.get_drawing_file(project_id, file_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not storage_path.is_file():
        raise HTTPException(status_code=410, detail="图纸文件已不在存储位置。")
    return FileResponse(
        storage_path,
        media_type=record.media_type,
        filename=record.original_name,
    )


@app.get(
    "/v1/projects/{project_id}/cad-ingestions",
    response_model=list[CadIngestion],
)
async def list_project_cad_ingestions(
    project_id: str,
    store: SpecStore = Depends(get_store),
    pagination: tuple[int, int] = Depends(_pagination),
) -> list[CadIngestion]:
    limit, offset = pagination
    try:
        return store.list_cad_ingestions(project_id, limit=limit, offset=offset)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post(
    "/v1/projects/{project_id}/files/{file_id}/cad-ingestions",
    response_model=CadIngestion,
    status_code=201,
)
async def create_project_cad_ingestion(
    project_id: str,
    file_id: str,
    settings: Settings = Depends(get_settings),
    agent: SemanticAgent = Depends(get_agent),
    store: SpecStore = Depends(get_store),
) -> CadIngestion:
    try:
        record, source_path = store.get_drawing_file(project_id, file_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if record.kind != "dwg":
        raise HTTPException(status_code=422, detail="当前解析链仅接受 DWG 图纸。")
    previous = store.get_cad_ingestion_for_file(project_id, file_id)
    if previous is not None and previous[0].status == "confirmed":
        raise HTTPException(status_code=409, detail="该 DWG 已确认采用，不能覆盖其解析记录。")
    ingestion_id = f"cad_{uuid4().hex}"
    output_dir = (
        _asset_root(settings)
        / "cad-ingestions"
        / project_id
        / file_id
        / ingestion_id
    )
    try:
        parsed = await asyncio.to_thread(
            parse_dwg,
            record,
            source_path,
            output_dir,
            ingestion_id=ingestion_id,
        )
        image_data_urls = await asyncio.to_thread(candidate_image_data_urls, parsed)
        semantic = await agent.analyze_cad(parsed.semantic_manifest, image_data_urls)
        actual_source, actual_model = current_agent_usage(None, None)
        if settings.agent_mode == "mock":
            actual_source, actual_model = "mock", "mock-cad-semantic-v1"
        scene_ir = apply_semantic_result(parsed.scene_ir, semantic)
        ir_path = await asyncio.to_thread(
            write_scene_ir, scene_ir, output_dir / "scene-ir.json"
        )
        ingestion = parsed.ingestion.model_copy(
            update={
                "status": "ready",
                "semantic": semantic,
                "provider_source": actual_source or _configured_agent_identity(settings)[0],
                "model": actual_model or _configured_agent_identity(settings)[1],
                "updated_at": datetime.now(UTC),
            }
        )
        return store.upsert_cad_ingestion(
            ingestion, parsed.dxf_path, ir_path
        )
    except AgentError as exc:
        raise HTTPException(status_code=502, detail=f"CAD 语义智能体解析失败：{exc}") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get(
    "/v1/projects/{project_id}/cad-ingestions/{ingestion_id}/candidates/{candidate_id}/preview"
)
async def get_cad_candidate_preview(
    project_id: str,
    ingestion_id: str,
    candidate_id: str,
    store: SpecStore = Depends(get_store),
):
    try:
        ingestion, _dxf_path, ir_path = store.get_cad_ingestion(
            project_id, ingestion_id
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if candidate_id not in {candidate.id for candidate in ingestion.candidates}:
        raise HTTPException(status_code=404, detail="CAD candidate not found")
    preview_path = ir_path.parent / f"{candidate_id}.png"
    if not preview_path.is_file():
        raise HTTPException(status_code=410, detail="候选预览文件已不存在。")
    return FileResponse(preview_path, media_type="image/png")


@app.post(
    "/v1/projects/{project_id}/cad-ingestions/{ingestion_id}/confirm",
    response_model=DraftResponse,
)
async def confirm_project_cad_ingestion(
    project_id: str,
    ingestion_id: str,
    request: CadIngestionConfirmRequest,
    store: SpecStore = Depends(get_store),
) -> DraftResponse:
    try:
        current = store.get(project_id)
        if current.spec.spec_version != request.base_spec_version:
            raise VersionConflictError(
                expected=request.base_spec_version,
                actual=current.spec.spec_version,
            )
        ingestion, _dxf_path, ir_path = store.get_cad_ingestion(
            project_id, ingestion_id
        )
        if ingestion.status not in {"ready", "confirmed"}:
            raise StoreError("CAD ingestion is not ready for confirmation")
        scene_ir = read_scene_ir(ir_path)
        scene_candidate(scene_ir, request.candidate_id)
        binding = CadImportBinding(
            ingestion_id=ingestion.id,
            file_id=ingestion.file_id,
            source_sha256=ingestion.source_sha256,
            candidate_id=request.candidate_id,
            semantic_model=ingestion.model or "unknown",
        )
        imports = [
            item for item in current.spec.cad_imports if item.file_id != ingestion.file_id
        ]
        imports.append(binding)
        spec = current.spec.model_copy(
            update={
                "spec_version": current.spec.spec_version + 1,
                "parent_version": current.spec.spec_version,
                "change_reason": f"confirm_cad_import:{ingestion.id}:{request.candidate_id}",
                "cad_imports": imports,
                "created_at": datetime.now(UTC),
            }
        )
        validation = validate_spec(spec)
        response = DraftResponse(
            spec=spec,
            questions=select_questions(spec),
            validation=validation,
            provider_source=ingestion.provider_source or "cad-import",
            model=ingestion.model or "cad-semantic",
        )
        confirmed = ingestion.model_copy(
            update={
                "status": "confirmed",
                "confirmed_candidate_id": request.candidate_id,
                "updated_at": datetime.now(UTC),
            }
        )
        store.update_cad_ingestion(confirmed)
        try:
            return store.append(response, expected_latest_version=request.base_spec_version)
        except (StoreError, ProjectNotFoundError):
            # The spec append failed (e.g. concurrent writer bumped the
            # version); revert the confirmation so preview state and spec
            # versions stay consistent instead of a confirmed CAD that no
            # spec version references.
            reverted = ingestion.model_copy(
                update={"status": "ready", "confirmed_candidate_id": None,
                        "updated_at": datetime.now(UTC)}
            )
            try:
                store.update_cad_ingestion(reverted)
            except StoreError as revert_error:
                logger.error(
                    "CAD 确认回滚失败 (project=%s ingestion=%s): %s",
                    project_id, ingestion.id, revert_error,
                )
            raise
    except KeyError as exc:
        raise HTTPException(status_code=422, detail="候选视口不存在。") from exc
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except VersionConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "SPEC_VERSION_CONFLICT",
                "expected": exc.expected,
                "actual": exc.actual,
            },
        ) from exc
    except StoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post(
    "/v1/projects/{project_id}/exports",
    response_model=DrawingExportArtifact,
    status_code=201,
)
async def create_project_drawing_export(
    project_id: str,
    request: DrawingExportRequest,
    settings: Settings = Depends(get_settings),
    store: SpecStore = Depends(get_store),
) -> DrawingExportArtifact:
    try:
        response = store.get(project_id)
        summary = next(
            project for project in store.list_projects() if project.project_id == project_id
        )
    except StopIteration as exc:
        raise HTTPException(status_code=404, detail=f"项目 {project_id} 不存在") from exc
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    drawing_files = store.list_drawing_files(project_id)
    if any(item.kind == "dwg" for item in drawing_files) and not response.spec.cad_imports:
        raise HTTPException(
            status_code=409,
            detail="项目包含 DWG，但尚未确认 CAD 解析候选；为防止导出回退示例，正式导出已阻止。",
        )
    preview = _build_project_preview(store, response.spec)
    artifact = DrawingExportArtifact(
        project_id=project_id,
        spec_version=preview.spec_version,
        format=request.format,
        filename=f"{summary.name}_A3平面图.{request.format}",
        size_bytes=1,
        scale="pending",
        download_url=f"/v1/projects/{project_id}/exports/pending/download",
    )
    artifact = artifact.model_copy(
        update={
            "download_url": f"/v1/projects/{project_id}/exports/{artifact.id}/download"
        }
    )
    output_dir = (
        _asset_root(settings)
        / "exports"
        / project_id
        / f"v{preview.spec_version}"
        / artifact.id
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        if request.format == "pdf":
            output_path, scale = await asyncio.to_thread(
                build_a3_pdf,
                preview,
                output_dir / "A3-floor-plan.pdf",
                summary.name,
            )
        else:
            dxf_path, scale = await asyncio.to_thread(
                build_a3_dxf,
                preview,
                output_dir / "A3-floor-plan.dxf",
                summary.name,
            )
            if request.format == "dwg":
                output_path = await asyncio.to_thread(
                    convert_dxf_to_dwg,
                    dxf_path,
                    output_dir / "A3-floor-plan.dwg",
                )
            else:
                output_path = dxf_path
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    artifact = artifact.model_copy(
        update={
            "size_bytes": output_path.stat().st_size,
            "scale": f"1:{scale}",
        }
    )
    return store.add_drawing_export(artifact, output_path)


@app.get(
    "/v1/projects/{project_id}/exports",
    response_model=list[DrawingExportArtifact],
)
async def list_project_drawing_exports(
    project_id: str,
    store: SpecStore = Depends(get_store),
    pagination: tuple[int, int] = Depends(_pagination),
) -> list[DrawingExportArtifact]:
    limit, offset = pagination
    try:
        return store.list_drawing_exports(project_id, limit=limit, offset=offset)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/projects/{project_id}/exports/{export_id}/download")
async def download_project_drawing_export(
    project_id: str,
    export_id: str,
    store: SpecStore = Depends(get_store),
):
    try:
        artifact, storage_path = store.get_drawing_export(project_id, export_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not storage_path.is_file():
        raise HTTPException(status_code=410, detail="导出文件已不在存储位置。")
    media_type = {
        "pdf": "application/pdf",
        "dwg": "application/acad",
        "dxf": "application/dxf",
    }[artifact.format]
    return FileResponse(
        storage_path,
        media_type=media_type,
        filename=artifact.filename,
    )


@app.post("/v1/projects/{project_id}/messages", response_model=ProjectMessageResponse)
async def post_project_message(
    project_id: str,
    request: ProjectMessageRequest,
    settings: Settings = Depends(get_settings),
    agent: SemanticAgent = Depends(get_agent),
    store: SpecStore = Depends(get_store),
) -> ProjectMessageResponse:
    try:
        current = store.get(project_id)
        if current.spec.spec_version != request.base_spec_version:
            raise VersionConflictError(expected=request.base_spec_version, actual=current.spec.spec_version)
        agent_source, agent_model = _configured_agent_identity(settings)
        intent = await agent.extract(request.text)
        actual_source, actual_model = current_agent_usage(agent_source, agent_model)
        updated = update_spec(
            current,
            request.text,
            intent,
            agent_source=actual_source or agent_source,
            agent_model=actual_model or agent_model,
        )
        saved = (
            updated
            if updated.spec.spec_version == current.spec.spec_version
            else store.append(updated, expected_latest_version=request.base_spec_version)
        )
        user_message = store.add_message(ProjectMessage(project_id=project_id, sequence=1, role=MessageRole.USER, content=request.text, spec_version=saved.spec.spec_version))
        scene_preview = _build_project_preview(store, saved.spec)
        try:
            assistant_text = await agent.compose_reply(
                request.text,
                _assistant_reply_context(saved, scene_preview, intent, request.text),
            )
        except AgentError as exc:
            logger.warning(
                "外接智能体回复生成失败，降级为确定性摘要 (project=%s): %s",
                project_id, exc,
            )
            assistant_text = "外接智能体回复暂不可用，以下为确定性摘要。\n" + _assistant_summary(saved, scene_preview)
        guard_prefix = _guard_reply_prefix(saved.validation)
        if guard_prefix and "本轮有超出可执行范围的修改" not in assistant_text:
            assistant_text = guard_prefix + "\n\n" + assistant_text
        assistant_message = store.add_message(ProjectMessage(project_id=project_id, sequence=1, role=MessageRole.ASSISTANT, content=assistant_text, spec_version=saved.spec.spec_version))
        return ProjectMessageResponse(project=saved, user_message=user_message, assistant_message=assistant_message)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except VersionConflictError as exc:
        raise HTTPException(status_code=409, detail={"code": "SPEC_VERSION_CONFLICT", "expected": exc.expected, "actual": exc.actual}) from exc
    except AgentError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _guard_messages(validation: ValidationResult) -> list[str]:
    return [
        finding.message
        for finding in validation.findings
        if finding.rule_id.startswith("GUARD.")
        and finding.outcome.value == "fail"
    ]


def _guard_reply_prefix(validation: ValidationResult) -> str:
    messages = _guard_messages(validation)
    if not messages:
        return ""
    return (
        "本轮有超出可执行范围的修改，已保持原值、未写入规格：\n"
        + "\n".join(f"- {message}" for message in messages)
        + "\n请按上面的范围调整；其余可执行部分仍已编译。"
    )


_CATEGORY_LABELS = {
    "sofa": "沙发",
    "bed": "床",
    "table": "桌几",
    "dining_table": "餐桌",
    "coffee_table": "茶几",
    "tv_cabinet": "电视柜",
    "tv": "电视",
    "ac": "空调",
    "refrigerator": "冰箱",
    "washing_machine": "洗衣机",
    "robot_vacuum_dock": "扫地机器人基座",
    "cabinet": "柜体",
    "chair": "单椅",
    "table_lamp": "台灯",
    "entry_door": "入户门",
    "toilet": "马桶",
    "bath_vanity": "浴室柜",
    "kitchen_base": "厨房地柜",
}


def _category_label(category: str) -> str:
    return _CATEGORY_LABELS.get(category, category)


def _assistant_summary(
    response: DraftResponse,
    preview: ProjectPreview | None = None,
) -> str:
    object_changes = list(
        dict.fromkeys(_category_label(item.category) for item in response.spec.object_intents)
    )
    change_text = "、".join(object_changes[:8]) if object_changes else "现有项目条件"
    lines = [
        f"已将本轮关于{change_text}的需求合并至当前方案，并完成确定性重编译。"
    ]
    guard_messages = _guard_messages(response.validation)
    if guard_messages:
        lines.insert(
            0,
            "本轮有超出可执行范围的修改，已保持原值、未写入规格：\n"
            + "\n".join(f"- {message}" for message in guard_messages),
        )
    if preview is not None:
        eligible_openings = [
            opening
            for opening in preview.construction.openings
            if opening.eligible_for_blender
        ]
        lines.append(
            f"当前重新编译后有 {len(preview.mep.points)} 个水电点位、"
            f"{len(preview.mep.routes)} 条分系统管线、{len(preview.render.assets)} 个素材占位件，"
            f"并准备了 {len(preview.render.camera_views)} 个渲染机位；"
            f"{len(eligible_openings)}/{len(preview.construction.openings)} 组源门窗通过几何校核并允许进入 Blender。"
        )
        has_entry_intent = any(
            intent.category == "entry_door" for intent in response.spec.object_intents
        )
        if (
            preview.construction.source == "cad_import"
            and has_entry_intent
            and not any(opening.is_entry for opening in preview.construction.openings)
        ):
            lines.append(
                "入户门尺寸要求已记录，但尚未指定源图门编号、墙段或坐标，因此没有擅自新增门位。"
            )
    if response.questions:
        lines.append(f"当前还有 {len(response.questions)} 项影响设计的关键信息待确认，将按影响程度依次列出。")
    else:
        lines.append("本轮未新增阻塞项；规则建议仍保留来源与复核状态，供设计决策参考。")
    return "\n".join(lines)


def _assistant_reply_context(
    response: DraftResponse,
    preview: ProjectPreview,
    intent: IntentResult,
    user_text: str,
) -> dict[str, object]:
    changes, _ = _intent_change_summary(intent)
    knowledge = [
        {
            "id": entry["id"],
            "title": entry["title"],
            "kind": entry["kind"],
            "verification_status": entry["verification_status"],
            "guidance": entry["guidance"],
        }
        for entry in search_knowledge(user_text, limit=5)
    ]
    return {
        "spec_version": response.spec.spec_version,
        "changes": changes,
        "project_context": response.spec.project_context.model_dump(),
        "validation": {
            "outcome": response.validation.outcome.value,
            "checked_rules": response.validation.checked_rule_count,
            "findings": len(response.validation.findings),
            "questions": len(response.questions),
        },
        "scene": {
            "walls": len(preview.construction.walls),
            "openings": len(preview.construction.openings),
            "blender_eligible_openings": len(
                [
                    opening
                    for opening in preview.construction.openings
                    if opening.eligible_for_blender
                ]
            ),
            "unresolved_openings": len(
                [
                    opening
                    for opening in preview.construction.openings
                    if not opening.eligible_for_blender
                ]
            ),
            "assets": len(preview.render.assets),
            "staircases": len(preview.render.staircases),
            "camera_views": len(preview.render.camera_views),
            "mep_points": len(preview.mep.points),
            "mep_routes": len(preview.mep.routes),
            "floor_slabs": len(preview.render.floor_slabs),
            "entry_doors": len([opening for opening in preview.construction.openings if opening.is_entry]),
            "movable_assets": [
                {
                    "id": asset.id,
                    "label": asset.label,
                    "room": asset.room_name,
                    "x_mm": asset.position.x_mm,
                    "y_mm": asset.position.y_mm,
                    "rotation_deg": asset.rotation_deg,
                }
                for asset in preview.render.assets
                if asset.movable
            ],
        },
        "knowledge": knowledge,
        "intent": {
            "objects": [
                {
                    "category": item.category,
                    "action": item.parameters.get("action"),
                    "room": item.room_name,
                }
                for item in intent.object_intents
            ],
            "requested_removals": [
                item.category
                for item in intent.object_intents
                if item.parameters.get("action") == "remove"
            ],
        },
        "guard": _guard_messages(response.validation),
        "constraints": [
            "external agent only explains and extracts intent",
            "deterministic engine owns geometry and validation",
            "catalog placeholders are not confirmed product selections",
            "CAD door and window coordinates are immutable source facts",
            "an unlocated door request must not create a synthetic Blender opening",
            "values rejected by GUARD findings were not written to the spec; explain the allowed range and ask for a revised value",
        ],
    }


def _intent_change_summary(intent: IntentResult) -> tuple[str, dict[str, object]]:
    context_labels = {
        "area_min_m2": "最小面积",
        "area_max_m2": "最大面积",
        "floor_height_mm": "层高",
        "structure_type": "结构形式",
        "building_condition": "房屋状态",
        "kitchen_type": "厨房形式",
        "bathroom_count": "卫生间数量",
        "bathroom_locations": "卫生间位置",
    }
    context = intent.project_context.model_dump()
    fields = [
        context_labels[key]
        for key, value in context.items()
        if value is not None and value != []
    ]
    objects = [_category_label(item.category) for item in intent.object_intents]
    parts = []
    if fields:
        parts.append("参数：" + "、".join(fields))
    if objects:
        parts.append("物件：" + "、".join(objects))
    if intent.explicit_preferences:
        parts.append(f"偏好 {len(intent.explicit_preferences)} 项")
    detail = "；".join(parts) if parts else "未提取到新的明确参数，将保留原规格并进入澄清检查。"
    return detail, {
        "context_fields": fields,
        "object_categories": objects,
        "preference_count": len(intent.explicit_preferences),
        "schema_valid": True,
    }


def _start_process_event(
    store: SpecStore,
    task: MessageTask,
    stage: ProcessStage,
    title: str,
    detail: str,
    metadata: dict[str, object] | None = None,
) -> ProcessEvent:
    return store.add_process_event(
        ProcessEvent(
            project_id=task.project_id,
            task_id=task.id,
            stage=stage,
            status="running",
            title=title,
            detail=detail,
            metadata=metadata or {},
        )
    )


async def _run_message_task(
    task: MessageTask,
    request: ProjectMessageRequest,
    settings: Settings,
    agent: SemanticAgent,
    store: SpecStore,
) -> None:
    active_event: ProcessEvent | None = None
    try:
        current = store.get(task.project_id)
        if current.spec.spec_version != request.base_spec_version:
            raise VersionConflictError(
                expected=request.base_spec_version,
                actual=current.spec.spec_version,
            )

        configured_source, configured_model = _configured_agent_identity(settings)
        task = store.update_message_task(
            task.model_copy(
                update={
                    "status": "running",
                    "provider_source": configured_source,
                    "model": configured_model,
                }
            )
        )
        connection_event = _start_process_event(
            store,
            task,
            ProcessStage.CONNECTING_MODEL,
            "连接外接智能体",
            f"正在连接外接智能体 {configured_model}，发送结构化意图提取请求。",
            {"model": configured_model, "provider_source": configured_source},
        )
        active_event = _start_process_event(
            store,
            task,
            ProcessStage.EXTRACTING_INTENT,
            "解析需求与参数",
            f"外接智能体 {configured_model} 正在把自然语言转换为受 Schema 约束的意图与参数。",
            {"model": configured_model, "schema": "IntentResult"},
        )
        intent = await agent.extract(request.text)
        actual_source, actual_model = current_agent_usage(configured_source, configured_model)
        agent_telemetry = current_agent_telemetry()
        task = store.update_message_task(
            task.model_copy(update={"model": actual_model, "provider_source": actual_source})
        )
        store.update_process_event(
            connection_event,
            status="complete",
            detail=f"外接智能体 {actual_model} 已返回有效响应。",
            metadata={
                "model": actual_model,
                "provider_source": actual_source,
                "agent_telemetry": agent_telemetry,
            },
        )
        change_detail, change_metadata = _intent_change_summary(intent)
        store.update_process_event(
            active_event,
            status="complete",
            detail=f"Schema 校验通过。{change_detail}",
            metadata={"model": actual_model, **change_metadata},
        )

        active_event = _start_process_event(
            store,
            task,
            ProcessStage.MERGING_SPEC,
            "合并项目规格",
            "正在基于当前方案合并显式参数、偏好与物件关联。",
            {"base_spec_version": request.base_spec_version},
        )
        updated = update_spec(
            current,
            request.text,
            intent,
            agent_source=actual_source,
            agent_model=actual_model,
        )
        store.update_process_event(
            active_event,
            status="complete",
            detail="方案合并完成，已生成候选更新。",
            metadata={"spec_version": updated.spec.spec_version},
        )

        active_event = _start_process_event(
            store,
            task,
            ProcessStage.VALIDATING_RULES,
            "执行确定性规则校验",
            "正在运行几何、必问输入与住宅候选规范规则。",
        )
        validation = validate_spec(updated.spec)
        updated = updated.model_copy(update={"validation": validation})
        saved = (
            updated
            if updated.spec.spec_version == current.spec.spec_version
            else store.append(updated, expected_latest_version=request.base_spec_version)
        )
        finding_counts = {
            outcome: sum(1 for finding in validation.findings if finding.outcome.value == outcome)
            for outcome in ("pass", "ask", "fail")
        }
        store.update_process_event(
            active_event,
            status="complete",
            detail=(
                f"已检查 {validation.checked_rule_count} 条规则；结果 {validation.outcome.value}，"
                f"待澄清 {len(saved.questions)} 项。"
            ),
            metadata={
                "checked_rule_count": validation.checked_rule_count,
                "outcome": validation.outcome.value,
                "finding_counts": finding_counts,
                "question_count": len(saved.questions),
            },
        )

        active_event = _start_process_event(
            store,
            task,
            ProcessStage.GENERATING_CAD,
            "重编译 CAD 建筑图",
            "正在从规格 JSON 构建墙体、房间与门窗施工图 Scene IR。",
        )
        cad_preview = _build_project_preview(store, saved.spec)
        cad_counts = {
            "rooms": len(cad_preview.construction.rooms),
            "walls": len(cad_preview.construction.walls),
            "openings": len(cad_preview.construction.openings),
            "blender_eligible_openings": len(
                [
                    opening
                    for opening in cad_preview.construction.openings
                    if opening.eligible_for_blender
                ]
            ),
            "blocked_openings": len(
                [
                    opening
                    for opening in cad_preview.construction.openings
                    if not opening.eligible_for_blender
                ]
            ),
        }
        store.update_process_event(
            active_event,
            status="complete",
            detail=(
                f"CAD Scene IR 完成：{cad_counts['rooms']} 个房间、"
                f"{cad_counts['walls']} 段墙、{cad_counts['openings']} 组源门窗系统；"
                f"几何与候选规范校核通过 {cad_counts['blender_eligible_openings']} 组，"
                f"暂缓进入 Blender {cad_counts['blocked_openings']} 组。"
            ),
            metadata=cad_counts,
        )

        active_event = _start_process_event(
            store,
            task,
            ProcessStage.GENERATING_MEP,
            "重编译水电管网",
            "正在生成给排水、强弱电与燃气点位及路由。",
        )
        mep_preview = _build_project_preview(store, saved.spec)
        system_counts: dict[str, int] = {}
        for point in mep_preview.mep.points:
            system_counts[point.system] = system_counts.get(point.system, 0) + 1
        mep_counts: dict[str, object] = {
            "points": len(mep_preview.mep.points),
            "routes": len(mep_preview.mep.routes),
            "systems": system_counts,
        }
        store.update_process_event(
            active_event,
            status="complete",
            detail=(
                f"水电 Scene IR 完成：{mep_counts['points']} 个点位、"
                f"{mep_counts['routes']} 条路由。"
            ),
            metadata=mep_counts,
        )

        active_event = _start_process_event(
            store,
            task,
            ProcessStage.GENERATING_SCENE,
            "重编译 Blender 场景",
            "正在构建 Three.js/Blender 共用的确定性房间、墙体与管线场景数据。",
        )
        scene_preview = _build_project_preview(store, saved.spec)
        scene_objects = (
            len(scene_preview.render.rooms)
            + len(scene_preview.construction.walls)
            + len(scene_preview.mep.points)
            + len(scene_preview.mep.routes)
        )
        store.update_process_event(
            active_event,
            status="complete",
            detail=f"Blender 场景 IR 完成，共编译 {scene_objects} 个可视化实体。",
            metadata={"scene_objects": scene_objects, "native_render_started": False},
        )

        user_message = store.add_message(
            ProjectMessage(
                project_id=task.project_id,
                sequence=1,
                role=MessageRole.USER,
                content=request.text,
                spec_version=saved.spec.spec_version,
            )
        )
        try:
            assistant_text = await agent.compose_reply(
                request.text,
                _assistant_reply_context(saved, scene_preview, intent, request.text),
            )
        except AgentError as exc:
            logger.warning(
                "外接智能体回复生成失败，降级为确定性摘要 (project=%s): %s",
                task.project_id, exc,
            )
            assistant_text = _assistant_summary(saved, scene_preview)
        guard_prefix = _guard_reply_prefix(saved.validation)
        if guard_prefix and "本轮有超出可执行范围的修改" not in assistant_text:
            assistant_text = guard_prefix + "\n\n" + assistant_text
        assistant_message = store.add_message(
            ProjectMessage(
                project_id=task.project_id,
                sequence=1,
                role=MessageRole.ASSISTANT,
                content=assistant_text,
                spec_version=saved.spec.spec_version,
            )
        )
        task = store.update_message_task(
            task.model_copy(
                update={"status": "complete", "result_spec_version": saved.spec.spec_version}
            )
        )
        store.add_process_event(
            ProcessEvent(
                project_id=task.project_id,
                task_id=task.id,
                stage=ProcessStage.COMPLETE,
                status="complete",
                title="本轮设计更新完成",
                detail=(
                    "当前方案、对话记录和三类预览已提交到项目空间。"
                ),
                metadata={
                    "spec_version": saved.spec.spec_version,
                    "model": actual_model,
                    "provider_source": actual_source,
                    "agent_telemetry": agent_telemetry,
                    "user_message_id": user_message.id,
                    "assistant_message_id": assistant_message.id,
                    "checked_rule_count": validation.checked_rule_count,
                    "cad": cad_counts,
                    "mep": mep_counts,
                    "scene_objects": scene_objects,
                },
            )
        )
    except VersionConflictError as exc:
        detail = f"规格版本冲突：任务基于 v{exc.expected}，项目当前已是 v{exc.actual}。"
        if active_event is not None and active_event.status == "running":
            store.update_process_event(active_event, status="failed", detail=detail)
        task = store.update_message_task(
            task.model_copy(update={"status": "failed", "error": detail})
        )
        store.add_process_event(
            ProcessEvent(
                project_id=task.project_id,
                task_id=task.id,
                stage=ProcessStage.FAILED,
                status="failed",
                title="本轮更新未提交",
                detail=detail,
                metadata={"expected": exc.expected, "actual": exc.actual},
            )
        )
    except Exception as exc:
        if isinstance(exc, AgentError):
            detail = "外接智能体调用或结构化解析失败，请检查智能体发布状态、API 密钥与网络。"
            error_type = "agent_error"
        else:
            detail = "处理过程未完成，规格未被本轮任务覆盖。"
            error_type = type(exc).__name__
        logger.exception(
            "消息任务失败 task=%s project=%s type=%s", task.id, task.project_id, error_type
        )
        if active_event is not None:
            store.update_process_event(active_event, status="failed", detail=detail)
        task = store.update_message_task(
            task.model_copy(update={"status": "failed", "error": detail})
        )
        store.add_process_event(
            ProcessEvent(
                project_id=task.project_id,
                task_id=task.id,
                stage=ProcessStage.FAILED,
                status="failed",
                title="本轮处理失败",
                detail=detail,
                metadata={"error_type": error_type},
            )
        )


@app.post(
    "/v1/projects/{project_id}/message-tasks",
    response_model=MessageTaskResponse,
    status_code=202,
)
async def create_project_message_task(
    project_id: str,
    request: ProjectMessageRequest,
    settings: Settings = Depends(get_settings),
    agent: SemanticAgent = Depends(get_agent),
    store: SpecStore = Depends(get_store),
) -> MessageTaskResponse:
    try:
        store.get(project_id)
        task = store.create_message_task(
            MessageTask(project_id=project_id, base_spec_version=request.base_spec_version)
        )
        queued = store.add_process_event(
            ProcessEvent(
                project_id=project_id,
                task_id=task.id,
                stage=ProcessStage.QUEUED,
                status="complete",
                title="已创建本轮设计任务",
                detail="已锁定当前方案基线，等待处理。",
                metadata={"base_spec_version": request.base_spec_version},
            )
        )
        background = asyncio.create_task(
            _run_message_task(task, request, settings, agent, store)
        )
        _background_tasks.add(background)
        background.add_done_callback(_background_tasks.discard)
        return MessageTaskResponse(task=task, events=[queued])
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get(
    "/v1/projects/{project_id}/message-tasks/latest",
    response_model=MessageTask | None,
)
async def get_latest_project_message_task(
    project_id: str,
    store: SpecStore = Depends(get_store),
) -> MessageTask | None:
    try:
        return store.get_latest_message_task(project_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get(
    "/v1/projects/{project_id}/message-tasks/{task_id}",
    response_model=MessageTask,
)
async def get_project_message_task(
    project_id: str,
    task_id: str,
    store: SpecStore = Depends(get_store),
) -> MessageTask:
    try:
        return store.get_message_task(project_id, task_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get(
    "/v1/projects/{project_id}/message-tasks/{task_id}/events",
    response_model=list[ProcessEvent],
)
async def list_project_process_events(
    project_id: str,
    task_id: str,
    store: SpecStore = Depends(get_store),
) -> list[ProcessEvent]:
    try:
        return store.list_process_events(project_id, task_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get(
    "/v1/projects/{project_id}/versions",
    response_model=list[ProjectVersionSummary],
)
async def list_project_versions(
    project_id: str,
    store: SpecStore = Depends(get_store),
    pagination: tuple[int, int] = Depends(_pagination),
) -> list[ProjectVersionSummary]:
    limit, offset = pagination
    try:
        return store.list_versions(project_id, limit=limit, offset=offset)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post(
    "/v1/projects/{project_id}/clarifications",
    response_model=DraftResponse,
)
async def answer_project_clarifications(
    project_id: str,
    request: ClarificationAnswerRequest,
    store: SpecStore = Depends(get_store),
) -> DraftResponse:
    try:
        current = store.get(project_id)
        if current.spec.spec_version != request.base_spec_version:
            raise VersionConflictError(
                expected=request.base_spec_version,
                actual=current.spec.spec_version,
            )
        updated = apply_clarification_answers(current, request.answers)
        return store.append(
            updated,
            expected_latest_version=request.base_spec_version,
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except VersionConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "SPEC_VERSION_CONFLICT",
                "expected": exc.expected,
                "actual": exc.actual,
            },
        ) from exc
    except ClarificationValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except StoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
