from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ...sourcing import (
    EXTERNAL_PROVENANCE,
    SNAPSHOT_PROVENANCE,
    ModelingRequest,
    ProductCandidate,
    SourcingError,
    SourcingProviderError,
    SourcingQuery,
    create_modeling_request,
    format_dimensions_mm,
    format_price,
    resolve_sourcing_settings,
    search_candidates,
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


class BrandSourcingInput(SourcingQuery):
    """Plugin payload: SourcingQuery fields plus optional modelling registration."""

    request_modeling: bool = False


_INPUTS: list[dict[str, Any]] = [
    {"name": "brand", "type": "string", "required": False, "description": "品牌，如 源氏木语 / 顾家 / 慕思 / 圣象"},
    {"name": "category", "type": "string", "required": False, "description": "品类：餐桌/沙发/茶几/床/衣柜/地板（或 dining_table/sofa/...）"},
    {"name": "model_code", "type": "string", "required": False, "description": "型号，如 H314R01 / BY.700 / SFR06"},
    {"name": "keyword", "type": "string", "required": False, "description": "自由关键词，空格分词后全部匹配（品牌/材质/颜色/规格等）"},
    {"name": "room", "type": "string", "required": False, "description": "房间软提示（仅参与外部搜索文本，不做硬过滤）"},
    {"name": "style", "type": "string", "required": False, "description": "风格软提示（仅参与外部搜索文本，不做硬过滤）"},
    {"name": "budget_max_cny", "type": "number", "required": False, "description": "预算上限（元）；已知单价超过上限的候选被过滤，价格未知者保留"},
    {"name": "platforms", "type": "array[string]", "required": False, "description": "平台过滤：taobao/tmall/jd/official/kujiale/pchouse 等；为空表示不限"},
    {"name": "limit", "type": "integer", "required": False, "description": "返回候选上限，1-50，默认 10"},
    {"name": "request_modeling", "type": "boolean", "required": False, "description": "为返回的每个候选登记建模请求（默认 false）；仅登记，不生成真实 3D 模型"},
]


def _validation_errors(exc: ValidationError) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    for item in exc.errors():
        location = ".".join(str(part) for part in item.get("loc", ())) or "__root__"
        errors.append({"loc": location, "msg": str(item.get("msg", "")), "type": str(item.get("type", ""))})
    return errors


def _summarize(
    candidates: list[ProductCandidate],
    model_requests: list[ModelingRequest],
    *,
    requested_modeling: bool,
) -> str:
    if not candidates:
        return "未找到匹配的候选商品；可放宽品牌/型号/品类条件，或配置外部搜索连接器。未生成任何 3D 模型。"
    highlights: list[str] = []
    for candidate in candidates[:3]:
        label = " ".join(part for part in (candidate.brand, candidate.title) if part)
        meta = [format_price(candidate), format_dimensions_mm(candidate.dimensions_mm)]
        if candidate.model_code and candidate.model_code not in label:
            meta.insert(0, candidate.model_code)
        tag = "外部搜索未核验" if candidate.provenance == EXTERNAL_PROVENANCE else "公开检索快照"
        highlights.append(f"{label}（{'，'.join(meta)}，{tag}）")
    text = f"找到 {len(candidates)} 个候选：" + "；".join(highlights)
    if len(candidates) > 3:
        text += " 等"
    if requested_modeling:
        text += f"。已登记 {len(model_requests)} 条建模请求（仅登记，未生成真实 3D 模型）。"
    else:
        text += "。未生成真实 3D 模型。"
    return text


class BrandSourcingPlugin:
    manifest = PluginManifest(
        id="brand-sourcing",
        name="品牌选品与建模请求",
        version="0.1.0",
        description=(
            "按品牌/型号/品类搜索公开商品参考信息：本地 2026-12-22 seed 快照 + 可选外部搜索连接器"
            "（Serper/Tavily/SearXNG 风格 JSON）；输出带来源、置信度与授权状态的候选，并可登记 3D 建模请求。"
            "仅登记候选与请求，不伪造真实 3D 模型，不抓取淘宝/京东/酷家乐受限页面。"
        ),
        capabilities=[Capability.BRAND_SOURCING],
        provider_required=False,
        provider_hint=(
            "可选：DESIGN_SOURCING_PROVIDER=http + DESIGN_SOURCING_SEARCH_URL/API_KEY；"
            "3D 重建需厂商 glTF/GLB 或 DESIGN_GAUSSIAN_PROVIDER_URL / DESIGN_PHOTOGRAMMETRY_PROVIDER_URL。"
        ),
        license="Project-Internal-1.0",
        config={
            "inputs": _INPUTS,
            "outputs": [
                "query",
                "candidates",
                "total",
                "source_counts",
                "summary",
                "modeling_requested",
                "model_requests",
            ],
            "provider_env": [
                "DESIGN_SOURCING_PROVIDER=mock|http",
                "DESIGN_SOURCING_SEARCH_URL",
                "DESIGN_SOURCING_API_KEY",
                "DESIGN_GAUSSIAN_PROVIDER_URL",
                "DESIGN_PHOTOGRAMMETRY_PROVIDER_URL",
            ],
        },
    )

    async def run(self, request: PluginRunRequest, context: PluginContext) -> PluginRunResult:
        raw: dict[str, Any] = dict(request.payload or {})
        if not any(str(raw.get(field) or "").strip() for field in ("brand", "category", "model_code", "keyword")):
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.NEEDS_INPUT,
                output={
                    "message": "请提供品牌、型号、品类或关键词中的至少一项。",
                    "summary": "缺少选品条件，未执行搜索，未生成 3D 模型。",
                    "candidates": [],
                    "total": 0,
                },
                questions=[
                    PluginQuestion(
                        id="query",
                        prompt="想找什么品牌、型号或品类？例如：源氏木语 H314R01 餐桌",
                        kind="text",
                    )
                ],
                warnings=["未执行任何搜索或建模；请补充选品条件。"],
                license=self.manifest.license,
            )

        try:
            inputs = BrandSourcingInput.model_validate(raw)
        except ValidationError as exc:
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.FAILED,
                output={
                    "message": "输入校验失败，未执行搜索。",
                    "summary": "品牌选品输入无效。",
                    "errors": _validation_errors(exc),
                    "candidates": [],
                    "total": 0,
                },
                warnings=["请按插件 manifest.config.inputs 提供字段；limit 取值 1-50，budget_max_cny 需大于 0。"],
                license=self.manifest.license,
            )

        query = SourcingQuery.model_validate(inputs.model_dump(exclude={"request_modeling"}))
        resolved = resolve_sourcing_settings(context.settings)
        try:
            candidates = await search_candidates(query, connector=None, settings=context.settings)
        except SourcingProviderError as exc:
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.FAILED,
                output={
                    "message": "外部搜索连接器调用失败。",
                    "summary": "选品搜索失败，未返回候选，未生成 3D 模型。",
                    "error": str(exc),
                    "query": query.model_dump(mode="json"),
                    "candidates": [],
                    "total": 0,
                },
                warnings=["外部搜索失败时不会用猜测数据补位；可稍后重试或改用本地 seed 快照（DESIGN_SOURCING_PROVIDER=disabled）。"],
                provider=resolved.sourcing_provider,
                license=self.manifest.license,
            )
        except SourcingError as exc:
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.FAILED,
                output={
                    "message": "选品配置或品牌目录不可用。",
                    "summary": "选品搜索失败，未返回候选，未生成 3D 模型。",
                    "error": str(exc),
                    "query": query.model_dump(mode="json"),
                    "candidates": [],
                    "total": 0,
                },
                warnings=["请检查 DESIGN_SOURCING_* 配置与品牌目录文件。"],
                provider=resolved.sourcing_provider,
                license=self.manifest.license,
            )

        model_requests: list[ModelingRequest] = []
        if inputs.request_modeling:
            try:
                for candidate in candidates:
                    model_requests.append(create_modeling_request(candidate, context.settings))
            except SourcingError as exc:
                return PluginRunResult(
                    plugin_id=self.manifest.id,
                    status=PluginStatus.FAILED,
                    output={
                        "message": "建模请求登记失败。",
                        "summary": "候选搜索成功，但建模请求持久化失败。",
                        "error": str(exc),
                        "query": query.model_dump(mode="json"),
                        "candidates": [candidate.model_dump(mode="json") for candidate in candidates],
                        "total": len(candidates),
                        "model_requests": [item.model_dump(mode="json") for item in model_requests],
                    },
                    warnings=["建模请求存储不可写时不会声称登记成功；请检查 data/runtime 目录权限与磁盘空间。"],
                    provider=resolved.sourcing_provider,
                    license=self.manifest.license,
                )

        external_count = sum(1 for candidate in candidates if candidate.provenance == EXTERNAL_PROVENANCE)
        seed_count = sum(1 for candidate in candidates if candidate.provenance == SNAPSHOT_PROVENANCE)
        other_count = len(candidates) - external_count - seed_count
        warnings: list[str] = []
        if seed_count or other_count:
            warnings.append("seed 候选为 2026-12-22 公开检索快照，价格/库存/尺寸会变，仅作公开参考信息。")
        if external_count:
            warnings.append("外部搜索结果 provenance=external_search_unverified，由搜索摘要自动抽取，未经商家页面核验。")
        if any(candidate.source_platform == "mock" for candidate in candidates):
            warnings.append("结果包含 MockSourcingConnector 测试占位数据，非真实商品。")
        if inputs.request_modeling:
            warnings.append(
                "建模请求仅完成登记：vendor_gltf 待导入校验，3DGS/摄影测量待提交，"
                "parametric_placeholder 为待建模占位；均未生成真实 3D 模型。"
            )
        warnings.append("商品图与 3D 模型版权归品牌方/原作者，建模、入库、展示或商用前需取得商家或用户授权。")

        summary = _summarize(candidates, model_requests, requested_modeling=inputs.request_modeling)
        output: dict[str, Any] = {
            "query": query.model_dump(mode="json"),
            "candidates": [candidate.model_dump(mode="json") for candidate in candidates],
            "total": len(candidates),
            "source_counts": {
                "seed_snapshot": seed_count,
                "external_unverified": external_count,
                "other": other_count,
            },
            "summary": summary,
            "modeling_requested": inputs.request_modeling,
            "model_requests": [item.model_dump(mode="json") for item in model_requests],
        }
        return PluginRunResult(
            plugin_id=self.manifest.id,
            status=PluginStatus.COMPLETED,
            output=output,
            warnings=warnings,
            provider=resolved.sourcing_provider,
            license=self.manifest.license,
        )
