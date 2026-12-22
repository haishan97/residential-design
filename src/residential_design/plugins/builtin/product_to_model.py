from __future__ import annotations

import base64
import io
from typing import Any
from uuid import uuid4

from PIL import Image
from pydantic import BaseModel, Field

from ..base import (
    Capability,
    PluginContext,
    PluginManifest,
    PluginQuestion,
    PluginRunRequest,
    PluginRunResult,
    PluginStatus,
    QuestionOption,
)
from ..library import LibraryError
from ..licensing import LicenseError
from ...vision import (
    VisionAgent,
    VisionAgentError,
    VisionInputError,
    build_vision_agent,
    current_vision_telemetry,
)


class ProductExtraction(BaseModel):
    name: str = ""
    category: str = ""
    width_mm: int | None = None
    depth_mm: int | None = None
    height_mm: int | None = None
    material: str = ""
    finish: str = ""
    color: str = ""
    features: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    notes: list[str] = Field(default_factory=list)


_DEFAULTS: dict[str, tuple[int, int, int, str, str]] = {
    "sofa": (2100, 900, 780, "科技布 · 燕麦", "#a9a193"),
    "armchair": (850, 850, 800, "棉麻 · 米白", "#c3bba9"),
    "bed": (1800, 2000, 500, "棉麻 · 暖灰", "#b6aea0"),
    "table": (1500, 850, 750, "白蜡木", "#b08a63"),
    "chair": (450, 450, 900, "白蜡木", "#ab8662"),
    "wardrobe": (2000, 600, 2200, "肤感板 · 奶油白", "#e0d9cb"),
    "cabinet": (1200, 350, 1100, "肤感板 · 米白", "#ddd5c7"),
    "fridge": (700, 700, 1800, "拉丝不锈钢", "#9ba1a3"),
    "washer": (600, 600, 850, "白玻 · 银", "#d9dcda"),
    "ac": (900, 300, 300, "工程塑料 · 白", "#e7e7e2"),
    "tv": (1450, 80, 850, "金属 · 黑", "#3d4245"),
    "lamp": (400, 400, 1650, "金属 · 暖白", "#e8dfc8"),
    "material": (1200, 600, 18, "待确认材质", "#c8b79a"),
    "appliance": (600, 600, 900, "不锈钢 · 银", "#9ba1a3"),
    "furniture": (1200, 600, 750, "待确认材质", "#b8b0a2"),
}

_CATEGORY_NAMES = {
    "sofa": "沙发",
    "armchair": "单椅",
    "bed": "床",
    "table": "桌",
    "chair": "椅",
    "wardrobe": "衣柜",
    "cabinet": "柜",
    "fridge": "冰箱",
    "washer": "洗衣机",
    "ac": "空调",
    "tv": "电视",
    "lamp": "灯具",
    "material": "木板 / 材质",
    "appliance": "家电",
    "furniture": "家具",
}

_CATEGORY_ALIASES = {
    "沙发": "sofa",
    "单椅": "armchair",
    "休闲椅": "armchair",
    "床": "bed",
    "餐桌": "table",
    "桌": "table",
    "椅": "chair",
    "衣柜": "wardrobe",
    "柜": "cabinet",
    "鞋柜": "cabinet",
    "冰箱": "fridge",
    "洗衣机": "washer",
    "空调": "ac",
    "电视": "tv",
    "灯": "lamp",
    "木板": "material",
    "木饰面": "material",
    "石材": "material",
    "家电": "appliance",
}

_VISION_TO_PRODUCT_CATEGORY = {
    "sofa": "sofa",
    "armchair": "armchair",
    "bed": "bed",
    "table": "table",
    "chair": "chair",
    "wardrobe": "wardrobe",
    "cabinet": "cabinet",
    "table_lamp": "lamp",
    "lamp": "lamp",
    "tv": "tv",
    "tv_cabinet": "cabinet",
    "ac": "ac",
    "fridge": "fridge",
    "washer": "washer",
    "material": "material",
    "appliance": "appliance",
    "furniture": "furniture",
}

_NO_INPUT = [
    PluginQuestion(
        id="category",
        prompt="要建模的是什么？",
        options=[
            QuestionOption(value="sofa", label="沙发"),
            QuestionOption(value="bed", label="床"),
            QuestionOption(value="table", label="桌"),
            QuestionOption(value="wardrobe", label="柜"),
            QuestionOption(value="fridge", label="冰箱"),
            QuestionOption(value="washer", label="洗衣机"),
            QuestionOption(value="material", label="木板 / 材质"),
            QuestionOption(value="appliance", label="其他家电"),
        ],
    ),
    PluginQuestion(
        id="dimensions",
        prompt="宽 × 深 × 高（mm），例如 2100×900×780",
        kind="text",
        required=False,
    ),
    PluginQuestion(
        id="model_number",
        prompt="有品牌型号吗？只有型号也可以先按典型尺寸生成。",
        kind="text",
        required=False,
    ),
]


