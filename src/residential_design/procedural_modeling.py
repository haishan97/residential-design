"""DeepSeek vision -> structured procedural furniture spec -> Blender GLB.

This is deliberately *not* a 3D Gaussian Splatting or photogrammetry provider.
DeepSeek V4.1 Flash reads 3–5 reference photos and a short brief and returns a
JSON-only parametric description (parts, colours, proportions). A trusted
Blender worker turns that description into a small approximate GLB whose
bounding box matches the requested millimetre dimensions. Model output is
data only and is never executed as code.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import math
import re
import shutil
import struct
import subprocess
import tempfile
import time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from PIL import Image

from .blender import find_blender_executable
from .config import Settings
from .plugins.library import LibraryError, UserAssetLibrary
from .plugins.licensing import LicenseError

logger = logging.getLogger("residential_design.procedural_modeling")

PROMPT_VERSION = "procedural-v1"
_SHAPE_ALIASES = {
    "box": "box",
    "cube": "box",
    "rectangular_prism": "box",
    "rounded_box": "rounded_box",
    "roundedbox": "rounded_box",
    "rounded": "rounded_box",
    "soft_box": "rounded_box",
    "cushion": "cushion",
    "pillow": "cushion",
    "pad": "cushion",
    "cylinder": "cylinder",
    "tube": "cylinder",
    "leg": "cylinder",
    "ellipsoid": "ellipsoid",
    "sphere": "ellipsoid",
    "oval": "ellipsoid",
    "cone": "cone",
    "frustum": "cone",
    "lampshade": "cone",
}
_HEX6 = re.compile(r"^#[0-9a-fA-F]{6}$")
_HEX3 = re.compile(r"^#[0-9a-fA-F]{3}$")
_BEIJING = timezone(timedelta(hours=8))


class ProceduralModelError(RuntimeError):
    """Safe, user-facing failure for the DeepSeek procedural modelling path."""


def procedural_model_root(settings: Settings) -> Path:
    if settings.procedural_model_root is not None:
        return settings.procedural_model_root.expanduser().resolve()
    return settings.user_asset_path.expanduser().resolve().parent / "procedural_models"


def _as_float(value: Any, default: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _normalize_color(value: Any, fallback: str = "#b8b0a2") -> str:
    text = str(value or "").strip()
    if _HEX6.match(text):
        return text.lower()
    if _HEX3.match(text):
        return "#" + "".join(ch * 2 for ch in text[1:]).lower()
    return fallback


def _vec3(value: Any, default: list[float]) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        return list(default)
    return [_as_float(value[index], default[index]) for index in range(3)]


def normalize_design(
    raw: Any,
    *,
    name: str,
    category_hint: str | None,
    width_mm: int,
    depth_mm: int,
    height_mm: int,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ProceduralModelError("DeepSeek 返回的不是 JSON 对象。")
    raw_parts = raw.get("parts")
    if not isinstance(raw_parts, list) or not raw_parts:
        raise ProceduralModelError("DeepSeek 没有返回可用的部件列表。")
    primary = _normalize_color(raw.get("primary_color"), "#b8b0a2")
    parts: list[dict[str, Any]] = []
    for item in raw_parts[:32]:
        if not isinstance(item, dict):
            continue
        shape_raw = str(item.get("shape") or "box").strip().casefold().replace(" ", "_")
        shape = _SHAPE_ALIASES.get(shape_raw, "box")
        center = _vec3(item.get("center"), [0.5, 0.5, 0.5])
        size = _vec3(item.get("size"), [0.2, 0.2, 0.2])
        rotation = _vec3(item.get("rotation_deg"), [0.0, 0.0, 0.0])
        part_name = re.sub(r"[^a-zA-Z0-9_\-]+", "_", str(item.get("name") or shape))[:40] or shape
        parts.append(
            {
                "name": part_name,
                "shape": shape,
                "center": [round(_clamp(center[i], 0.0, 1.0), 4) for i in range(3)],
                "size": [round(_clamp(size[i], 0.005, 1.0), 4) for i in range(3)],
                "color": _normalize_color(item.get("color"), primary),
                "roughness": round(_clamp(_as_float(item.get("roughness"), 0.78), 0.0, 1.0), 3),
                "metallic": round(_clamp(_as_float(item.get("metallic"), 0.0), 0.0, 1.0), 3),
                "bevel": round(_clamp(_as_float(item.get("bevel"), 0.18), 0.0, 0.5), 3),
                "taper": round(_clamp(_as_float(item.get("taper"), 0.55), 0.05, 1.0), 3),
                "rotation_deg": [round(_clamp(rotation[i], -180.0, 180.0), 2) for i in range(3)],
            }
        )
    if not parts:
        raise ProceduralModelError("DeepSeek 返回的部件均无效。")
    category = str(raw.get("category") or category_hint or "furniture").strip()[:40] or "furniture"
    confidence = _clamp(_as_float(raw.get("confidence"), 0.62), 0.0, 1.0)
    return {
        "name": name,
        "category": category,
        "style": str(raw.get("style") or "").strip()[:80],
        "material": str(raw.get("material") or "程序化近似材质").strip()[:80],
        "primary_color": primary,
        "summary": str(raw.get("summary") or "").strip()[:300],
        "confidence": round(confidence, 3),
        "target_dimensions_mm": {
            "width": width_mm,
            "depth": depth_mm,
            "height": height_mm,
        },
        "parts": parts,
    }


def _system_prompt() -> str:
    return (
        "你是住宅家具的程序化建模参数设计师。请根据用户提供的 3–5 张商品图片和一段文字描述，"
        "设计一个用于 Blender 生成近似外观模型的 JSON。只输出一个 JSON 对象，不要 Markdown、"
        "代码块、解释或额外文字。目标是尺寸、主色、比例、主要部件和风格与图片大致相符，不要求逐件 CAD 还原。\n"
        "JSON 结构：\n"
        '{"category":"sofa|bed|table|chair|cabinet|lamp|appliance|other","style":"风格",'
        '"material":"主要材质","primary_color":"#RRGGBB","summary":"一句话说明外观判断",'
        '"confidence":0.0到1.0,"parts":[{"name":"部件名","shape":"rounded_box","center":[0.5,0.5,0.25],'
        '"size":[0.9,0.9,0.3],"color":"#RRGGBB","roughness":0.85,"metallic":0.0,"bevel":0.25,'
        '"taper":0.55,"rotation_deg":[0,0,0]}]}\n'
        "规则：\n"
        "1. 坐标：X 为宽（0 左到 1 右），Y 为深（0 前到 1 后），Z 为高（0 底到 1 顶）；"
        "center 和 size 都是相对目标宽、深、高的 0–1 比例，部件不要超出 0–1 范围。\n"
        "2. 可用 shape 只能是：box（方盒）、rounded_box（圆角盒）、cushion（软垫/靠包）、"
        "cylinder（圆柱/桌腿）、ellipsoid（椭球）、cone（圆锥/圆台/灯罩）。\n"
        "3. parts 给 6–24 个部件，覆盖主要可见结构（如坐垫、靠背、扶手、腿、桌面、柜门、灯罩、把手），"
        "不要把整个物体只做成一个盒子；细小装饰可合并。\n"
        "4. color 必须为 #RRGGBB 十六进制，从图片主色取近似值；roughness 与 metallic 为 0–1；"
        "bevel 为 0–0.5（越大越圆润）；taper 仅 cone 使用（0.05–1）；rotation_deg 可选，单位度。\n"
        "5. 家具底部放在 z=0 附近，整体尽量填满目标尺寸；部件允许重叠。\n"
        "6. 只依据图片和文字做外观近似，不编造品牌、不输出与建模无关的内容。"
    )


def _user_text(
    *, name: str, brief: str, width_mm: int, depth_mm: int, height_mm: int, image_count: int
) -> str:
    description = (brief or "").strip() or "无额外描述，请依据图片判断"
    return (
        f"商品名称：{name}\n"
        f"目标外形尺寸：宽 {width_mm} mm × 深 {depth_mm} mm × 高 {height_mm} mm\n"
        f"客户描述：{description[:800]}\n"
        f"请结合以下 {image_count} 张参考图片生成程序化部件参数 JSON。"
    )


def estimate_deepseek_cost_cny(usage: dict[str, Any], at: datetime | None = None) -> float:
    """Estimate CNY cost using DeepSeek's published peak/idle Flash prices.

    Beijing peak: Mon–Fri 09:00–12:00 and 14:00–18:00 excluding statutory
    holidays. The holiday calendar is not embedded here, so this is an
    estimate for the local usage ledger, not an invoice.
    """

    moment = (at or datetime.now(UTC)).astimezone(_BEIJING)
    is_peak = moment.weekday() < 5 and (9 <= moment.hour < 12 or 14 <= moment.hour < 18)
    # CNY per million tokens, DeepSeek-V4.1-Flash-1214 published prices.
    cache_hit_rate = 0.04 if is_peak else 0.02
    cache_miss_rate = 2.0 if is_peak else 1.0
    output_rate = 8.0 if is_peak else 4.0
    prompt_tokens = max(0, int(_as_float(usage.get("prompt_tokens"), 0)))
    completion_tokens = max(0, int(_as_float(usage.get("completion_tokens"), 0)))
    hit = max(0, int(_as_float(usage.get("prompt_cache_hit_tokens"), 0)))
    miss = max(0, int(_as_float(usage.get("prompt_cache_miss_tokens"), 0)))
    if hit == 0 and miss == 0:
        miss = prompt_tokens
    cost = (
        hit * cache_hit_rate + miss * cache_miss_rate + completion_tokens * output_rate
    ) / 1_000_000.0
    return round(cost, 6)


def _extract_json(text: str) -> Any:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ProceduralModelError("DeepSeek 返回内容不是 JSON。")
    try:
        return json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ProceduralModelError("DeepSeek 返回的 JSON 无法解析。") from exc


class DeepSeekProceduralModeler:
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport

    async def design(
        self,
        *,
        photos: list[str],
        name: str,
        brief: str,
        width_mm: int,
        depth_mm: int,
        height_mm: int,
        category_hint: str | None = None,
    ) -> dict[str, Any]:
        settings = self.settings
        if settings.deepseek_api_key is None or not settings.deepseek_api_key.get_secret_value().strip():
            raise ProceduralModelError("未配置 DESIGN_DEEPSEEK_API_KEY，无法启用 DeepSeek 建模。")
        selected = photos[: settings.deepseek_max_images]
        user_content: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": _user_text(
                    name=name,
                    brief=brief,
                    width_mm=width_mm,
                    depth_mm=depth_mm,
                    height_mm=height_mm,
                    image_count=len(selected),
                ),
            }
        ]
        for data_url in selected:
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": data_url, "detail": settings.deepseek_image_detail},
                }
            )
        body: dict[str, Any] = {
            "model": settings.deepseek_model,
            "messages": [
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": user_content},
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": settings.deepseek_max_tokens,
            "stream": False,
        }
        if settings.deepseek_thinking == "disabled":
            body["thinking"] = {"type": "disabled"}
        else:
            body["reasoning_effort"] = settings.deepseek_thinking
        url = settings.deepseek_base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.deepseek_api_key.get_secret_value().strip()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        response: httpx.Response | None = None
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(
                    timeout=settings.deepseek_timeout_seconds,
                    transport=self.transport,
                    verify=settings.deepseek_verify_tls,
                    follow_redirects=False,
                ) as client:
                    response = await client.post(url, headers=headers, json=body)
            except httpx.TimeoutException as exc:
                last_error = exc
                if attempt == 0:
                    await asyncio.sleep(0.8)
                    continue
                raise ProceduralModelError("DeepSeek 请求超时，请稍后重试。") from exc
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt == 0:
                    await asyncio.sleep(0.8)
                    continue
                raise ProceduralModelError("DeepSeek 网络请求失败，请检查网络或稍后重试。") from exc
            if response.status_code in {429, 500, 502, 503, 504} and attempt == 0:
                await asyncio.sleep(0.8)
                continue
            break
        if response is None:
            raise ProceduralModelError("DeepSeek 请求失败，请稍后重试。") from last_error
        if response.status_code != 200:
            status = response.status_code
            logger.warning("DeepSeek procedural request failed: HTTP %s", status)
            if status in {401, 403}:
                raise ProceduralModelError("DeepSeek 鉴权失败，请检查 DESIGN_DEEPSEEK_API_KEY。")
            if status == 429:
                raise ProceduralModelError("DeepSeek 请求被限流，请稍后重试。")
            if status >= 500:
                raise ProceduralModelError("DeepSeek 服务暂时不可用，请稍后重试。")
            raise ProceduralModelError(f"DeepSeek 拒绝了建模请求（HTTP {status}）。")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProceduralModelError("DeepSeek 返回了非 JSON 响应。") from exc
        choices = payload.get("choices") if isinstance(payload, dict) else None
        if not isinstance(choices, list) or not choices:
            raise ProceduralModelError("DeepSeek 响应缺少 choices。")
        choice = choices[0] if isinstance(choices[0], dict) else {}
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ProceduralModelError("DeepSeek 没有返回可解析的文本内容。")
        if choice.get("finish_reason") == "length":
            raise ProceduralModelError("DeepSeek 输出被截断，请减少部件数量或提高输出上限。")
        raw_design = _extract_json(content)
        design = normalize_design(
            raw_design,
            name=name,
            category_hint=category_hint,
            width_mm=width_mm,
            depth_mm=depth_mm,
            height_mm=height_mm,
        )
        raw_usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        usage = {
            "prompt_tokens": int(_as_float(raw_usage.get("prompt_tokens"), 0)),
            "completion_tokens": int(_as_float(raw_usage.get("completion_tokens"), 0)),
            "total_tokens": int(_as_float(raw_usage.get("total_tokens"), 0)),
            "prompt_cache_hit_tokens": int(_as_float(raw_usage.get("prompt_cache_hit_tokens"), 0)),
            "prompt_cache_miss_tokens": int(_as_float(raw_usage.get("prompt_cache_miss_tokens"), 0)),
        }
        if usage["total_tokens"] == 0:
            usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        return {
            "design": design,
            "usage": usage,
            "estimated_cost_cny": estimate_deepseek_cost_cny(usage),
            "provider": "deepseek",
            "model": settings.deepseek_model,
            "requested_images": len(selected),
        }


def _glb_triangle_count(data: bytes) -> int:
    if len(data) < 20:
        raise ProceduralModelError("生成的 GLB 文件过短。")
    magic, version, total = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or total != len(data):
        raise ProceduralModelError("生成的 GLB 文件头无效。")
    chunk_length, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != 0x4E4F534A or 20 + chunk_length > len(data):
        raise ProceduralModelError("生成的 GLB 缺少 JSON 块。")
    try:
        document = json.loads(data[20 : 20 + chunk_length].decode("utf-8").rstrip("\x00 "))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProceduralModelError("生成的 GLB JSON 块无法解析。") from exc
    accessors = document.get("accessors") if isinstance(document, dict) else None
    meshes = document.get("meshes") if isinstance(document, dict) else None
    if not isinstance(accessors, list) or not isinstance(meshes, list):
        raise ProceduralModelError("生成的 GLB 缺少网格数据。")
    triangles = 0
    for mesh in meshes:
        if not isinstance(mesh, dict):
            continue
        for primitive in mesh.get("primitives") or []:
            if not isinstance(primitive, dict) or primitive.get("mode", 4) != 4:
                continue
            attributes = primitive.get("attributes") if isinstance(primitive.get("attributes"), dict) else {}
            index = primitive.get("indices", attributes.get("POSITION"))
            if isinstance(index, int) and 0 <= index < len(accessors):
                count = accessors[index].get("count") if isinstance(accessors[index], dict) else 0
                if isinstance(count, int) and count > 0:
                    triangles += count // 3
    if triangles <= 0:
        raise ProceduralModelError("生成的 GLB 没有有效三角面。")
    return triangles


def _preview_data_url(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            rgb.thumbnail((480, 480), Image.Resampling.LANCZOS)
            quality = 82
            while quality >= 50:
                buffer = io.BytesIO()
                rgb.save(buffer, format="JPEG", quality=quality, optimize=True)
                raw = buffer.getvalue()
                encoded = base64.b64encode(raw).decode("ascii")
                if len(encoded) < 180_000:
                    return "data:image/jpeg;base64," + encoded
                quality -= 8
    except Exception:
        logger.exception("procedural preview thumbnail conversion failed")
    return ""


async def _run_blender_worker(spec: dict[str, Any], settings: Settings, temp_dir: Path) -> tuple[Path, Path, Path, dict[str, Any]]:
    executable = find_blender_executable(settings)
    if executable is None:
        raise ProceduralModelError("未找到 Blender，可设置 DESIGN_BLENDER_EXECUTABLE 后重试。")
    worker = Path(__file__).with_name("procedural_blender_worker.py")
    input_path = temp_dir / "spec.json"
    out_glb = temp_dir / "model.glb"
    out_preview = temp_dir / "preview.jpg"
    out_meta = temp_dir / "meta.json"
    input_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    command = [
        str(executable),
        "--background",
        "--factory-startup",
        "--python",
        str(worker),
        "--",
        str(input_path),
        str(out_glb),
        str(out_preview),
        str(out_meta),
    ]
    try:
        completed = await asyncio.to_thread(
            subprocess.run,
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=settings.procedural_render_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProceduralModelError("Blender 程序化生成超时，未写入资产。") from exc
    except OSError as exc:
        raise ProceduralModelError("Blender 启动失败，未写入资产。") from exc
    if completed.returncode != 0 or not out_glb.is_file() or not out_meta.is_file():
        tail = ((completed.stderr or "") + "\n" + (completed.stdout or "")).strip()[-2500:]
        logger.error("procedural Blender worker failed rc=%s\n%s", completed.returncode, tail)
        raise ProceduralModelError("Blender 程序化生成失败，未写入资产。")
    try:
        meta = json.loads(out_meta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProceduralModelError("Blender 生成的元数据无效。") from exc
    if not isinstance(meta, dict):
        raise ProceduralModelError("Blender 生成的元数据无效。")
    return out_glb, out_preview, out_meta, meta


async def generate_deepseek_procedural_asset(
    settings: Settings,
    library: UserAssetLibrary,
    *,
    photos: list[str],
    name: str,
    brief: str,
    width_mm: int,
    depth_mm: int,
    height_mm: int,
    category_hint: str | None = None,
    save_to_library: bool = True,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    warnings: list[str] = [
        "DeepSeek 生成的是程序化近似模型，只还原大致尺寸、颜色与形状，不是真实 3DGS/摄影测量重建；需人工复核后使用。"
    ]
    selected = photos[: settings.deepseek_max_images]
    if len(photos) > len(selected):
        warnings.append(f"最多使用前 {settings.deepseek_max_images} 张参考图片。")
    if len(selected) < 3:
        warnings.append("建议提供 3–5 张不同角度的图片，当前图片较少，外观判断可能不准。")
    modeler = DeepSeekProceduralModeler(settings, transport=transport)
    result = await modeler.design(
        photos=selected,
        name=name,
        brief=brief,
        width_mm=width_mm,
        depth_mm=depth_mm,
        height_mm=height_mm,
        category_hint=category_hint,
    )
    design = result["design"]
    usage = result["usage"]
    estimated_cost = result["estimated_cost_cny"]
    temp_dir = Path(tempfile.mkdtemp(prefix="rd-procedural-"))
    try:
        spec = {
            "width_mm": width_mm,
            "depth_mm": depth_mm,
            "height_mm": height_mm,
            "parts": design["parts"],
        }
        out_glb, out_preview, _, meta = await _run_blender_worker(spec, settings, temp_dir)
        glb_bytes = out_glb.read_bytes()
        triangle_count = _glb_triangle_count(glb_bytes)
        measured = meta.get("measured_dimensions_mm")
        targets = [width_mm, depth_mm, height_mm]
        if not isinstance(measured, list) or len(measured) != 3:
            raise ProceduralModelError("Blender 未返回有效的尺寸测量结果。")
        for actual, target in zip(measured, targets, strict=True):
            if abs(_as_float(actual, 0.0) - target) > max(2.0, target * 0.01):
                raise ProceduralModelError("生成模型尺寸校验失败，未写入资产。")
        asset_id = f"user_{uuid4().hex[:12]}"
        root = procedural_model_root(settings)
        root.mkdir(parents=True, exist_ok=True)
        model_path = root / f"{asset_id}.glb"
        preview_path = root / f"{asset_id}.jpg"
        design_path = root / f"{asset_id}.design.json"
        shutil.copyfile(out_glb, model_path)
        render_ok = out_preview.is_file() and out_preview.stat().st_size > 0
        if render_ok:
            shutil.copyfile(out_preview, preview_path)
        else:
            warnings.append("预览渲染失败，资产卡片使用示意图；GLB 文件不受影响。")
        thumbnail = _preview_data_url(preview_path) if render_ok else ""
        digest = hashlib.sha256(glb_bytes).hexdigest()
        created_at = datetime.now(UTC).isoformat()
        sidecar = {
            "asset_id": asset_id,
            "name": name,
            "brief": (brief or "")[:800],
            "created_at": created_at,
            "provider": "deepseek",
            "model": settings.deepseek_model,
            "deepseek_api_used": True,
            "prompt_version": PROMPT_VERSION,
            "target_dimensions_mm": design["target_dimensions_mm"],
            "measured_dimensions_mm": measured,
            "design": design,
            "usage": usage,
            "estimated_cost_cny": estimated_cost,
            "blender": meta,
        }
        design_path.write_text(json.dumps(sidecar, ensure_ascii=False, indent=2), encoding="utf-8")
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        asset: dict[str, Any] = {
            "id": asset_id,
            "name": name,
            "category": design["category"],
            "type": "llm-procedural",
            "width_mm": width_mm,
            "depth_mm": depth_mm,
            "height_mm": height_mm,
            "material": design["material"],
            "finish": design["primary_color"],
            "features": [
                f"DeepSeek 视觉参数化 · {settings.deepseek_model}",
                f"{len(design['parts'])} 个程序化部件",
                f"{triangle_count:,} 三角面",
                "近似外观模型（非真实重建）",
            ],
            "source": f"deepseek:{settings.deepseek_model}",
            "provider": "deepseek",
            "mode": "llm-procedural",
            "confidence": design["confidence"],
            "needs_verification": True,
            "license": "User-Provided-1.0",
            "attribution": "用户提供的图片与描述；DeepSeek 生成参数化方案，Blender 程序化生成近似模型（非真实重建）",
            "commercial_use": False,
            "redistributable": False,
            "thumbnail_data_url": thumbnail,
            "spec": {
                "kind": "llm-procedural",
                "generator": "deepseek-vision+blender-procedural-v1",
                "provider": "deepseek",
                "model": settings.deepseek_model,
                "deepseek_api_used": True,
                "prompt_version": PROMPT_VERSION,
                "glb_url": f"/v1/library/assets/{asset_id}/model",
                "design_url": f"/v1/library/assets/{asset_id}/design",
                "model_file": model_path.name,
                "preview_file": preview_path.name if render_ok else "",
                "design_file": design_path.name,
                "model_bytes": len(glb_bytes),
                "model_sha256": digest,
                "triangle_count": triangle_count,
                "part_count": len(design["parts"]),
                "target_dimensions_mm": design["target_dimensions_mm"],
                "measured_dimensions_mm": measured,
                "design": design,
                "usage": usage,
                "estimated_cost_cny": estimated_cost,
                "elapsed_ms": elapsed_ms,
                "blender": meta,
                "created_at": created_at,
            },
        }
        saved = False
        if save_to_library:
            try:
                asset = await library.add(asset)
                saved = True
            except (LibraryError, LicenseError, ValueError) as exc:
                warnings.append(f"模型已生成，但写入本地资产库失败：{exc}")
        return {
            "asset": asset,
            "saved_to_library": saved,
            "warnings": warnings,
            "usage": usage,
            "estimated_cost_cny": estimated_cost,
            "elapsed_ms": elapsed_ms,
            "provider": "deepseek",
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
