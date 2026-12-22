from __future__ import annotations

from typing import Any

from ..base import (
    Capability,
    PluginContext,
    PluginManifest,
    PluginRunRequest,
    PluginRunResult,
    PluginStatus,
)
from ..licensing import load_license_registry


class AssetProviderPlugin:
    manifest = PluginManifest(
        id="licensed-asset-provider",
        name="在线授权家具库",
        version="0.1.0",
        description=(
            "按类别/关键词检索已登记许可的在线 GLB 家具。模型不下载到项目素材目录，"
            "由浏览器按需加载并缓存；CC BY 资产保留作者署名。"
        ),
        capabilities=[Capability.ASSET_PROVIDER],
        provider_required=False,
        license="CC0-1.0 / CC-BY-4.0",
        config={"filters": ["query", "category"]},
    )

    async def run(
        self, request: PluginRunRequest, context: PluginContext
    ) -> PluginRunResult:
        payload: dict[str, Any] = dict(request.payload)
        query = str(payload.get("query") or "").strip().casefold()
        category = str(payload.get("category") or "").strip().casefold()
        registry = load_license_registry()
        assets = registry.remote_assets()
        if category:
            assets = [
                item
                for item in assets
                if (item.category or "").casefold() == category
                or any(category == tag.casefold() for tag in item.tags)
            ]
        if query:
            assets = [
                item
                for item in assets
                if query in item.name.casefold()
                or query in (item.category or "").casefold()
                or any(query in tag.casefold() for tag in item.tags)
                or query in (item.attribution or "").casefold()
            ]
        return PluginRunResult(
            plugin_id=self.manifest.id,
            status=PluginStatus.COMPLETED,
            output={
                "assets": [item.to_dict() for item in assets],
                "total": len(assets),
                "license_summary": registry.summary(),
                "streaming": True,
            },
            warnings=[
                "在线模型不写入项目素材目录；浏览器缓存可在设置中清除。",
                "CC BY 资产必须保留作者署名；商业发布前请再次核对许可范围。",
            ],
            license=self.manifest.license,
        )
