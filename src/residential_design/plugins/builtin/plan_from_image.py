from __future__ import annotations

from typing import Any

from ...vision import (
    ExtractedOpening,
    ExtractedRoom,
    ImagePlanExtraction,
    Side,
    VisionAgent,
    VisionAgentError,
    VisionInputError,
    build_vision_agent,
    current_vision_telemetry,
)
from ..base import (
    Capability,
    PluginContext,
    PluginManifest,
    PluginQuestion,
    PluginRunRequest,
    PluginRunResult,
    PluginStatus,
)

__all__ = [
    "ExtractedOpening",
    "ExtractedRoom",
    "ImagePlanExtraction",
    "PlanFromImagePlugin",
    "Side",
]

_IMAGE_QUESTION = PluginQuestion(
    id="image_data_url",
    prompt="请上传海报户型图或手绘平面图。",
    kind="text",
)


def _normalized_answers(payload: dict[str, Any]) -> dict[str, Any]:
    merged = dict(payload)
    answers = payload.get("answers")
    if isinstance(answers, dict):
        merged.update({key: value for key, value in answers.items() if value not in (None, "")})
    return merged


def _provenance(agent: VisionAgent, extraction: ImagePlanExtraction) -> dict[str, Any]:
    telemetry = current_vision_telemetry()
    model = telemetry.get("model") or agent.model
    keys = (
        "total_tokens",
        "input_tokens",
        "output_tokens",
        "latency_ms",
        "app_version",
        "task_id",
        "attempts",
    )
    return {
        "source": agent.source or f"vision-agent:{agent.mode}",
        "mode": agent.mode,
        "label": agent.label,
        "model": model,
        "task": "analyze_plan_image",
        "confidence": round(float(extraction.confidence), 4),
        "scale_known": extraction.scale_known,
        "image_sha256": telemetry.get("image_sha256"),
        "image_bytes": telemetry.get("image_bytes"),
        "mock": agent.mode == "mock",
        "requires_review": True,
        "telemetry": {key: telemetry.get(key) for key in keys if telemetry.get(key) is not None},
    }


class PlanFromImagePlugin:
    manifest = PluginManifest(
        id="plan-from-image",
        name="海报 / 手绘平面图识别",
        version="0.4.0",
        description=(
            "上传海报、开发商户型图或手绘平面图，由独立外接视觉智能体提取归一化房间矩形与门窗候选，"
            "返回带 provenance 与 confidence 的结构化结果。默认未启用"
            "（DESIGN_VISION_AGENT_MODE=disabled）；未配置或调用失败时返回 needs_provider，不伪造识别结果。"
        ),
        capabilities=[Capability.PLAN_FROM_IMAGE],
        provider_required=True,
        provider_hint=(
            "需配置独立外接视觉智能体：DESIGN_VISION_AGENT_MODE=external（外部智能体平台单独发布的多模态智能体 APPID/Key）"
            "或 openai_compatible（自备兼容端点与模型名）；mock 仅用于离线测试。内置 API 视觉模型已移除。"
        ),
        license="Project-Internal-1.0",
    )

    def __init__(self, *, vision_agent: VisionAgent | None = None) -> None:
        # Optional injection point for tests / advanced wiring.  The default
        # path builds the adapter from the runtime settings on every call.
        self._vision_agent = vision_agent

    async def run(
        self, request: PluginRunRequest, context: PluginContext
    ) -> PluginRunResult:
        payload = _normalized_answers(request.payload)
        image = payload.get("image_data_url")
        if not isinstance(image, str) or not image.startswith("data:image/"):
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.NEEDS_INPUT,
                output={"message": "请先上传一张平面图图片（PNG/JPG/WEBP）。"},
                questions=[_IMAGE_QUESTION],
                warnings=["只接受图片 data URL；原型不会把图片写入项目目录。"],
                license=self.manifest.license,
            )

        agent = self._vision_agent or build_vision_agent(context.settings)
        if not agent.available:
            detail = agent.config_error or "外接视觉智能体未启用。"
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.NEEDS_PROVIDER,
                output={
                    "message": "外接视觉智能体未配置或未启用：当前住宅设计语义智能体不读取图片，无法识别平面图。",
                    "provider_hint": self.manifest.provider_hint,
                    "vision_mode": agent.mode,
                    "error": {
                        "code": "disabled" if not agent.enabled else "not_configured",
                        "message": detail,
                    },
                },
                warnings=[
                    "内置 API 视觉模型已移除；未配置外接视觉智能体时不会伪造识别结果。",
                    f"视觉智能体状态：{detail}",
                    "请改用「文字/语音 → 平面图」或上传可解析的 DWG 施工图。",
                ],
                license=self.manifest.license,
            )

        try:
            extraction = await agent.analyze_plan_image(image)
        except VisionInputError as exc:
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.NEEDS_INPUT,
                output={
                    "message": f"图片输入不符合要求：{exc.public_message}",
                    "error": {"code": exc.code, "message": exc.public_message},
                },
                questions=[_IMAGE_QUESTION],
                warnings=["已拒绝不合规的图片输入；未调用视觉智能体，也未写入任何文件。"],
                license=self.manifest.license,
            )
        except VisionAgentError as exc:
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.NEEDS_PROVIDER,
                output={
                    "message": "外接视觉智能体调用失败，未产生平面图识别结果。",
                    "provider_hint": self.manifest.provider_hint,
                    "vision_mode": agent.mode,
                    "error": {"code": exc.code, "message": exc.public_message},
                },
                warnings=[
                    "外接视觉智能体未能返回可用的平面图结果，已降级为 needs_provider，不会伪造识别结果。",
                    f"失败原因（{exc.code}）：{exc.public_message}",
                ],
                license=self.manifest.license,
            )

        provenance = _provenance(agent, extraction)
        warnings = [
            "识别结果为外接视觉智能体给出的候选，需人工确认后才可进入平面规格；本插件不会自动写入项目。"
        ]
        if agent.mode == "mock":
            warnings.insert(
                0,
                "当前为 MockVisionAgent 离线测试替身输出：未读取真实图片，仅用于链路联调，不得作为设计依据。",
            )
        if extraction.scale_known:
            warnings.append(
                f"图纸标注总尺寸：{extraction.total_width_mm} × {extraction.total_depth_mm} mm；仍需人工核对标注与比例。"
            )
        else:
            warnings.append(
                "图纸比例未知：房间坐标为 0–1 归一化值，未给出真实尺寸，需人工标定总尺寸。"
            )
        return PluginRunResult(
            plugin_id=self.manifest.id,
            status=PluginStatus.COMPLETED,
            output={
                "message": "外接视觉智能体已返回平面图结构化候选，需人工确认。",
                "extraction": extraction.model_dump(),
                "provenance": provenance,
                "requires_review": True,
            },
            warnings=warnings,
            provider=provenance["source"],
            license=self.manifest.license,
        )