def _thumbnail(data_url: str) -> str:
    if not isinstance(data_url, str) or not data_url.startswith("data:image/"):
        return ""
    try:
        _, payload = data_url.split(",", 1)
        raw = base64.b64decode(payload, validate=True)
        if len(raw) > 8_000_000:
            return ""
        image = Image.open(io.BytesIO(raw)).convert("RGB")
        image.thumbnail((320, 320))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=78)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")
    except Exception:
        return ""


def _category(value: Any) -> str:
    text = str(value or "").strip()
    if text in _DEFAULTS:
        return text
    for key, category in _CATEGORY_ALIASES.items():
        if key in text:
            return category
    return "furniture"


def _parse_dimensions(value: Any) -> tuple[int | None, int | None, int | None]:
    if isinstance(value, dict):
        return (
            _as_int(value.get("width_mm")),
            _as_int(value.get("depth_mm")),
            _as_int(value.get("height_mm")),
        )
    if isinstance(value, str):
        parts = [part for part in value.replace("×", "x").replace("*", "x").split("x") if part.strip()]
        if len(parts) >= 3:
            return _as_int(parts[0]), _as_int(parts[1]), _as_int(parts[2])
    return None, None, None


def _as_int(value: Any) -> int | None:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return number if 10 <= number <= 10000 else None


def _parts(category: str, width_mm: int, depth_mm: int, height_mm: int) -> list[dict[str, Any]]:
    if category in {"sofa", "armchair"}:
        return [
            {"shape": "box", "name": "base", "w": width_mm, "d": depth_mm, "h": 360, "z": 60},
            {"shape": "box", "name": "back", "w": width_mm, "d": 200, "h": 760, "z": 0, "dy": -depth_mm / 2 + 100},
            {"shape": "box", "name": "arm_left", "w": 150, "d": depth_mm, "h": 600, "z": 0, "dx": -width_mm / 2 + 75},
            {"shape": "box", "name": "arm_right", "w": 150, "d": depth_mm, "h": 600, "z": 0, "dx": width_mm / 2 - 75},
        ]
    if category == "bed":
        return [
            {"shape": "box", "name": "frame", "w": width_mm, "d": depth_mm, "h": 320, "z": 0},
            {"shape": "box", "name": "mattress", "w": width_mm - 120, "d": depth_mm - 240, "h": 220, "z": 320},
            {"shape": "box", "name": "headboard", "w": width_mm, "d": 120, "h": 980, "z": 0, "dy": -depth_mm / 2 + 60},
        ]
    if category in {"table", "chair"}:
        return [
            {"shape": "box", "name": "top", "w": width_mm, "d": depth_mm, "h": 60, "z": max(0, height_mm - 60)},
            {"shape": "leg", "name": "leg_1", "w": 60, "d": 60, "h": max(0, height_mm - 60), "z": 0, "dx": -width_mm / 2 + 60, "dy": -depth_mm / 2 + 60},
            {"shape": "leg", "name": "leg_2", "w": 60, "d": 60, "h": max(0, height_mm - 60), "z": 0, "dx": width_mm / 2 - 60, "dy": -depth_mm / 2 + 60},
            {"shape": "leg", "name": "leg_3", "w": 60, "d": 60, "h": max(0, height_mm - 60), "z": 0, "dx": -width_mm / 2 + 60, "dy": depth_mm / 2 - 60},
            {"shape": "leg", "name": "leg_4", "w": 60, "d": 60, "h": max(0, height_mm - 60), "z": 0, "dx": width_mm / 2 - 60, "dy": depth_mm / 2 - 60},
        ]
    return [{"shape": "box", "name": "body", "w": width_mm, "d": depth_mm, "h": height_mm, "z": 0}]


