from __future__ import annotations

import base64
import io
from typing import Any
from uuid import uuid4

import httpx
from PIL import Image

from ..base import (
    Capability,
    PluginContext,
    PluginManifest,
    PluginQuestion,
    PluginRunRequest,
    PluginRunResult,
    PluginStatus,
)
from ..library import LibraryError
from ..licensing import ALLOWED_LICENSES, LicenseError
from ..net import UnsafeUrlError, validate_public_http_url


def _thumbnail(data_url: str) -> str:
    if not isinstance(data_url, str) or not data_url.startswith("data:image/"):
        return ""
    try:
        _, payload = data_url.split(",", 1)
        raw = base64.b64decode(payload, validate=True)
        if len(raw) > 12_000_000:
            return ""
        image = Image.open(io.BytesIO(raw)).convert("RGB")
        image.thumbnail((320, 320))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=78)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")
    except Exception:
        return ""


def _as_int(value: Any, default: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(10, min(10000, number))


class CaptureToAssetPlugin:
    manifest = PluginManifest(
        id="capture-to-asset",
        name="照片 → 3D 高斯家具",
        version="0.1.0",
        description=(
            "上传环绕照片和尺寸，调用外部 3D 高斯/重建 provider 生成可进入本地家具库的资产。"
            "未配置 provider 时保存照片缩略图、尺寸与占位参数化几何，并明确标注为占位结果。"
        ),
        capabilities=[Capability.CAPTURE_TO_ASSET],
        provider_required=True,
        provider_hint=(
            "设置 DESIGN_GAUSSIAN_PROVIDER_URL 指向公网 HTTPS 重建服务；请求体包含 photos、name、"
            "width_mm、depth_mm、height_mm，响应需返回 glb_url、point_count、license、attribution。"
            "localhost/环回/私有地址会被服务端拒绝。"
        ),
        license="User-Provided-1.0",
        config={
            "request": {"photos": "data:image/*[]", "name": "str", "width_mm": "int"},
            "response": {"glb_url": "https://...", "point_count": "int", "license": "str"},
        },
    )

    async def run(
        self, request: PluginRunRequest, context: PluginContext
    ) -> PluginRunResult:
        payload = dict(request.payload)
        answers = payload.get("answers")
        if isinstance(answers, dict):
            payload.update({key: value for key, value in answers.items() if value not in (None, "")})
        photos = payload.get("photos")
        if not isinstance(photos, list):
            photos = [photos] if photos else []
        photos = [item for item in photos if isinstance(item, str) and item.startswith("data:image/")]
        if not photos:
            return PluginRunResult(
                plugin_id=self.manifest.id,
                status=PluginStatus.NEEDS_INPUT,
                output={"message": "请上传至少 3 张环绕照片（正面、侧面、背面或俯视）。"},
                questions=[
                    PluginQuestion(
                        id="photos",
                        prompt="请上传 3–8 张环绕照片。",
                        kind="text",
                        hint="照片只在内存/本地缓存中处理，不上传到未授权服务。",
                    )
                ],
                warnings=["没有照片时不会生成 3D 资产。"],
                license=self.manifest.license,
            )
        width_mm = _as_int(payload.get("width_mm"), 1200)
        depth_mm = _as_int(payload.get("depth_mm"), 600)
        height_mm = _as_int(payload.get("height_mm"), 750)
        name = str(payload.get("name") or "拍摄家具")
        thumbnail = _thumbnail(photos[0])
        warnings: list[str] = []
        provider_url = context.settings.gaussian_provider_url
        if provider_url:
            try:
                validate_public_http_url(provider_url)
            except UnsafeUrlError as exc:
                return PluginRunResult(
                    plugin_id=self.manifest.id,
                    status=PluginStatus.FAILED,
                    output={"message": "3D 重建 provider URL 未通过安全校验。", "error": str(exc)},
                    warnings=["仅允许公网 http/https 地址；localhost/私有地址被拒绝。"],
                    license=self.manifest.license,
                )
            headers = {"Content-Type": "application/json"}
            token = context.settings.gaussian_provider_token
            if token is not None:
                headers["Authorization"] = f"Bearer {token.get_secret_value()}"
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    response = await client.post(
                        provider_url,
                        headers=headers,
                        json={
                            "photos": photos,
                            "name": name,
                            "width_mm": width_mm,
                            "depth_mm": depth_mm,
                            "height_mm": height_mm,
                        },
                    )
                response.raise_for_status()
                data = response.json()
                glb_url = data.get("glb_url")
                if not isinstance(glb_url, str):
                    raise ValueError("provider response is missing glb_url")
                validate_public_http_url(glb_url)
                license_id = str(data.get("license") or "User-Provided-1.0")
                if license_id not in ALLOWED_LICENSES:
                    raise ValueError(f"provider returned unsupported license: {license_id}")
                asset = {
                    "id": f"user_{uuid4().hex[:12]}",
                    "name": name,
                    "category": str(payload.get("category") or "furniture"),
                    "type": "gaussian-splat",
                    "width_mm": width_mm,
                    "depth_mm": depth_mm,
                    "height_mm": height_mm,
                    "material": str(payload.get("material") or "拍摄材质"),
                    "finish": str(payload.get("finish") or "#b8b0a2"),
                    "features": [f"3DGS · {data.get('point_count', 0)} points"],
                    "source": f"gaussian:{provider_url}",
                    "provider": provider_url,
                    "mode": "gaussian-splat",
                    "confidence": float(data.get("confidence") or 0.8),
                    "needs_verification": True,
                    "license": license_id,
                    "attribution": str(data.get("attribution") or "3D 重建 provider"),
                    "commercial_use": bool(data.get("commercial_use", False)),
                    "redistributable": bool(data.get("redistributable", False)),
                    "thumbnail_data_url": thumbnail,
                    "spec": {
                        "kind": "gaussian-splat",
                        "glb_url": glb_url,
                        "point_count": int(data.get("point_count") or 0),
                        "provider": provider_url,
                    },
                }
                saved = False
                try:
                    asset = await context.library.add(asset)
                    saved = True
                except (LibraryError, LicenseError) as exc:
                    warnings.append(f"3D 资产已生成，但写入本地库失败：{exc}")
                return PluginRunResult(
                    plugin_id=self.manifest.id,
                    status=PluginStatus.COMPLETED,
                    output={"asset": asset, "saved_to_library": saved, "mode": "gaussian-splat"},
                    warnings=warnings,
                    provider=provider_url,
                    license=license_id,
                )
            except (httpx.HTTPError, ValueError, UnsafeUrlError) as exc:
                return PluginRunResult(
                    plugin_id=self.manifest.id,
                    status=PluginStatus.FAILED,
                    output={"message": "3D 重建 provider 调用失败。", "error": str(exc)},
                    warnings=["provider 失败时不会伪造高斯模型。"],
                    provider=provider_url,
                    license=self.manifest.license,
                )
        warnings.extend(
            [
                "未配置 3D 高斯 provider；已保存照片缩略图、尺寸与占位参数化几何。",
                "占位结果不是高斯模型；配置 DESIGN_GAUSSIAN_PROVIDER_URL 后可升级为真实重建。",
            ]
        )
        asset = {
            "id": f"user_{uuid4().hex[:12]}",
            "name": name,
            "category": str(payload.get("category") or "furniture"),
            "type": "capture-placeholder",
            "width_mm": width_mm,
            "depth_mm": depth_mm,
            "height_mm": height_mm,
            "material": str(payload.get("material") or "待重建"),
            "finish": str(payload.get("finish") or "#b8b0a2"),
            "features": [f"照片 {len(photos)} 张", "占位几何", "等待 3DGS provider"],
            "source": "capture-placeholder",
            "provider": "",
            "mode": "placeholder-capture",
            "confidence": 0.2,
            "needs_verification": True,
            "license": "User-Provided-1.0",
            "attribution": "用户拍摄照片；仅本地使用",
            "commercial_use": False,
            "redistributable": False,
            "thumbnail_data_url": thumbnail,
            "spec": {
                "kind": "placeholder-capture",
                "photo_count": len(photos),
                "provider_required": True,
                "provider_hint": self.manifest.provider_hint,
            },
        }
        saved = False
        try:
            asset = await context.library.add(asset)
            saved = True
        except (LibraryError, LicenseError) as exc:
            warnings.append(f"占位资产写入本地库失败：{exc}")
        return PluginRunResult(
            plugin_id=self.manifest.id,
            status=PluginStatus.COMPLETED,
            output={
                "asset": asset,
                "saved_to_library": saved,
                "provider_required": True,
                "provider_hint": self.manifest.provider_hint,
                "mode": "placeholder-capture",
            },
            warnings=warnings,
            license="User-Provided-1.0",
        )
