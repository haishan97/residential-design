from __future__ import annotations

import logging
import time
from collections.abc import Iterable

from .base import (
    Plugin,
    PluginContext,
    PluginManifest,
    PluginRunRequest,
    PluginRunResult,
    PluginStatus,
)

logger = logging.getLogger("residential_design.plugins")


class PluginRegistry:
    def __init__(self, plugins: Iterable[Plugin] | None = None) -> None:
        self._plugins: dict[str, Plugin] = {}
        for plugin in plugins or []:
            self.register(plugin)

    def register(self, plugin: Plugin) -> None:
        plugin_id = plugin.manifest.id
        if plugin_id in self._plugins:
            raise ValueError(f"duplicate plugin id: {plugin_id}")
        self._plugins[plugin_id] = plugin

    def manifests(self) -> list[PluginManifest]:
        return [self._plugins[key].manifest for key in sorted(self._plugins)]

    def get(self, plugin_id: str) -> Plugin | None:
        return self._plugins.get(plugin_id)

    async def run(
        self, plugin_id: str, request: PluginRunRequest, context: PluginContext
    ) -> PluginRunResult:
        plugin = self.get(plugin_id)
        if plugin is None:
            raise KeyError(plugin_id)
        started = time.perf_counter()
        try:
            result = await plugin.run(request, context)
        except Exception as exc:
            logger.exception("plugin %s failed", plugin_id)
            result = PluginRunResult(
                plugin_id=plugin_id,
                status=PluginStatus.FAILED,
                output={"message": "插件执行失败。", "error": str(exc)},
                warnings=["插件异常已被隔离，未写入项目数据。"],
                license=plugin.manifest.license,
            )
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result


def build_registry() -> PluginRegistry:
    from .builtin import BUILTIN_PLUGINS

    return PluginRegistry(BUILTIN_PLUGINS)