class ProductToModelPlugin:
    manifest = PluginManifest(
        id="product-to-model",
        name="商品图 / 型号生成家具模型",
        version="0.4.0",
        description=(
            "支持商品图、木板实拍、家电照片或只有品牌型号的输入。配置独立外接视觉智能体后，"
            "可读取图片中的品类、材质与颜色用于参数化；未配置或调用失败时回退为按类别默认尺寸的"
            "确定性近似模型，并标注需人工复核，不伪造视觉识别结论。"
        ),
        capabilities=[Capability.PRODUCT_TO_MODEL],
        provider_required=False,
        provider_hint=(
            "独立外接视觉智能体默认关闭（DESIGN_VISION_AGENT_MODE=disabled）；未启用时按类别默认尺寸生成"
            "参数化近似并标记 needs_verification。"
        ),
        license="User-Provided-1.0",
    )

    def __init__(self, *, vision_agent: VisionAgent | None = None) -> None:
        # Optional injection point for tests / advanced wiring.
        self._vision_agent = vision_agent

    async def run(
        self, request: PluginRunRequest, context: PluginContext
    ) -> PluginRunResult:
        payload = dict(request.payload)
        answers = payload.get("answers")
        if isinstance(answers, dict):
            payload.update({key: value for key, value in answers.items() if value not in (None, "")})
        image = payload.get("image_data_url")
        model_number = str(payload.get("model_number") or "").strip()
        category = _category(payload.get("category"))
        width_mm, depth_mm, height_mm = _parse_dimensions(payload.get("dimensions"))
        if width_mm is None:
            width_mm = _as_int(payload.get("width_mm"))
            depth_mm = _as_int(payload.get("depth_mm"))
            height_mm = _as_int(payload.get("height_mm"))
        if not image and not model_number and not payload.get("category") and not width_mm:
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.NEEDS_INPUT,
                output={"message": "请提供商品图、型号或至少一个类别/尺寸。"},
                questions=_NO_INPUT,
                warnings=["没有输入时不会编造家具尺寸。"],
                license=self.manifest.license,
            )

        extraction = ProductExtraction()
        provider_name = "deterministic-parametric"
        source = "parametric-defaults"
        warnings: list[str] = []
        provenance: dict[str, Any] | None = None
        vision_applied = False
        has_image = isinstance(image, str) and bool(image.strip())
        agent = self._vision_agent or build_vision_agent(context.settings)
        if has_image and agent.available:
            try:
                analysis = await agent.analyze_furniture_image(
                    image,
                    width_mm=width_mm,
                    depth_mm=depth_mm,
                    height_mm=height_mm,
                )
            except VisionInputError as exc:
                warnings.append(
                    f"图片输入不符合视觉智能体要求（{exc.public_message}），已回退确定性参数化近似。"
                )
            except VisionAgentError as exc:
                warnings.append(
                    f"外接视觉智能体调用失败（{exc.code}：{exc.public_message}），"
                    "已回退确定性参数化近似并标记需复核。"
                )
            else:
                user_category = str(payload.get("category") or "").strip()
                user_material = str(payload.get("material") or "").strip()
                user_finish = str(payload.get("finish") or "").strip()
                if not user_category:
                    category = _category(
                        _VISION_TO_PRODUCT_CATEGORY.get(analysis.category, "furniture")
                    )
                extraction.material = "" if user_material else analysis.material
                extraction.finish = "" if user_finish else analysis.primary_color_hex
                extraction.color = analysis.primary_color_hex
                extraction.name = analysis.style_label
                extraction.features = [
                    f"视觉识别风格：{analysis.style_label}",
                    f"材质：{analysis.material}",
                    f"主色：{analysis.primary_color_hex}",
                ]
                extraction.confidence = float(analysis.confidence)
                extraction.notes = [analysis.notes] if analysis.notes else []
                telemetry = current_vision_telemetry()
                provenance = {
                    "source": agent.source or f"vision-agent:{agent.mode}",
                    "mode": agent.mode,
                    "label": agent.label,
                    "model": telemetry.get("model") or agent.model,
                    "task": "analyze_furniture_image",
                    "confidence": round(float(analysis.confidence), 4),
                    "dimension_confidence": round(float(analysis.dimension_confidence), 4),
                    "image_sha256": telemetry.get("image_sha256"),
                    "image_bytes": telemetry.get("image_bytes"),
                    "mock": agent.mode == "mock",
                    "requires_review": True,
                    "telemetry": {
                        key: telemetry.get(key)
                        for key in (
                            "total_tokens",
                            "input_tokens",
                            "output_tokens",
                            "latency_ms",
                            "app_version",
                            "task_id",
                            "attempts",
                        )
                        if telemetry.get(key) is not None
                    },
                }
                source = f"vision-agent:{agent.mode}"
                provider_name = provenance["source"]
                vision_applied = True
                warnings.append(
                    f"品类/材质/颜色来自外接视觉智能体（{provenance['model'] or agent.label}）对图片的估计，"
                    "需人工复核；尺寸仍按给定值或类别典型值。"
                )
                if analysis.dimension_confidence < 0.6:
                    warnings.append(
                        "视觉智能体对图中比例与给定尺寸的一致性置信度较低，请重点核对尺寸。"
                    )
                if agent.mode == "mock":
                    warnings.insert(
                        0,
                        "当前为 MockVisionAgent 离线测试替身输出：未读取真实图片，仅用于链路联调，不得作为设计依据。",
                    )
        if not vision_applied:
            if has_image:
                warnings.append(
                    "内置 API 视觉模型已移除且外接视觉智能体未配置或不可用；仅保存图片缩略图并按类别默认尺寸生成近似模型。"
                )
                if agent.enabled and not agent.available and agent.config_error:
                    warnings.append(f"视觉智能体配置不完整：{agent.config_error}")
            elif model_number:
                warnings.append("内置 API 文本模型已移除；型号解析未接入外接语义智能体，尺寸按类别默认值推断。")

        category = _category(extraction.category or category)
        default_w, default_d, default_h, default_material, default_finish = _DEFAULTS.get(
            category, _DEFAULTS["furniture"]
        )
        final_w = width_mm or extraction.width_mm or default_w
        final_d = depth_mm or extraction.depth_mm or default_d
        final_h = height_mm or extraction.height_mm or default_h
        final_w = max(10, min(10000, int(final_w)))
        final_d = max(10, min(10000, int(final_d)))
        final_h = max(10, min(10000, int(final_h)))
        material = str(payload.get("material") or extraction.material or default_material)
        finish = str(payload.get("finish") or extraction.finish or extraction.color or default_finish)
        if not finish.startswith("#"):
            finish = default_finish
        name = str(
            payload.get("name")
            or model_number
            or extraction.name
            or _CATEGORY_NAMES.get(category, category)
        )
        confidence = float(extraction.confidence or 0.0)
        if width_mm and depth_mm and height_mm:
            confidence = max(confidence, 0.75)
        needs_verification = (
            confidence < 0.8 or not (width_mm and depth_mm and height_mm) or vision_applied
        )
        if needs_verification:
            warnings.append("尺寸/材质为近似值，需人工复核；当前模型不是与原物逐件一致的 CAD 模型。")
        if category == "material":
            warnings.append("木板/材质样本只生成尺寸与色板，真实纹理需后续贴图或扫描。")

        if provenance is None:
            provenance = {
                "source": source,
                "mode": "deterministic",
                "label": "确定性参数化近似",
                "model": None,
                "task": "product_to_model",
                "confidence": round(confidence, 2),
                "mock": False,
                "requires_review": needs_verification,
                "telemetry": {},
            }

        asset = {
            "id": f"user_{uuid4().hex[:12]}",
            "name": name,
            "category": category,
            "type": category,
            "width_mm": final_w,
            "depth_mm": final_d,
            "height_mm": final_h,
            "material": material,
            "finish": finish,
            "features": extraction.features[:12],
            "source": source,
            "provider": provider_name,
            "mode": "vision-parametric" if source.startswith("vision") else "parametric-approximation",
            "confidence": round(confidence, 2),
            "needs_verification": needs_verification,
            "license": "User-Provided-1.0",
            "attribution": "用户提供的商品图/型号；仅本地使用",
            "commercial_use": False,
            "redistributable": False,
            "thumbnail_data_url": _thumbnail(image) if isinstance(image, str) else "",
            "spec": {
                "kind": "parametric-approximation",
                "category": category,
                "width_mm": final_w,
                "depth_mm": final_d,
                "height_mm": final_h,
                "material": material,
                "finish": finish,
                "texture_description": " ".join(extraction.notes[:4]),
                "provenance": provenance,
                "parts": _parts(category, final_w, final_d, final_h),
            },
        }
        saved = False
        if payload.get("save_to_library", True):
            try:
                asset = await context.library.add(asset)
                saved = True
            except (LibraryError, LicenseError) as exc:
                warnings.append(f"未能写入本地家具库：{exc}")
        return PluginRunResult(
            plugin_id=self.manifest.id,
            status=PluginStatus.COMPLETED,
            output={
                "asset": asset,
                "saved_to_library": saved,
                "source": source,
                "notes": extraction.notes,
                "mode": asset["mode"],
                "provenance": provenance,
            },
            warnings=warnings,
            provider=provider_name,
            license="User-Provided-1.0",
        )
